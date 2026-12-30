#!/usr/bin/env bash
# Write the manifest Homebrew Channel reads for a release:   tools/homebrew-manifest.sh <ipk> <tag>
#
# The release workflow attaches it to every release, next to the IPK, as <app id>.manifest.json. The listing in
# webosbrew/apps-repo (draft: webos/homebrew/) points to the one of the latest release. Format:
# https://repo.webosbrew.org/schemas/api/PackageManifest.json
set -euo pipefail
ipk=${1:?usage: tools/homebrew-manifest.sh <ipk> <tag>}
tag=${2:?usage: tools/homebrew-manifest.sh <ipk> <tag>}
repo=https://github.com/JgdKdoFhr/webfox
APP=io.github.jgdkdofhr.webfox
name=$(basename "$ipk")
ver=${name#"${APP}_"}; ver=${ver%_arm.ipk}
[[ $name == "${APP}_${ver}_arm.ipk" && $tag == "v$ver" ]] || { echo "$name does not belong to $tag"; exit 1; }
out=$(dirname "$ipk")/$APP.manifest.json
cat > "$out" <<EOF
{
  "id": "$APP",
  "version": "$ver",
  "type": "native",
  "title": "webfox",
  "appDescription": "Gecko browser (the engine of Firefox) with extensions, made for the remote",
  "iconUri": "https://raw.githubusercontent.com/JgdKdoFhr/webfox/$tag/branding/largeIcon.png",
  "sourceUrl": "$repo",
  "rootRequired": false,
  "ipkUrl": "$repo/releases/download/$tag/$name",
  "ipkHash": { "sha256": "$(sha256sum "$ipk" | cut -d' ' -f1)" },
  "ipkSize": $(stat -c %s "$ipk")
}
EOF
echo "wrote $out"
