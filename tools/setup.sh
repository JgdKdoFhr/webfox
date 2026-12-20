#!/bin/sh
# Set up the project-local build/test environment. Nothing is installed system-wide:
# everything goes to ./.tools, ./toolchain and ./.mozbuild (all git-ignored); only direnv goes to ~/.local/bin.
# Requirements on the host: curl, tar, dpkg-deb + apt-get (Debian/Ubuntu/Kali; only used to *download* packages).
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
T=$ROOT/.tools
mkdir -p "$T/bin" "$T/deb" "$HOME/.local/bin"

step() { printf '\n== %s\n' "$*"; }

step "direnv -> ~/.local/bin"
if ! command -v direnv >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/direnv" ]; then
  DV=$(curl -fsSL https://api.github.com/repos/direnv/direnv/releases/latest | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p')
  curl -fsSL -o "$HOME/.local/bin/direnv" "https://github.com/direnv/direnv/releases/download/$DV/direnv.linux-amd64"
  chmod +x "$HOME/.local/bin/direnv"
  echo "add to your shell rc:  eval \"\$(direnv hook bash)\""
fi
"$HOME/.local/bin/direnv" version 2>/dev/null || direnv version

step "webOS toolchain (buildroot-nc4, arm-webos-linux-gnueabi)"
SDK_TAG=${SDK_TAG:-2026.11-webos}
if [ ! -x "$ROOT/toolchain/arm-webos-linux-gnueabi_sdk-buildroot/bin/arm-webos-linux-gnueabi-gcc" ]; then
  mkdir -p "$ROOT/toolchain"
  curl -fsSL "https://github.com/openlgtv/buildroot-nc4/releases/download/$SDK_TAG/arm-webos-linux-gnueabi_sdk-buildroot-x86_64.tar.gz" \
    | tar -xz -C "$ROOT/toolchain"
fi
(cd "$ROOT/toolchain/arm-webos-linux-gnueabi_sdk-buildroot" && ./relocate-sdk.sh >/dev/null)

step "qemu-user, xz, unzip, make, m4, bzip2 (Debian packages unpacked into .tools, not installed)"
(cd "$T/deb" && for p in qemu-user xz-utils unzip make m4 bzip2; do
   apt-get download -q "$p" >/dev/null 2>&1 || { echo "   ERROR: package $p not available"; exit 1; }; done)
for d in "$T"/deb/*.deb; do dpkg-deb -x "$d" "$T/root"; done
ln -sf "$T/root/usr/bin/qemu-arm" "$T/bin/qemu-arm"
ln -sf "$T/root/usr/bin/xz" "$T/bin/xz"
for b in unzip make m4 bzip2; do ln -sf "$T/root/usr/bin/$b" "$T/bin/$b"; done
ln -sf "$T/root/usr/bin/make" "$T/bin/gmake"

step "uv + Python (project-local)"
curl -fsSL https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-gnu.tar.gz \
  | tar -xz -C "$T" --strip-components=1
mv -f "$T/uv" "$T/uvx" "$T/bin/"
UV_PYTHON_INSTALL_DIR="$T/python" UV_CACHE_DIR="$T/uv-cache" "$T/bin/uv" python install 3.12 >/dev/null

if [ -n "${SETUP_SKIP_RUST:-}" ]; then step "done (Rust skipped)"; exit 0; fi

step "Rust (rustup in .tools) + armv7 soft-float target"
export RUSTUP_HOME="$T/rustup" CARGO_HOME="$T/cargo"
if [ ! -x "$CARGO_HOME/bin/rustup" ]; then
  curl -fsSL https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal >/dev/null
fi
"$CARGO_HOME/bin/rustup" target add armv7-unknown-linux-gnueabi >/dev/null

step "done"
echo "Next: 'direnv allow' in $ROOT, then tools/fetch-tvroot.sh (needs a TV in developer mode) for qemu tests."
