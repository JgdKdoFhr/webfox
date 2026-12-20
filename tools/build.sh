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
# mozconfigs/webos uses Mozilla's clang and the x86_64 host sysroot by path; on a fresh checkout they don't exist yet.
# A desktop configure bootstraps both into $MOZBUILD_STATE_PATH (the webos configure can't: its sysroots are explicit).
if [ "$TARGET" = webos ] && { [ ! -x "$MOZBUILD_STATE_PATH/clang/bin/clang" ] || [ ! -d "$MOZBUILD_STATE_PATH/sysroot-x86_64-linux-gnu" ]; }; then
  echo "bootstrapping clang + host sysroot (desktop configure)"
  MOZCONFIG="$FXW_ROOT/mozconfigs/desktop" ./mach --no-interactive configure >"$FXW_ROOT/build/logs/bootstrap.log" 2>&1 \
    || { tail -20 "$FXW_ROOT/build/logs/bootstrap.log"; exit 1; }
fi
LOG="$FXW_ROOT/build/logs/$TARGET-$(date +%Y%m%d-%H%M%S).log"
echo "building $TARGET, log: $LOG"
start=$(date +%s)
if ./mach --no-interactive build "$@" >"$LOG" 2>&1; then rc=0; else rc=$?; fi
echo "mach exit=$rc after $(( ($(date +%s) - start) / 60 )) min"
grep -E " E |ERROR|error\[|error:" "$LOG" | head -40 || true
tail -5 "$LOG"
exit $rc
