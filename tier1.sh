#!/usr/bin/env bash
# Fast tier-1 checks. Each step prints PASS <name>, SKIP <name>: <reason> or FAIL <name>.
set -u
ROOT="${FLEET_TIER1_ROOT:-$(cd "$(dirname "$0")" && pwd)}"
STRICT=0
ONLY=""
usage() {
  cat <<'U'
usage: tier1.sh [--strict] [--only <name>] [--help]
steps: public-names closure size-ceilings lean rust forbidden-tokens
  --strict       turn every SKIP into FAIL (for CI)
  --only <name>  run one step
Exit status is non-zero iff a step FAILed. No network.
U
}
while [ $# -gt 0 ]; do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --strict) STRICT=1 ;;
    --only) shift; ONLY="${1:-}"; [ -n "$ONLY" ] || { usage >&2; exit 2; } ;;
    *) usage >&2; exit 2 ;;
  esac
  shift
done
FAILED=0
pass() { echo "PASS $1"; }
fail() { echo "FAIL $1"; FAILED=1; }
skip() {
  if [ "$STRICT" = 1 ]; then echo "FAIL $1: $2 (strict)"; FAILED=1; else echo "SKIP $1: $2"; fi
}
run() { if "$@" >/dev/null 2>&1; then pass "$NAME"; else fail "$NAME"; fi; }

step_public_names() {
  NAME=public-names
  [ -x "$ROOT/bin/check-public-names" ] || { skip $NAME "bin/check-public-names not found"; return; }
  run bash -c 'cd "$1" && bin/check-public-names' _ "$ROOT"
}
step_closure() {
  NAME=closure
  [ -f "$ROOT/tools/derive-closure" ] || { skip $NAME "tools/derive-closure not found"; return; }
  run bash -c 'cd "$1" && python3 tools/derive-closure --check' _ "$ROOT"
}
step_size_ceilings() {
  NAME=size-ceilings
  [ -f "$ROOT/bin/size_ceilings.py" ] || { skip $NAME "bin/size_ceilings.py not found"; return; }
  local base="${FLEET_TIER1_BASE:-origin/main}"
  git -C "$ROOT" rev-parse --verify --quiet "$base^{commit}" >/dev/null 2>&1 || { skip $NAME "base ref $base not found (set FLEET_TIER1_BASE)"; return; }
  run bash -c 'cd "$1" && python3 bin/size_ceilings.py check --tip "$2" --head HEAD' _ "$ROOT" "$base"
}
step_lean() {
  NAME=lean
  command -v lake >/dev/null 2>&1 || { skip $NAME "lake is not on PATH"; return; }
  [ -f "$ROOT/fsm/lakefile.toml" ] || { skip $NAME "fsm/lakefile.toml not found"; return; }
  run bash -c 'cd "$1/fsm" && lake build' _ "$ROOT"
}
step_rust() {
  NAME=rust
  command -v cargo >/dev/null 2>&1 || { skip $NAME "cargo is not on PATH"; return; }
  local m=""
  for f in "$ROOT/Cargo.toml" "$ROOT"/crates/*/Cargo.toml "$ROOT"/apps/*/Cargo.toml; do
    [ -f "$f" ] && { m="$f"; break; }
  done
  [ -n "$m" ] || { skip $NAME "no Cargo.toml at the root, crates/ or apps/"; return; }
  run bash -c 'cd "$(dirname "$1")" && cargo test --offline' _ "$m"
}
step_forbidden_tokens() {
  NAME=forbidden-tokens
  [ -d "$ROOT/fsm" ] || { skip $NAME "fsm/ not found"; return; }
  # The fsm-proofs job in docs/plans/fsm-proofs.workflow.yml.txt calls this step: the rule has one owner.
  local f rc bad=0
  while IFS= read -r -d '' f; do
    grep -nwE 'sorry|admit|native_decide|axiom' "$f" >&2
    rc=$?
    # grep: 0 = a forbidden token, 1 = none, anything else = an error (fails closed)
    [ "$rc" = 1 ] || bad=1
  done < <(find "$ROOT/fsm" -name '*.lean' -not -path '*/.lake/*' -print0)
  if [ "$bad" = 0 ]; then pass $NAME; else fail $NAME; fi
}

ALL="public-names closure size-ceilings lean rust forbidden-tokens"
if [ -n "$ONLY" ]; then
  case " $ALL " in *" $ONLY "*) ALL="$ONLY" ;; *) echo "unknown step: $ONLY" >&2; exit 2 ;; esac
fi
for s in $ALL; do "step_${s//-/_}"; done
exit "$FAILED"
