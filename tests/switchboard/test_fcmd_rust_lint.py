"""Static lint for blind Rust (no compiler has run on it): a small tokenizer plus rules R1-R7.
Rust is not compiled here; this only catches the string-continuation trap and cheap compile errors."""
import posixpath
import re
import unittest
from pathlib import Path

frl_ROOT = Path(__file__).resolve().parents[2]
frl_CR = r"fleet_command_(?:core|views|app)"


def frl_scan(s):
    """Return (masked, conts): comments/strings/chars blanked (same offsets); conts = [(pos, next_line_has_ws)]."""
    out, n, i, conts = list(s), len(s), 0, []

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] not in "\r\n":
                out[k] = " "
    while i < n:
        c, m = s[i], None
        if s.startswith("//", i):
            j = s.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
        elif s.startswith("/*", i):
            d, j = 1, i + 2
            while j < n and d:
                if s.startswith("/*", j):
                    d, j = d + 1, j + 2
                elif s.startswith("*/", j):
                    d, j = d - 1, j + 2
                else:
                    j += 1
            blank(i, j)
            i = j
        elif c in "rb" and (i == 0 or not (s[i - 1].isalnum() or s[i - 1] == "_")) and re.compile(r'b?r(#*)"').match(s, i):
            m = re.compile(r'b?r(#*)"').match(s, i)
            close = '"' + m.group(1)
            j = s.find(close, m.end())
            j = n if j < 0 else j + len(close)
            blank(i, j)
            i = j
        elif c == '"':
            j = i + 1
            while j < n and s[j] != '"':
                if s[j] == "\\":
                    k = j + 1 + (s[j + 1:j + 3] == "\r\n")
                    if s[j + 1:j + 2] == "\n" or s[j + 1:j + 3] == "\r\n":
                        conts.append((j, s[k + 1:k + 2] in (" ", "\t")))
                    j += 2
                else:
                    j += 1
            blank(i, j + 1)
            i = j + 1
        elif c == "'":
            if s[i + 1:i + 2] == "\\":
                j = s.find("'", i + 3)
                j = n if j < 0 else j
                blank(i, j + 1)
                i = j + 1
            elif s[i + 2:i + 3] == "'":
                blank(i, i + 3)
                i += 3
            else:
                i += 1
        else:
            i += 1
    return "".join(out), conts


def frl_line(t, pos):
    return t.count("\n", 0, pos) + 1


def frl_r1(p, s):
    msg = "string continuation strips the next line's leading spaces: use \\x20 or a non-continued literal"
    return [(p, frl_line(s, pos), "R1", msg) for pos, ws in frl_scan(s)[1] if ws]


def frl_r2(p, s):
    st, pairs = [], {")": "(", "]": "[", "}": "{"}
    t = frl_scan(s)[0]
    for k, ch in enumerate(t):
        if ch in "([{":
            st.append((ch, k))
        elif ch in pairs:
            if not st or st[-1][0] != pairs[ch]:
                return [(p, frl_line(t, k), "R2", "unbalanced " + ch)]
            st.pop()
    return [(p, frl_line(t, k), "R2", "unclosed " + ch) for ch, k in st[:1]]


def frl_top(t):
    """Text at brace depth 0 only (nested bodies blanked)."""
    d, out = 0, []
    for ch in t:
        d += ch == "{"
        out.append(ch if d == 0 or ch == "\n" else " ")
        d -= ch == "}"
    return "".join(out)


def frl_items(s):
    top = frl_top(frl_scan(s)[0])
    names = set(re.findall(r"\bpub\s+(?:fn|struct|enum|const|static|type|trait|mod)\s+(\w+)", top))
    return names | set(re.findall(r"\bpub\s+use\s+[^;]*?(\w+)\s*;", top))


def frl_crates(fs):
    return sorted({k.split("/")[1] for k in fs if k.startswith("crates/")})


