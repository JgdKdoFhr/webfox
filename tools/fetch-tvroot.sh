#!/bin/sh
# Copy the TV's runtime libraries into .tools/tvroot so qemu-arm can run our armv7 binaries on the build host.
# The SDK sysroot's glibc 2.12 crashes under modern qemu; the TV's own glibc (2.24 on webOS 4.x) works.
# These are LG firmware files: they stay local (git-ignored) and are never published.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TV=${FXW_TV_SSH:-lgtv}
R=$ROOT/.tools/tvroot
mkdir -p "$R"
ssh "$TV" 'cd / && tar -cf - lib/ld-linux.so.3 lib/ld-2.*.so lib/libc.so.6 lib/libc-2.*.so lib/libpthread* lib/libm.so.6 \
  lib/libm-2.*.so lib/libdl* lib/librt* lib/libresolv* lib/libnss_dns* lib/libnss_files* lib/libgcc_s.so.1 lib/libutil* \
  usr/lib/libstdc++.so.6* etc/nsswitch.conf 2>/dev/null' | tar -xf - -C "$R"
echo "tvroot: $(du -sh "$R" | cut -f1) in $R"
