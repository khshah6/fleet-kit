# Lean 4.36 static review of the hand-written Lean sources

**NOT VERIFIED: no compiler was available. Every item below is a hypothesis from reading the source and the
vendored `fsm/FleetKernel/Plan/*.lean` conventions; none was run.** Lean exemption: documentation only, no Lean file is
edited. The Plan files are vendored and must never be touched.

Format: `file:line | construct | why it may fail on 4.36 | smallest candidate fix`. Line numbers are as of this commit.

## HIGH

1. `fsm/FleetCommandFsm/CanonicalViewModel.lean:322,324` (also `DispatchQueue.lean:224,226`, `ScopedCosThread.lean:225,227`,
   `InitiativeProgress.lean:224`, and the other `vectors_*` theorems) | `by decide` over `vectors.all checkVector` with
   30 to 35 vectors | `decide` evaluates the instance with the elaborator's whnf; long lists of structures hit
   `maxRecDepth` or "failed to reduce to true/false", and 4.36 `decide` is stricter about opaque/irreducible defs |
   `set_option maxRecDepth 8192 in` before the theorem, or `by decide +kernel` (kernel reduction, adds no axiom; do not
   use `native_decide`, the plan forbids extra axioms). Confirm: `lake build FleetCommandFsm`.
2. `fsm/FleetCommandFsm/DispatchQueue.lean:230-241` | `simp [step, h]`, `cases a <;> simp [step] <;> split <;> simp`,
   `simp [before]; omega` | simp-set and lemma names changed a lot since 4.12; `<;>` chains fail with "no goals" or
   leave goals, and `simp [before]` may close or reshape the goal so `omega` errors | replace the chain by
   `by cases a <;> simp_all [step]` or `first | omega | simp_all`, adjust after the real error. Confirm:
   `lake build FleetCommandFsm`.
3. `fsm/FleetKernel/Rpc.lean:20-22` | `RBNode.fold`, `Array.qsort`, `Json.mkObj s.toList` | `kvs.fold f init` takes
   `(f : σ → (k : String) → Json → σ)` then the initial value: the call order matches, but `Array.qsort` default
   arguments (`lt`, `low`, `high`) and the `a.1 < b.1` Prop-to-Bool coercion were reshaped; `Array.qsort` may need
   `import Init.Data.Array.QSort` if it is no longer in the prelude | write the comparator as `decide (a.1 < b.1)`
   and, if unknown, add the import. Confirm: `lake build FleetKernel.Rpc`.
4. `fsm/FleetKernel/Services.lean:203-210` | `kvs.fold (fun acc k v => do ...) (.ok [])` with `match` inside a `do`
   lambda in `Except` | the lambda body `do` needs its monad inferred from the `σ` of `fold`; elaboration order can fail
   with "typeclass instance problem is stuck" | give `(.ok [] : Except String (List (String × Nat)))` and a type ascription
   on `acc`. Confirm: `lake build FleetKernel.Services`.

## MEDIUM

5. `fsm/FleetKernel/Services.lean:1-6` and `FleetKernel/Json/*.lean:1-3` | non-`module` files doing plain `import` of
   `module` files (`FleetKernel.Plan.*`) | Allowed on 4.36 (a non-module file may import module files; the reverse is
   rejected). The risk is only visibility: the Plan files use `@[expose] public section`, so definitions are visible,
   but `theorem` bodies and `private` names are not usable by `decide`/`rfl` in our files | none now; do not rely on
   unfolding Plan definitions in proofs. Confirm: `lake build FleetKernel.Services`.
6. `fsm/FleetKernel/Services.lean:20-22` | unqualified Plan names through `open LungSpec.FeatureDagPlan`,
   `open LungSpec.WaveProgressGate`, `open LungSpec.ScheduleScore` | the `open`s are present, so unqualified use is
   expected to resolve; an ambiguity is possible if two namespaces define the same short name (for example `Item`,
   `itemLt`) | qualify the clashing name, or use `open ... in`. Confirm: `lake build FleetKernel.Services`.
