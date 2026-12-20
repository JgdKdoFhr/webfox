#!/usr/bin/env bash
# Fetch Mozilla's clang and the x86_64 host sysroot into $MOZBUILD_STATE_PATH if they are missing.
# Needed by mozconfigs/webos (both by path) and by tools/build-webos-deps.sh (clang as the build-machine compiler).
# A desktop configure bootstraps them (the webos configure can't: its sysroots are given explicitly).
set -euo pipefail
: "${FXW_ROOT:?run inside the direnv environment}"
if [ -x "$MOZBUILD_STATE_PATH/clang/bin/clang" ] && [ -d "$MOZBUILD_STATE_PATH/sysroot-x86_64-linux-gnu" ]; then
  exit 0
fi
[ -d "$FXW_SRC" ] || "$FXW_ROOT/tools/firefox-source.sh" fetch
mkdir -p "$FXW_ROOT/build/logs"
echo "bootstrapping Mozilla clang + host sysroot (desktop configure)"
cd "$FXW_SRC"
MOZCONFIG="$FXW_ROOT/mozconfigs/desktop" MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=pip \
  ./mach --no-interactive configure >"$FXW_ROOT/build/logs/bootstrap.log" 2>&1 \
  || { tail -20 "$FXW_ROOT/build/logs/bootstrap.log"; exit 1; }