def frl_r3(fs):
    res = []
    for c in frl_crates(fs):
        lib = "crates/%s/src/lib.rs" % c
        if lib not in fs:
            continue
        t = frl_scan(fs[lib])[0]
        decl = set(re.findall(r"\b(?:pub\s+)?mod\s+(\w+)\s*;", t))
        for m in re.finditer(r"\bpub\s+mod\s+(\w+)\s*;", t):
            f = "crates/%s/src/%s" % (c, m.group(1))
            if f + ".rs" not in fs and f + "/mod.rs" not in fs:
                res.append((lib, frl_line(t, m.start()), "R3", "missing file for mod " + m.group(1)))
        for k in fs:
            q = k.split("/")
            if k.startswith("crates/%s/src/" % c) and len(q) == 4 and q[3].endswith(".rs") and q[3] not in ("lib.rs", "main.rs"):
                if q[3][:-3] not in decl:
                    res.append((k, 1, "R3", "not declared in lib.rs"))
    return res


def frl_resolve(fs, crate, segs):
    d = "crates/%s/src/" % crate.replace("_", "-")
    if d + "lib.rs" not in fs or not segs or segs[0] in ("self", "*"):
        return True
    top = frl_items(fs[d + "lib.rs"])
    mod = d + segs[0] + ".rs"
    if mod not in fs and d + segs[0] + "/mod.rs" in fs:
        mod = d + segs[0] + "/mod.rs"
    if segs[0] not in top:
        return False
    if mod in fs and len(segs) > 1 and segs[1] not in ("self", "*"):
        return segs[1] in frl_items(fs[mod])
    return True


def frl_expand(p):
    p = p.strip()
    i = p.find("{")
    if i < 0:
        return [[x.strip() for x in re.sub(r"\s+as\s+\w+$", "", p).split("::") if x.strip()]]
    pre = [x.strip() for x in p[:i].split("::") if x.strip()]
    inner, parts, d, cur = p[i + 1:p.rindex("}")], [], 0, ""
    for ch in inner:
        d += ch == "{"
        d -= ch == "}"
        if ch == "," and d == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [pre + sub for part in parts + [cur] if part.strip() for sub in frl_expand(part)]


def frl_r4(fs):
    res = []
    for k, s in sorted(fs.items()):
        if not k.endswith(".rs"):
            continue
        t = frl_scan(s)[0]
        for m in re.finditer(r"\buse\s+(?:::)?(%s)::([^;]*);" % frl_CR, t):
            for segs in frl_expand(m.group(2)):
                if not frl_resolve(fs, m.group(1), segs):
                    res.append((k, frl_line(t, m.start()), "R4", "unresolved use %s::%s" % (m.group(1), "::".join(segs))))
        rest = re.sub(r"\buse\s+[^;]*;", lambda m: re.sub(r"[^\n]", " ", m.group(0)), t)
        for m in re.finditer(r"\b(%s)::(\w+)(?:::(\w+))?" % frl_CR, rest):
            if not frl_resolve(fs, m.group(1), [x for x in m.groups()[1:] if x]):
                res.append((k, frl_line(t, m.start()), "R4", "unresolved path " + m.group(0)))
    return res


def frl_deps(toml):
    names, sec = set(), ""
    for ln in toml.splitlines():
        h = re.match(r"\s*\[+([\w.-]+)\]+", ln)
        if h:
            sec = h.group(1)
        m = re.match(r"\s*([\w-]+)\s*=", ln)
        if m and sec in ("dependencies", "dev-dependencies"):
            names.add(m.group(1).replace("-", "_"))
        if m and sec == "package" and m.group(1) == "name":
            names.add(re.search(r'"([^"]+)"', ln).group(1).replace("-", "_"))
    return names


def frl_r5(fs):
    res = []
    for k, s in sorted(fs.items()):
        if not k.endswith(".rs"):
            continue
        t = frl_scan(s)[0]
        seen = {}
        for m in re.finditer(r"#\[test\]\s*(?:#\[[^\]]*\]\s*)*(?:pub\s+)?fn\s+(\w+)", t):
            if m.group(1) in seen:
                res.append((k, frl_line(t, m.start()), "R5", "duplicate test fn " + m.group(1)))
            seen[m.group(1)] = 1
        q = k.split("/")
        if len(q) == 4 and q[2] == "tests":
            ok = frl_deps(fs.get("crates/%s/Cargo.toml" % q[1], "")) | {"std", "core", "alloc", "crate", "self", "super"}
            for m in re.finditer(r"^\s*(?:pub\s+)?use\s+(?:::)?(\w+)", t, re.M):
                if m.group(1) not in ok:
                    res.append((k, frl_line(t, m.start()), "R5", "crate not in Cargo.toml: " + m.group(1)))
    return res


