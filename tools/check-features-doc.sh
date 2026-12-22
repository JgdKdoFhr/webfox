#!/usr/bin/env bash
# Checks that docs/FEATURES.md names everything webfox switches off or changes, so users can see it (#45):
#   - every pref in the webfox-webos.js block of tools/package-webos.sh
#   - every --disable-* / --without-* build option in mozconfigs/webos
#   - every file the package script removes from the Firefox package
#   - every MOZ_DISABLE_* / crash-reporter / allocator switch the launcher sets
# Each name must appear in backticks, e.g. `fission.autostart` or `--disable-webrtc`.
set -euo pipefail
cd "$(dirname "$0")/.."
doc=${FEATURES_DOC:-docs/FEATURES.md}
[ -f "$doc" ] || { echo "::error::$doc is missing"; exit 1; }

names() {
  # prefs in the heredoc that writes webfox-webos.js
  sed -n "/<<'PREFS'/,/^PREFS\$/p" tools/package-webos.sh | grep -oE '^(sticky_)?pref\("[^"]+"' | cut -d'"' -f2
  # build options
  grep -oE -- '^ac_add_options --(disable|without)-[a-z0-9-]+' mozconfigs/webos | cut -d' ' -f2
  # files removed from the package: rm -rf "$A"/firefox/{a,b,c}
  grep -oE '"\$A"/firefox/\{[^}]+\}' tools/package-webos.sh | sed 's/.*{//; s/}//' | tr ',' '\n'
  # launcher switches
  grep -oE 'setenv\("(MOZ_DISABLE_[A-Z_]+|MOZ_CRASHREPORTER_DISABLE|MALLOC_OPTIONS)"' webos/launcher/webfox.c | cut -d'"' -f2
}

all=$(names | sort -u)
[ "$(printf '%s\n' "$all" | grep -c .)" -gt 100 ] || { echo "::error::found too few names, is the extraction broken?"; exit 1; }
missing=0
while IFS= read -r n; do
  if ! grep -qF -- "\`$n\`" "$doc"; then
    echo "::error file=$doc::not documented: $n"
    missing=$((missing + 1))
  fi
done <<<"$all"
if [ "$missing" -gt 0 ]; then
  echo "$missing switched-off or changed items are not named in $doc (what users notice, why, how to switch it back on)."
  exit 1
fi
echo "$doc names all $(printf '%s\n' "$all" | grep -c .) items"