7. `fsm/FleetKernel/Rpc.lean:28,55,58-62` | `Json.mkObj [("kernel", "fleet-kernel"), ...]`, `Json.num code` with `code : Int`,
   `Json.num vs.size` | relies on `Coe String Json`, `Coe Nat JsonNumber`, `Coe Int JsonNumber` inside tuple literals; the
   coercion may not fire inside a tuple when the expected type is not yet known | write `Json.str "..."` and
   `Json.num (code : Int)` explicitly. Confirm: `lake build FleetKernel.Rpc`.
8. `fsm/FleetKernel/Services.lean:43,74` and `Rpc.lean`, `Json/*.lean` | `Json.getNat?`, `getBool?`, `getArr?`, `getStr?`,
   `getObjVal?` | these are expected to exist with `Except String` results on 4.36 (hypothesis); `getNat?` rejects numbers with a fraction or
   exponent, which a decoder may see for `1e2` | none; keep the error branch. Confirm:
   `lake build FleetKernel.Json.DispatchQueue`.
9. `fsm/FleetKernel/Services.lean:217` | `List.eraseDups` | exists, but needs `BEq String`; was moved between files | none
   expected; fallback `List.eraseDups` to `(xs.toArray.qsort ...)` check. Confirm: `lake build FleetKernel.Services`.
10. `fsm/lakefile.toml` `[[require]]` | `name`, `git`, `rev`, `subDir` | keys are valid for the Lake of 4.36, but the
    `name` must equal the package name declared in the sub-directory's own lakefile, and the vbm packages are required
    but no Lean file imports them (see item 14), so only resolution can fail | check
    `lake update` output; fix `name` or `subDir` to match the directory of each library inside the pinned vbm checkout (`lib/vbm-jsonrpc`, `lib/vbm-dispatcher`) and the package name in that directory's own lakefile.
    Confirm: `lake update` then `lake build FleetKernel`.
11. `fsm/lakefile.toml` `[[lean_lib]] name = "FleetKernel"` | default `roots`/`globs` | only the root module is a root;
    submodules build because they are imported, so `FleetKernel/Plan/*` and `Json/*` build only via `Services` and
    `Registry` | add `globs = ["FleetKernel.+"]` if a module must build alone. Confirm: `lake build FleetKernel`.

## LOW

12. `fsm/FleetKernelMain.lean:5-47` | `main : List String → IO UInt32`, `IO.getStdin`, `IO.FS.Stream.getLine/putStrLn/flush`
    | valid on 4.36; `;` between statements in a `match` arm of a `do` block is accepted; `getLine` returns `""` at EOF
    as the loop assumes | none. Confirm: `lake build fleet-kernel`.
13. `fsm/FleetKernelMain.lean:28` | `partial def serve` in `IO Unit` | fine (`IO Unit` is inhabited); no `unsafe` is used anywhere
    | none.
14. `fsm/FleetKernel/Rpc.lean` | vbm-jsonrpc | NOT used: no Lean file imports a vbm library; `Rpc.lean` only shares the
    contract (newline-delimited JSON-RPC 2.0 and the error codes) and uses `Lean.Data.Json` | none.
15. `fsm/FleetKitFsm/*.lean`, `FleetCommandFsm/*.lean` | `deriving DecidableEq, Repr` on enums and structures | supported;
    a structure holding a `List` of structures derives `DecidableEq` fine | none. No `ToJson`/`FromJson` derive or instance
    is used: the adapters encode and decode by hand with `mkObj`/`getObjVal?`.
16. Whole tree | `termination_by`, `decreasing_by`, `unsafe`, `native_decide` | none found by grep; recursion is
    structural (`insertSorted` on a list) | if 4.36 rejects a structural definition, add `termination_by xs.length`.
17. `String`/`List`/`Array` API: grep found only `String.toNat?`, `String.drop`, `Array.toList`, `List.lookup`, `List.find?`,
    `List.filter`, `List.mapM`, `Array.push`, `String.trim`; are all expected to still exist on 4.36 (hypothesis; some `List` lookups are
    deprecated in favour of `List.find?` forms and would only warn) | none.

## How to confirm

Run in `fsm/`: `lake build FleetCommandFsm` (items 1, 2), then `lake build FleetKernel.Rpc FleetKernel.Services`
(items 3, 4, 7), then `lake build` for the lot. Toolchain and pin: `docs/plans/fleet-kernel-toolchain.md`.