def frl_r6(fs):
    res = []
    root = fs.get("Cargo.toml", "")
    mm = re.search(r"members\s*=\s*\[(.*?)\]", root, re.S)
    members = re.findall(r'"([^"]+)"', mm.group(1)) if mm else []
    for m in members:
        if m + "/Cargo.toml" not in fs:
            res.append(("Cargo.toml", 1, "R6", "workspace member missing: " + m))
    for k, s in sorted(fs.items()):
        if not k.endswith("Cargo.toml"):
            continue
        for p in re.findall(r'\{[^}]*path\s*=\s*"([^"]+)"', s):
            if posixpath.normpath(posixpath.join(posixpath.dirname(k), p)) + "/Cargo.toml" not in fs:
                res.append((k, 1, "R6", "path dependency missing: " + p))
        d = posixpath.dirname(k)
        if k != "Cargo.toml" and "[package]" in s and (d in members) == bool(re.search(r"^\[workspace\]", s, re.M)):
            res.append((k, 1, "R6", "member must not declare [workspace]; a detached crate must"))
    return res


def frl_r7(fs):
    rows = []
    for k, s in sorted(fs.items()):
        if "/src/" not in k or not k.endswith(".rs"):
            continue
        t = frl_scan(s)[0]
        for m in reversed(list(re.finditer(r"#\[cfg\(test\)\]\s*(?:pub\s+)?mod\s+\w+\s*\{", t))):
            d, j = 1, m.end()
            while j < len(t) and d:
                d += (t[j] == "{") - (t[j] == "}")
                j += 1
            t = t[:m.start()] + t[j:]
        rows.append((k, [len(re.findall(r + r"\s*[(!]", t)) for r in (r"\bunwrap", r"\bexpect", r"\bpanic", r"\btodo")]))
    return rows


def frl_load(root=frl_ROOT):
    fs = {"Cargo.toml": (root / "Cargo.toml").read_text()}
    for f in sorted((root / "crates").rglob("*")):
        if f.is_file() and f.suffix in (".rs", ".toml") and "target" not in f.parts:
            fs[f.relative_to(root).as_posix()] = f.read_text()
    return fs


def frl_each(rule, fs):
    return [f for k, s in sorted(fs.items()) if k.endswith(".rs") for f in rule(k, s)]


