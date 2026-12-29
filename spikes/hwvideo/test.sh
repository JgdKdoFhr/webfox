#!/usr/bin/env bash
# Runs hwvideo.c without a window against the fake LG libraries (mock-lg.cpp) in qemu-arm, all cases in parallel.
# Needs the TV's C library (.tools/tvroot, tools/fetch-tvroot.sh) and the clip.
set -euo pipefail
cd "$(dirname "$0")"; ROOT=$(cd ../.. && pwd)
SDK=$ROOT/toolchain/arm-webos-linux-gnueabi_sdk-buildroot/bin/arm-webos-linux-gnueabi
T=$ROOT/build/hwvideo/test; mkdir -p "$T"
"$SDK-gcc" -std=gnu11 -O1 -g -Wall -DHWV_NOWINDOW -o "$T/hwvideo" hwvideo.c -lpthread -ldl
"$SDK-g++" -O1 -g -Wall -fPIC -shared -static-libstdc++ -o "$T/libplayerAPIs.so.1" mock-lg.cpp -lpthread
ln -sf libplayerAPIs.so.1 "$T/libAcbAPI.so.1"
run() { # case, expected exit code, text the log must have
  local rc=0
  MOCK=$1 HWV_SPEED=${HWV_SPEED:-3} HWV_NOWINDOW_STDERR=1 HWV_CLIP=$ROOT/build/hwvideo/clip.hwv \
    "$ROOT/.tools/bin/qemu-arm" -L "$ROOT/.tools/tvroot" -E LD_LIBRARY_PATH="$T" "$T/hwvideo" >"$T/$1.log" 2>&1 || rc=$?
  if [ $rc = "$2" ] && grep -q "$3" "$T/$1.log" && ! grep -q VIOLATION "$T/$1.log"; then echo "ok   $1"
  else echo "FAIL $1 (exit $rc)"; tail -15 "$T/$1.log"; return 1; fi
}
pids=()
run ok 0 'Unload = 1' & pids+=($!)
run noload 2 'FAILED' & pids+=($!)
run busy 0 'load attempt 2' & pids+=($!)
run noready 2 'not ready after' & pids+=($!)
run refuse 2 'giving up' & pids+=($!)
run error 2 'mock error' & pids+=($!)
fail=0; for p in "${pids[@]}"; do wait "$p" || fail=1; done
exit $fail
