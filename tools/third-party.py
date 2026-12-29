#!/usr/bin/env python3
"""Third-party notices for the webfox package, from licenses/components.tsv.

  tools/third-party.py check                      the table and the license texts belong together (CI, no build needed)
  tools/third-party.py write <app dir> <commit>   writes <app dir>/licenses/ (tools/package-webos.sh). Fails if a library
                                                  in <app dir>/lib has no entry, or the toolchain has another version.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "https://github.com/JgdKdoFhr/webfox"
FIELDS = "name version license check files texts source".split()


def versions():
    with open(f"{ROOT}/deps/versions.env") as f:
        return dict(line.strip().split("=", 1) for line in f if "=" in line and not line.startswith("#"))


def components():
    out = subprocess.run(["bash", "-euc", '. "$1"; printf "%s\\n" "${COMPONENTS[@]}"', "_", f"{ROOT}/deps/sources.sh"],
                         capture_output=True, text=True, check=True).stdout
    built = {n: (v, u) for n, v, u in (line.split("|") for line in out.split())}
    rows, errors = [], []
    with open(f"{ROOT}/licenses/components.tsv") as f:
        for no, line in enumerate(f, 1):
            if line.startswith("#") or not line.strip():
                continue
            cells = line.rstrip("\n").split("\t")
            if len(cells) != len(FIELDS):
                errors.append(f"components.tsv:{no}: {len(cells)} columns, expected {len(FIELDS)}")
                continue
            c = dict(zip(FIELDS, cells))
            c["files"] = [] if c["files"] == "-" else c["files"].split(",")
            c["texts"] = c["texts"].split(",")
            c["patched"] = os.path.isdir(f"{ROOT}/patches/{c['name']}")
            c["built"] = c["version"] == "="
            if c["built"]:
                if c["name"] not in built:
                    errors.append(f"{c['name']}: not in deps/sources.sh")
                    continue
                c["version"], c["source"] = built.pop(c["name"])
            rows.append(c)
    errors += [f"{n}: in deps/sources.sh, but not in components.tsv" for n in built]
    used = {t for c in rows for t in c["texts"]}
    have = set(os.listdir(f"{ROOT}/licenses/texts"))
    errors += [f"licenses/texts/{t} is missing" for t in sorted(used - have)]
    errors += [f"licenses/texts/{t} is not used" for t in sorted(have - used)]
    return rows, errors


def check_sysroot(rows, sysroot):
    errors = []
    for c in rows:
        kind, _, want = c["check"].partition(":" if c["check"].startswith("file:") else "=")
        if c["check"] == "-":
            continue
        if kind == "file":
            if not os.path.exists(f"{sysroot}/usr/lib/{want}"):
                errors.append(f"{c['name']}: no {want} in the toolchain (new version?)")
            continue
        got = None
        for d in ("lib", "share"):
            pc = f"{sysroot}/usr/{d}/pkgconfig/{kind}.pc"
            if os.path.exists(pc):
                with open(pc) as f:
                    got = next((x.split(":", 1)[1].strip() for x in f if x.startswith("Version:")), None)
                break
        if got != want:
            errors.append(f"{c['name']}: the toolchain has {kind} {got}, components.tsv says {want}")
    return errors


def notice(rows, commit):
    v = versions()
    esr = v["FIREFOX_ESR_VERSION"]
    commit = commit.removesuffix("-dirty")
    tree = f"{REPO}/tree/{commit}"
    out = [f"webfox {v['WEBFOX_VERSION']} ({commit}): licenses and source code", "",
           "webfox is free software under the Mozilla Public License 2.0 (MPL-2.0.txt).",
           f"  Source: {tree}", "",
           f"It contains Mozilla's Firefox ESR {esr} (folder firefox/), modified, under the MPL-2.0. The licenses of Firefox",
           "and of the software inside it are on the page about:license in webfox.",
           f"  Source:  https://archive.mozilla.org/pub/firefox/releases/{esr}esr/source/firefox-{esr}esr.source.tar.xz",
           f"  Changes: {tree}/patches/firefox", "",
           "webfox is not made or endorsed by Mozilla.", "",
           "It also contains the software below, as separate libraries in the folder lib/ unless noted. You may replace",
           "these libraries with your own versions; the scripts that build them and the package are in webfox's source",
           "(tools/build-webos-deps.sh, tools/package-webos.sh). \"Toolchain\" libraries come from the webOS toolchain",
           f"https://github.com/openlgtv/buildroot-nc4/tree/{v['WEBOS_SDK_TAG']}, whose folder package/ has the build",
           "recipes and changes for them.", "",
           f"If a source link does not work, please open an issue: {REPO}/issues", ""]
    for c in rows:
        src = c["source"]
        if src.startswith("repo:"):
            src = f"{tree}/{src[5:]}"
        out += [f"{c['name']} {c['version']}",
                f"  License: {c['license']} ({', '.join(c['texts'])})",
                f"  Files:   {', '.join(c['files']) or 'compiled into other files'}",
                f"  Source:  {src}{'' if c['built'] or c['source'].startswith('repo:') else ' (toolchain)'}"]
        if c["patched"]:
            out.append(f"  Changes: {tree}/patches/{c['name']}")
        out.append("")
    return "\n".join(out)


def main():
    mode = sys.argv[1:2]
    if mode not in (["check"], ["write"]) or (mode == ["write"] and len(sys.argv) != 4):
        sys.exit(__doc__)
    rows, errors = components()
    if mode == ["write"]:
        app, commit = sys.argv[2:]
        known = {f for c in rows for f in c["files"]}
        libs = {f for f in os.listdir(f"{app}/lib") if ".so" in f}
        errors += [f"lib/{f}: no entry in licenses/components.tsv" for f in sorted(libs - known)]
        errors += [f"{f}: in licenses/components.tsv, but not in the package" for f in sorted(known - libs)]
        errors += check_sysroot(rows, f"{ROOT}/build/webos-sysroot")
    if errors:
        sys.exit("\n".join(f"::error::{e}" for e in errors))
    if mode == ["write"]:
        dest = f"{app}/licenses"
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(f"{ROOT}/licenses/texts", dest)
        shutil.copy(f"{ROOT}/LICENSE", f"{dest}/MPL-2.0.txt")
        with open(f"{dest}/README.txt", "w", encoding="utf-8") as f:
            f.write(notice(rows, commit))
        print(f"notices for {len(rows)} components")
    else:
        print(f"licenses/: {len(rows)} components, {len({t for c in rows for t in c['texts']})} texts")


main()
