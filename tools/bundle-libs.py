#!/usr/bin/env python3
"""Copy every shared library an ELF needs (recursively) from the cross sysroot into an app's lib/ dir,
except libraries that must come from the TV itself.

usage: bundle-libs.py [--have <dir>] <sysroot> <dest lib dir> <elf> [<elf> ...]
  --have <dir>: libraries already shipped in <dir> (e.g. Firefox's own libxul, NSS) are not copied

Never bundled (from the TV): glibc parts, the GPU driver (EGL/GLES, Mali) and LG's libwayland-egl
(its ABI must match the Mali driver). Everything else - including newer glib, wayland-client, libstdc++ -
is shipped with the app, because webOS 4.x has much older versions.
"""
import os
import re
import shutil
import subprocess
import sys

FROM_TV = re.compile(r"^(ld-linux.*|libc\.so.*|libm\.so.*|libpthread\.so.*|libdl\.so.*|librt\.so.*|libutil\.so.*|"
                     r"libresolv\.so.*|libnss_.*|libgcc_s\.so.*|libEGL.*|libGLES.*|libmali.*|libwayland-egl\.so.*)$")

args = sys.argv[1:]
have = set()
if args[:1] == ["--have"]:
    have = set(os.listdir(args[1]))
    args = args[2:]
sysroot, dest, *elfs = args
readelf = os.path.join(os.environ["WEBOS_SDK"], "bin", os.environ["WEBOS_TRIPLE"] + "-readelf")
search = [os.path.join(sysroot, d) for d in ("usr/lib", "lib")]
os.makedirs(dest, exist_ok=True)


def needed(path):
    out = subprocess.run([readelf, "-d", path], capture_output=True, text=True).stdout
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", out)


def find(name):
    for d in search:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return os.path.realpath(p)
    return None


seen, missing, todo = set(), set(), list(elfs)
while todo:
    for lib in needed(todo.pop()):
        if lib in seen or lib in have or FROM_TV.match(lib):
            continue
        seen.add(lib)
        p = find(lib)
        if not p:
            missing.add(lib)
            continue
        target = os.path.join(dest, lib)
        shutil.copy2(p, target)   # copy under its SONAME
        # Each bundled lib finds its siblings itself. Some sysroot libs carry an (even empty) RUNPATH, which would
        # disable the executable's RPATH for their own dependencies -> force DT_RPATH=$ORIGIN on every copy.
        subprocess.run(["patchelf", "--force-rpath", "--set-rpath", "$ORIGIN", target], check=True)
        todo.append(p)

total = sum(os.path.getsize(os.path.join(dest, f)) for f in os.listdir(dest))
print(f"bundled {len(seen) - len(missing)} libraries, {total / 1048576:.1f} MB")
if missing:
    print("NOT FOUND (expected from the TV?):", " ".join(sorted(missing)))
