#!/usr/bin/env bash
# Firefox ESR source + webfox patch series (patches/firefox/*.patch, git format-patch).
#
#   tools/firefox-source.sh fetch    download FIREFOX_ESR_VERSION (deps/versions.env) into $FXW_SRC as a local git
#                                    repo: commit "pristine" (tagged) + the patch series applied with git am
#   tools/firefox-source.sh export   rewrite patches/firefox/ from the commits pristine..HEAD in $FXW_SRC
#   tools/firefox-source.sh status   list the patch commits and uncommitted changes
#
# Work on Firefox: edit in $FXW_SRC, commit there (one commit per patch, message = patch description), export.
set -euo pipefail
: "${FXW_ROOT:?run inside the direnv environment}"
PATCHES=$FXW_ROOT/patches/firefox
# shellcheck source=/dev/null
. "$FXW_ROOT/deps/versions.env"
VER=$FIREFOX_ESR_VERSION
G() { git -C "$FXW_SRC" "$@"; }

case "${1:-}" in
fetch)
  if [ -e "$FXW_SRC" ]; then echo "$FXW_SRC exists - move it away first"; exit 1; fi
  url=https://archive.mozilla.org/pub/firefox/releases/${VER}esr/source/firefox-${VER}esr.source.tar.xz
  mkdir -p "$FXW_ROOT/build/downloads" "$(dirname "$FXW_SRC")"
  tarball=$FXW_ROOT/build/downloads/firefox-${VER}esr.source.tar.xz
  [ -f "$tarball" ] || curl -fL --retry 3 -o "$tarball" "$url"
  tmp=$(mktemp -d "$(dirname "$FXW_SRC")/.extract.XXXX")
  tar -xJf "$tarball" -C "$tmp"
  mv "$tmp"/firefox-* "$FXW_SRC"
  rmdir "$tmp"
  G init -q -b webfox
  G config core.autocrlf false
  G config gc.auto 0
  G config user.name "${GIT_AUTHOR_NAME:-$(git -C "$FXW_ROOT" config user.name || echo webfox)}"
  G config user.email "${GIT_AUTHOR_EMAIL:-$(git -C "$FXW_ROOT" config user.email || echo webfox@localhost)}"
  G add -A -f .
  G commit -q -m "Firefox ESR $VER (pristine)"
  G tag pristine
  shopt -s nullglob
  p=("$PATCHES"/*.patch)
  if [ ${#p[@]} -gt 0 ]; then G am -q --keep-cr "${p[@]}"; fi
  echo "$FXW_SRC: Firefox ESR $VER + ${#p[@]} patches"
  ;;
export)
  if [ -n "$(G status --porcelain --untracked-files=no)" ]; then
    echo "uncommitted changes in $FXW_SRC - commit them first"; G status --short --untracked-files=no; exit 1
  fi
  mkdir -p "$PATCHES"
  rm -f "$PATCHES"/*.patch
  G format-patch -q --zero-commit --no-signature --no-stat -o "$PATCHES" pristine..HEAD
  ls "$PATCHES"
  ;;
status)
  G log --oneline pristine..HEAD
  G status --short --untracked-files=no
  ;;
*)
  sed -n '2,9p' "$0"; exit 1 ;;
esac
