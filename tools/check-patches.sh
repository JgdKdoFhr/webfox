#!/usr/bin/env bash
# Check that every patch series in patches/<component>/ still applies to the pristine upstream version
# from deps/versions.env, and that generated patches are up to date.
#   tools/check-patches.sh            check (exit 1 if a patch does not apply or is outdated)
#   tools/check-patches.sh --update   rewrite generated patches from their generator (make-patch.py)
# Works without the direnv environment (only needs bash, curl, tar, xz, patch, python3) - used by CI.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
UPDATE=0; [ "${1:-}" = "--update" ] && UPDATE=1
# shellcheck source=../deps/sources.sh
. "$ROOT/deps/sources.sh"
WORK=$ROOT/build/patch-check
mkdir -p "$WORK"
rc=0

for dir in "$ROOT"/patches/*/; do
  name=$(basename "$dir")
  # Firefox patches apply to the Firefox source (tools/firefox-source.sh), not to a deps/ component
  [ "$name" = firefox ] && continue
  entry=""
  for c in "${COMPONENTS[@]}"; do [[ $c == "$name|"* ]] && entry=$c; done
  if [ -z "$entry" ]; then echo "?? patches/$name: no such component in deps/sources.sh"; rc=1; continue; fi
  IFS='|' read -r _ ver url <<<"$entry"
  pristine=$(fetch_source "$WORK/src" "$name" "$ver" "$url")
  echo "== $name $ver"

  # 1) regenerate patches that have a generator, and compare with the committed version
  if [ -f "$dir/make-patch.py" ]; then
    for p in "$dir"/*.patch; do
      gen=$WORK/$name-$(basename "$p")
      if python3 "$dir/make-patch.py" "$pristine" "$dir/webos-shell.xml" "$gen" >/dev/null; then
        if cmp -s "$gen" "$p"; then
          echo "   $(basename "$p"): generator output identical"
        elif [ $UPDATE = 1 ]; then
          cp "$gen" "$p"; echo "   $(basename "$p"): REGENERATED for $name $ver"
        else
          echo "   $(basename "$p"): OUTDATED - generator produces a different patch for $name $ver (run with --update)"; rc=1
        fi
      else
        echo "   $(basename "$p"): GENERATOR FAILED for $name $ver (anchors in make-patch.py no longer match)"; rc=1
      fi
    done
  fi

  # 2) the committed patches must apply cleanly (no fuzz) in order
  tmp=$WORK/apply-$name; rm -rf "$tmp"; cp -a "$pristine" "$tmp"
  for p in "$dir"/*.patch; do
    if out=$(patch -d "$tmp" -p1 --fuzz=0 --forward --batch < "$p" 2>&1); then
      if grep -q "offset" <<<"$out"; then echo "   $(basename "$p"): applies (with offsets)"; else echo "   $(basename "$p"): applies"; fi
    else
      echo "   $(basename "$p"): DOES NOT APPLY"; sed 's/^/      /' <<<"$out" | head -20; rc=1
    fi
  done
  rm -rf "$tmp"
done
exit $rc
