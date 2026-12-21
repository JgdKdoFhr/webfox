#!/usr/bin/env bash
# Build firefox-webos. Usage: tools/build.sh desktop|webos [extra mach args]
# Needs the direnv environment (direnv exec . tools/build.sh desktop).
set -euo pipefail
TARGET=${1:?desktop|webos}; shift
: "${FXW_ROOT:?run inside the direnv environment}"
export MOZCONFIG="$FXW_ROOT/mozconfigs/$TARGET"
export MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=pip   # PyPI packages go into mach's venvs under .mozbuild (project-local)
mkdir -p "$FXW_ROOT/build/logs"
cd "$FXW_SRC"
[ "$TARGET" = webos ] && "$FXW_ROOT/tools/bootstrap-mozbuild.sh"
# Firefox's make rules don't re-run cargo when only RUSTFLAGS change (e.g. in mozconfigs/webos) -> remove the Rust
# library so cargo runs; cargo itself then rebuilds what the new flags affect.
OBJ=$(sed -n 's|^mk_add_options MOZ_OBJDIR=@TOPSRCDIR@/|'"$FXW_SRC"'/|p' "$MOZCONFIG")
RF=$(bash -c 'source "$1" 2>/dev/null; echo "$RUSTFLAGS"' _ "$MOZCONFIG" | sha256sum | cut -c1-16)
if [ -n "$OBJ" ] && [ -d "$OBJ" ] && [ "$(cat "$OBJ/.webfox-rustflags" 2>/dev/null)" != "$RF" ]; then
  find "$OBJ" -maxdepth 3 -name 'libgkrust.a' -path '*/release/*' -delete 2>/dev/null || true
fi
LOG="$FXW_ROOT/build/logs/$TARGET-$(date +%Y%m%d-%H%M%S).log"
echo "building $TARGET, log: $LOG"
start=$(date +%s)
if ./mach --no-interactive build "$@" >"$LOG" 2>&1; then rc=0; else rc=$?; fi
[ "$rc" = 0 ] && [ -n "${OBJ:-}" ] && [ -d "$OBJ" ] && echo "$RF" > "$OBJ/.webfox-rustflags"
echo "mach exit=$rc after $(( ($(date +%s) - start) / 60 )) min"
grep -E " E |ERROR|error\[|error:" "$LOG" | head -40 || true
tail -5 "$LOG"
exit $rc