class frl_TestFcmdRustLint(unittest.TestCase):
    TRAP = 'let s = "a\\\n    draft 2";'
    LIB = 'pub mod a;\npub const Z: u8 = 1;\n'
    MOD = 'pub fn f() {}\npub struct S;\nfn private() {}\nmod t { pub fn nested() {} }\n'

    def clean(self, found):
        self.assertEqual([], found, "\n".join("%s:%d: %s %s" % f for f in found))

    def test_repo_r1(self): self.clean(frl_each(frl_r1, frl_load()))
    def test_repo_r2(self): self.clean(frl_each(frl_r2, frl_load()))
    def test_repo_r3(self): self.clean(frl_r3(frl_load()))
    def test_repo_r4(self): self.clean(frl_r4(frl_load()))
    def test_repo_r5(self): self.clean(frl_r5(frl_load()))
    def test_repo_r6(self): self.clean(frl_r6(frl_load()))

    def test_r7_landed_src_has_no_unwrap_expect_panic_todo_outside_tests(self):
        rows = frl_r7(frl_load())
        self.assertTrue(any(k.endswith("core/src/json.rs") for k, _ in rows))
        self.assertEqual([], [(k, c) for k, c in rows if len(c) != 4 or any(c)])

    def test_r1_flags_the_thread_panel_trap(self):
        self.assertEqual(1, len(frl_r1("x.rs", self.TRAP)))
        self.assertEqual(1, len(frl_r1("x.rs", 'let s = "a\\\n\tb";')))

    def test_r1_accepts_safe_strings(self):
        self.assertEqual([], frl_r1("x.rs", 'let s = "a\\\nb"; let t = "a\\n    b"; let u = "\\x20 x";'))
        self.assertEqual([], frl_r1("x.rs", 'let s = r#"a\\\n  b"#; // "q\\\n  z'))

    def test_tokenizer_hides_non_code(self):
        s = "/* a /* { */ ( */ let c = '{'; let l: &'a str = r##\"}\"#\"##; // )\n"
        self.assertEqual([], frl_r2("x.rs", s))
        self.assertEqual([], frl_r2("x.rs", "fn f<'a>(x: &'a str) { let q = '\\''; let e = \"\\\"{\"; }"))

    def test_r2_flags_unbalanced(self):
        self.assertEqual("R2", frl_r2("x.rs", "fn f() {\n let a = (1;\n}")[0][2])
        self.assertEqual("R2", frl_r2("x.rs", "impl T {\n fn f() {}\n")[0][2])
        self.assertEqual("R2", frl_r2("x.rs", "fn f() {} }")[0][2])

    def test_r3_modules(self):
        fs = {"crates/c/src/lib.rs": self.LIB, "crates/c/src/a.rs": self.MOD}
        self.assertEqual([], frl_r3(fs))
        self.assertEqual(1, len(frl_r3({"crates/c/src/lib.rs": self.LIB})))
        self.assertEqual(1, len(frl_r3(dict(fs, **{"crates/c/src/orphan.rs": ""}))))
        self.assertEqual([], frl_r3({"crates/c/src/lib.rs": "pub mod a;", "crates/c/src/a/mod.rs": "", "crates/c/src/main.rs": ""}))

    def test_r4_imports(self):
        fs = {"crates/fleet-command-core/src/lib.rs": self.LIB, "crates/fleet-command-core/src/a.rs": self.MOD}
        r4 = lambda body: frl_r4(dict(fs, **{"crates/fleet-command-views/src/v.rs": body}))
        self.assertEqual([], r4("use fleet_command_core::a::{f, S, self};\nuse fleet_command_core::a;\nuse fleet_command_core::Z;"))
        self.assertEqual([], r4("fn g() { fleet_command_core::a::f(); let _: fleet_command_core::a::S; }"))
        self.assertEqual([], r4("use fleet_command_core::a::*;"))
        self.assertEqual(1, len(r4("use fleet_command_core::a::private;")))
        self.assertEqual(1, len(r4("use fleet_command_core::a::{f,\n nested};")))
        self.assertEqual(1, len(r4("use fleet_command_core::nomod::X;")))
        self.assertEqual(1, len(r4("fn g() { fleet_command_core::a::missing(); }")))

    def test_r5_tests(self):
        dup = "#[test]\nfn one() {}\n#[test]\nfn one() {}\n"
        self.assertEqual(1, len(frl_r5({"crates/c/tests/t.rs": dup})))
        self.assertEqual([], frl_r5({"crates/c/tests/t.rs": "#[test]\nfn one() {}\n#[test]\nfn two() {}\n"}))
        toml = '[package]\nname = "my-c"\n[dependencies]\nfoo-bar = { path = "../x" }\n'
        ok = "use my_c::x;\nuse foo_bar::y;\nuse std::fmt;\n"
        self.assertEqual([], frl_r5({"crates/c/tests/t.rs": ok, "crates/c/Cargo.toml": toml}))
        self.assertEqual(1, len(frl_r5({"crates/c/tests/t.rs": "use serde::X;", "crates/c/Cargo.toml": toml})))

    def test_r6_manifests(self):
        root = '[workspace]\nmembers = ["crates/a"]\n'
        a = '[package]\nname = "a"\n[dependencies]\nb = { path = "../b" }\n'
        b = '[package]\nname = "b"\n[workspace]\n'
        fs = {"Cargo.toml": root, "crates/a/Cargo.toml": a, "crates/b/Cargo.toml": b}
        self.assertEqual([], frl_r6(fs))
        self.assertEqual(1, len(frl_r6(dict(fs, **{"Cargo.toml": '[workspace]\nmembers = ["crates/a", "crates/q"]'}))))
        self.assertEqual(1, len(frl_r6({"Cargo.toml": root, "crates/a/Cargo.toml": a})))
        self.assertEqual(1, len(frl_r6(dict(fs, **{"crates/b/Cargo.toml": '[package]\nname = "b"\n'}))))
        self.assertEqual(1, len(frl_r6(dict(fs, **{"crates/a/Cargo.toml": a + "[workspace]\n"}))))

    def test_r7_ignores_cfg_test_modules(self):
        src = "fn f() { x.unwrap(); panic!(\"a\"); }\n#[cfg(test)]\nmod tests { fn g() { y.unwrap(); y.expect(\"z\"); } }\n"
        self.assertEqual([("crates/c/src/a.rs", [1, 0, 1, 0])], frl_r7({"crates/c/src/a.rs": src}))
