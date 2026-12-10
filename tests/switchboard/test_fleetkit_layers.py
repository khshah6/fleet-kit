"""Layer guard for the fleetkit package: cli -> {switchboard, hud} -> {decisions, floor, swarm} -> fsm4 -> fsm -> core (AST only)."""
from __future__ import annotations

import ast
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

REPO = Path(__file__).resolve().parents[2]
_LOW = {"fsm4": {"fsm", "core"}, "fsm": {"core"}, "core": set()}
_MID = {name: {"fsm4", "fsm", "core"} for name in ("decisions", "floor", "swarm", "trace")}
_TOP = {name: {"decisions", "floor", "swarm", "fsm4", "fsm", "core"} for name in ("switchboard", "hud")}
# The ONE constant: layer -> the other layers it may import (itself is always allowed).
ALLOWED = dict(_LOW)
ALLOWED.update(_MID)
ALLOWED.update(_TOP)
ALLOWED["cli"] = set(ALLOWED) - {"cli"}
_BIN_MODULES = {p.stem for p in (REPO / "bin").glob("*.py")} | {p.stem for p in (REPO / "tools").glob("*.py")} | {"bin", "tools"}


def _layer_of(root: Path, path: Path):
    parts = path.relative_to(root).parts
    return parts[1] if len(parts) > 2 else None   # fleetkit/<layer>/...; None for fleetkit/*.py


def _package_of(root: Path, path: Path):
    return list(path.relative_to(root).parent.parts)


def _targets(node, package):
    """(kind, name) for each import: kind 'layer' for fleetkit.<layer>, else 'other' with the top-level name."""
    if isinstance(node, ast.Import):
        names = [a.name.split(".") for a in node.names]
    elif node.level:
        base = package[: len(package) - node.level + 1]
        names = [base + (node.module.split(".") if node.module else [])]
        if not node.module:
            names = [base + [a.name] for a in node.names]
    else:
        names = [(node.module or "").split(".")]
        if node.module == "fleetkit":   # `from fleetkit import swarm` names a layer
            names = [["fleetkit", a.name] for a in node.names]
    out = []
    for parts in names:
        if parts[0] != "fleetkit":
            out.append(("other", parts[0]))
        elif len(parts) > 1:
            out.append(("layer", parts[1]))
    return out


def violations(root: Path):
    """A list of messages for every breach under root/fleetkit."""
    found = []
    stdlib = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names)
    for path in sorted((root / "fleetkit").rglob("*.py")):
        layer, rel = _layer_of(root, path), path.relative_to(root)
        if layer is not None and layer not in ALLOWED:
            found.append("%s: unknown subpackage fleetkit/%s (add it to ALLOWED)" % (rel, layer))
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found.extend(_check(rel, layer, _targets(node, _package_of(root, path)), stdlib))
    return found


def _is_stdlib(name, stdlib):
    if stdlib:
        return name in stdlib or name == "__future__"
    spec = importlib.util.find_spec(name)   # Python < 3.10: no stdlib list; third party lives in site/dist-packages
    return spec is not None and "-packages" not in str(spec.origin or "")


def _check(rel, layer, targets, stdlib):
    out = []
    for kind, name in targets:
        if kind == "layer":
            if layer is not None and name != layer and name not in ALLOWED.get(layer, ()):
                out.append("%s: layer %s may not import fleetkit.%s" % (rel, layer, name))
            elif name not in ALLOWED:
                out.append("%s: unknown subpackage fleetkit.%s" % (rel, name))
        elif name in _BIN_MODULES:
            out.append("%s: imports bin/ or tools/ module %s" % (rel, name))
        elif not _is_stdlib(name, stdlib):
            out.append("%s: third-party import %s" % (rel, name))
    return out


def _tree(files):
    tmp = tempfile.TemporaryDirectory()
    for name, text in files.items():
        path = Path(tmp.name) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp


class TestFleetkitLayers(unittest.TestCase):
    def test_the_real_package_obeys_the_layer_map(self):
        self.assertEqual(violations(REPO), [])

    def test_core_may_not_import_swarm(self):
        with _tree({"fleetkit/core/a.py": "from fleetkit.swarm import x\n"}) as tmp:
            self.assertIn("layer core may not import fleetkit.swarm", "\n".join(violations(Path(tmp))))

    def test_hud_may_not_import_switchboard_even_relatively(self):
        with _tree({"fleetkit/hud/a.py": "from .. import switchboard\n", "fleetkit/hud/b.py": "from ..switchboard import x\n"}) as tmp:
            self.assertEqual(len(violations(Path(tmp))), 2)

    def test_from_fleetkit_import_layer_is_refused(self):
        with _tree({"fleetkit/core/a.py": "from fleetkit import swarm\n"}) as tmp:
            self.assertEqual(len(violations(Path(tmp))), 1)

    def test_siblings_of_one_tier_are_refused(self):
        with _tree({"fleetkit/floor/a.py": "import fleetkit.decisions\n"}) as tmp:
            self.assertEqual(len(violations(Path(tmp))), 1)

    def test_unknown_subpackage_names_the_file(self):
        with _tree({"fleetkit/mystery/a.py": "x = 1\n"}) as tmp:
            self.assertIn("fleetkit/mystery/a.py", violations(Path(tmp))[0])

    def test_third_party_and_bin_imports_are_refused(self):
        with _tree({"fleetkit/core/a.py": "import requests\nimport waiting_on\n"}) as tmp:
            self.assertEqual(len(violations(Path(tmp))), 2)

    def test_a_legal_tree_passes(self):
        files = {"fleetkit/__init__.py": "", "fleetkit/core/a.py": "import os\n", "fleetkit/fsm4/a.py": "from fleetkit.core import a\n",
                 "fleetkit/swarm/a.py": "from ..core import a\nfrom ..fsm4 import a as b\n", "fleetkit/cli/a.py": "from fleetkit.hud import a\n"}
        with _tree(files) as tmp:
            self.assertEqual(violations(Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
