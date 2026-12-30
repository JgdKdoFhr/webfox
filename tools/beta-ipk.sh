#!/usr/bin/env bash
# Prepare a tester IPK from a CI build:   tools/beta-ipk.sh [commit]      (default: HEAD, which must be pushed)
#
# Only CI-built IPKs go to testers: a local build contains the build machine's home directory in Firefox's debug and
# build-configuration strings. This script
#   1. downloads the artifact webfox-ipk-<sha> of that commit from the firefox-webos or firefox-webos-hosted
#      workflow, or from the release workflow for a tag (the run must have succeeded; FXW_BETA_RUN=<run id> takes the
#      package of that run instead, also while it is still running: the release workflow checks its own build),
#   2. checks the package: app ID, version = WEBFOX_VERSION at that commit, the About string names that commit (not
#      "-dirty"), no local home directory or Windows user path, none of the strings in FXW_PRIVATE_PATTERNS,
#   3. writes the IPK, its SHA-256 and the tester guide (docs/TESTING.md) to $FXW_BETA_OUT (default build/beta).
#
# Per machine, in .envrc.local (never committed):
#   export FXW_BETA_OUT=/path/to/a/folder           where the files go, e.g. a folder on the Windows side
#   export FXW_PRIVATE_PATTERNS='regex'             extended regex of things that must never be in a package
#                                                   (your LAN addresses, host names, e-mail), checked as well
# Upstream code contains other people's home directories, example private IP addresses and the text "BEGIN PRIVATE
# KEY" (GLib's PEM parser), so the generic patterns of the repository check (CI "no personal data") do not apply here.
set -euo pipefail
cd "$(dirname "$0")/.."
FXW_ROOT=$PWD
APP=io.github.jgdkdofhr.webfox
OUT=${FXW_BETA_OUT:-$FXW_ROOT/build/beta}

sha=$(git rev-parse --verify "${1:-HEAD}^{commit}")
short=${sha:0:7}
git branch -r --contains "$sha" | grep -q . || { echo "$short is not pushed; CI has not built it"; exit 1; }
want=$(git show "$sha:deps/versions.env" | sed -n 's/^WEBFOX_VERSION=//p')

# firefox-webos: the self-hosted runner (private repository); firefox-webos-hosted: GitHub's runners (public, #29)
run=${FXW_BETA_RUN:-}
for wf in firefox-webos firefox-webos-hosted release; do
  [[ -n $run ]] && break
  run=$(gh run list --workflow "$wf" --commit "$sha" --json databaseId,status,conclusion \
    --jq '[.[] | select(.conclusion == "success")][0].databaseId // empty' 2>/dev/null) || run=
done
[[ -n $run ]] || { echo "no successful firefox-webos(-hosted) run for $short (still running, failed, or not built)"; exit 1; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
echo "== download: run $run, artifact webfox-ipk-$sha"
gh run download "$run" -n "webfox-ipk-$sha" -D "$tmp/dl"
ipk=$tmp/dl/${APP}_${want}_arm.ipk
[[ -f $ipk ]] || { echo "the artifact has no ${APP}_${want}_arm.ipk: $(ls "$tmp/dl")"; exit 1; }
mkdir -p "$tmp/x/data" && (cd "$tmp/x" && ar x "$ipk" && tar -xf data.tar.* -C data)
A=$tmp/x/data/usr/palm/applications/$APP

echo "== check"
fail=0
bad() { echo "FAIL: $*"; fail=1; }
[[ -f $A/appinfo.json ]] || bad "no $APP in the package (wrong app ID?)"
got=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$A/appinfo.json" 2>/dev/null)
[[ $got == "$want" ]] || bad "appinfo.json version $got, deps/versions.env at $short says $want"
about=$(sed -n 's/^about=//p' "$A/firefox/distribution/distribution.ini" 2>/dev/null)
[[ $about == *"$short)" ]] || bad "About string \"$about\" does not name $short (dirty or wrong build)"
# (not on GitHub's runners: every package built there names /home/runner, which is nobody's home)
if [[ $(id -un) != runner ]] && hits=$(grep -rlaF "/home/$(id -un)/" "$tmp/x/data"); then bad "local home directory in: $hits"; fi
# (split so the repository's own personal-data check does not match this line)
winpaths='/mnt/c/''Users/|C:\\''Users\\'
if hits=$(grep -rlaE "$winpaths" "$tmp/x/data"); then bad "Windows user path in: $hits"; fi
if [[ -n ${FXW_PRIVATE_PATTERNS:-} ]] && hits=$(grep -rlaE "$FXW_PRIVATE_PATTERNS" "$tmp/x/data"); then
  bad "FXW_PRIVATE_PATTERNS matched in: $hits"
fi
[[ $fail == 0 ]] || { echo "not copied: fix the build first"; exit 1; }
echo "   ok: $APP $got ($about)"

mkdir -p "$OUT"
name=$(basename "$ipk")
[[ -e $OUT/$name ]] && { echo "$OUT/$name exists; versions must not be reused (raise WEBFOX_VERSION)"; exit 1; }
cp "$ipk" "$OUT/$name"
(cd "$OUT" && sha256sum "$name" > "$name.sha256")
cp docs/TESTING.md "$OUT/webfox-testing-$got.md"
echo "== wrote $OUT: $name, $name.sha256, webfox-testing-$got.md"
