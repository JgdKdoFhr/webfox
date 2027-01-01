#!/usr/bin/env python3
"""firefox-webos automated tests (desktop build, headless, fresh profile).

    tests/run.py                 run all tests
    tests/run.py -k video        run tests whose name contains "video"
    tests/run.py --window        show the browser window instead of headless
    tests/run.py --memory-budget 390   fail the memory test if it stays above N MB (--plain-budget: without extensions)

The browser runs with the prefs of the webfox package (tools/package-webos.sh). The memory budgets are about 10 % above
what this 64-bit desktop build needed on 2027-01-01 (230-279 MB, with two extensions 345-360 MB). They catch webfox
growing; they do not say whether it fits into a TV's memory, which only a measurement on the TV can.

Writes build/test-out/results.json. Network tests need internet (addons.mozilla.org, MDN sample video).
Needs the direnv environment (direnv exec . tests/run.py).
"""
import argparse
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = os.environ.get("FXW_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from fxq import Marionette  # noqa: E402

UBLOCK = "https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi"
BADGER = "https://addons.mozilla.org/firefox/downloads/latest/privacy-badger17/latest.xpi"
VIDEO = "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"
TRACKER = "https://www.googletagmanager.com/gtm.js?id=GTM-TEST"

TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


def content(m, script, asynchronous=False):
    return m.js(script, context="content", asynchronous=asynchronous)


def navigate(m, url):
    m.cmd("Marionette:SetContext", {"value": "content"})
    m.cmd("WebDriver:Navigate", {"url": url})


# ---------------------------------------------------------------- tests
@test
def page_load(m, opts):
    navigate(m, "https://example.org/")
    title = content(m, "return document.title")
    assert "Example Domain" in title, f"title was {title!r}"
    proto = content(m, "return location.protocol")
    assert proto == "https:", proto
    return {"title": title}


@test
def render(m, opts):
    navigate(m, "https://example.org/")
    m.cmd("Marionette:SetContext", {"value": "content"})
    png = base64.b64decode(m.cmd("WebDriver:TakeScreenshot", {"full": False, "hash": False})["value"])
    out = os.path.join(ROOT, "build", "test-out", "render.png")
    with open(out, "wb") as f:
        f.write(png)
    assert len(png) > 10_000, f"screenshot too small ({len(png)} bytes)"
    return {"bytes": len(png), "file": out}


@test
def codecs(m, opts):
    r = content(m, """
      const t = {"h264": 'video/mp4; codecs="avc1.42E01E"', "aac": 'audio/mp4; codecs="mp4a.40.2"',
                 "vp9": 'video/webm; codecs="vp9"', "av1": 'video/mp4; codecs="av01.0.05M.08"',
                 "opus": 'audio/webm; codecs="opus"'};
      const r = {}; for (const [k, v] of Object.entries(t)) r[k] = MediaSource.isTypeSupported(v); return r;""")
    missing = [k for k, v in r.items() if not v]
    assert not missing, f"unsupported: {missing}"
    return r


@test
def video(m, opts):
    m.js("Services.prefs.setIntPref('media.autoplay.default', 0); return 1;")
    navigate(m, f"data:text/html,<video id=v src='{VIDEO}'></video>")
    r = content(m, """const done = arguments[arguments.length-1]; const v = document.getElementById('v'); v.volume = 0;
      v.onerror = () => done({error: v.error && (v.error.code + ' ' + v.error.message)});
      v.play().then(() => setTimeout(() => { const q = v.getVideoPlaybackQuality();
        done({playing: !v.paused, t: +v.currentTime.toFixed(2), size: v.videoWidth + 'x' + v.videoHeight,
              decoded: q.totalVideoFrames, dropped: q.droppedVideoFrames}); }, 4000))
       .catch(e => done({error: String(e)}));""", asynchronous=True)
    assert "error" not in r, r
    assert r["decoded"] > 30 and r["t"] > 2, r
    assert r["dropped"] <= r["decoded"] * 0.1, f"too many dropped frames: {r}"
    return r


@test
def support_page(m, opts):
    """about:support waits for every part of Firefox it asks; one that never starts leaves the page empty"""
    navigate(m, "about:support")
    for _ in range(50):
        r = m.js("""const d = gBrowser.selectedBrowser.contentDocument || {};
          const text = id => d.getElementById?.(id)?.textContent.trim() || "";
          return { version: text("version-box"), sandbox: d.querySelectorAll?.("#sandbox-tbody tr").length || 0 };""")
        if r["version"] and r["sandbox"]:
            return r
        time.sleep(0.2)
    raise AssertionError(f"stays empty: {r}")


@test
def audio(m, opts):
    r = m.js("""const done = arguments[arguments.length-1];
      const { Troubleshoot } = ChromeUtils.importESModule("resource://gre/modules/Troubleshoot.sys.mjs");
      Troubleshoot.snapshot().then(s => { const md = s.media || {};
        done({backend: md.currentAudioBackend, channels: md.currentMaxAudioChannels}); });""", asynchronous=True)
    assert r["backend"] and "error" not in r["backend"], r
    return r


def install(m, url):
    return m.js("""(async () => {
      const [url, done] = [%s, arguments[arguments.length - 1]];
      const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
      const i = await AddonManager.getInstallForURL(url, { telemetryInfo: { source: "tests" } });
      i.addListener({ onDownloadFailed: x => done({ error: "download " + x.error }),
                      onInstallFailed: x => done({ error: "install " + x.error }),
                      onInstallEnded: (x, a) => done({ id: a.id, name: a.name, version: a.version,
                                                        active: a.isActive, signed: a.signedState }) });
      i.install().catch(e => done({ error: String(e) }));
    })()""" % json.dumps(url), asynchronous=True)


def settled_memory(m, budget, seconds=60):
    """Cleans up and measures until the memory is within the budget, for `seconds` at most: a new extension first compiles its
    filter lists, and freed memory goes back to the system with a delay. What stays above the budget is really in use."""
    start, seen = time.time(), []
    while True:
        m.js("""const done = arguments[arguments.length-1];
          Cc["@mozilla.org/memory-reporter-manager;1"].getService(Ci.nsIMemoryReporterManager).minimizeMemoryUsage(() => done(true));""",
             asynchronous=True)
        time.sleep(3)
        r = m.js("""const done = arguments[arguments.length-1];
          ChromeUtils.requestProcInfo().then(p => { const all = [p, ...p.children];
            done({ processes: all.length, MB: Math.round(all.reduce((s, x) => s + x.memory, 0) / 1048576),
                   byType: all.map(x => x.type + ":" + Math.round(x.memory / 1048576)) }); });""", asynchronous=True)
        seen.append(r["MB"])
        if r["MB"] <= budget or time.time() - start > seconds:
            break
    r.update(budgetMB=budget, seenMB=seen)
    assert r["MB"] <= budget, f"stays at {min(seen)} MB or more > budget {budget} MB ({r})"
    return r


@test
def memory_plain(m, opts):
    # before the extensions: what webfox needs alone
    return settled_memory(m, opts.plain_budget)


@test
def extension_install(m, opts):
    out = {}
    for url in (UBLOCK, BADGER):
        r = install(m, url)
        assert "error" not in r, r
        assert r["signed"] >= 2, f"not signed: {r}"       # AddonManager.SIGNEDSTATE_SIGNED
        out[r["name"]] = r["version"]
    time.sleep(3)                                          # let background pages start
    return out


@test
def ublock_blocks(m, opts):
    # needs extension_install first (uBlock Origin active); a blocked request fails with a network error
    navigate(m, "https://example.org/")
    time.sleep(2)
    r = content(m, """const done = arguments[arguments.length-1];
      fetch(%s, { mode: "no-cors", cache: "no-store" }).then(() => done("loaded")).catch(e => done("blocked: " + e.name));"""
                % json.dumps(TRACKER), asynchronous=True)
    assert r.startswith("blocked"), f"tracker request was not blocked ({r})"
    return {"tracker": TRACKER, "result": r}


@test
def skipped_collections(m, opts):
    """Remote Settings leaves out the collections named in the pref (#56). No network: the server's answers are made up."""
    r = m.js("""
      const done = arguments[arguments.length - 1];
      (async () => {
        const { Utils } = ChromeUtils.importESModule("resource://services-settings/Utils.sys.mjs");
        const { RemoteSettings } = ChromeUtils.importESModule("resource://services-settings/remote-settings.sys.mjs");
        const { RemoteSettingsClient } = ChromeUtils.importESModule("resource://services-settings/RemoteSettingsClient.sys.mjs");
        const PREF = "services.settings.skipped_collections", names = ["ai-window-prompts", "password-rules"], proto = RemoteSettingsClient.prototype;
        const was = { skip: Object.getOwnPropertyDescriptor(Utils, "shouldSkipRemoteActivity"), latest: Utils.fetchLatestChanges,
                      bundle: Utils.fetchChangesetsBundle, sync: proto.maybeSync, valid: proto.validateCollectionSignature };
        let synced = [];
        try {
          Object.defineProperty(Utils, "shouldSkipRemoteActivity", { configurable: true, get: () => false });
          Utils.fetchLatestChanges = async () => ({ serverTimeMillis: Date.now(), timestamp: '"1"', ageSeconds: 0,
            changes: names.map(collection => ({ bucket: "main", collection, last_modified: 1 })) });
          Utils.fetchChangesetsBundle = async () => ["webfox-test-a", "webfox-test-b"].map(id => ({ metadata: { bucket: "main", id }, timestamp: 1, changes: [] }));
          proto.maybeSync = async function () { synced.push(this.collectionName); };
          proto.validateCollectionSignature = async () => {};
          Services.prefs.setStringPref(PREF, "ai-window-prompts, webfox-test-a");
          await RemoteSettings.pollChanges();
          RemoteSettings._ongoingExtractBundlePromise = null; // the real one may have been loaded at startup
          const skipped = synced, bundle = await RemoteSettings.pullStartupBundle();
          synced = [];
          Services.prefs.setStringPref(PREF, "");
          await RemoteSettings.pollChanges();
          return { skipped, bundle, all: synced };
        } finally {
          Services.prefs.clearUserPref(PREF);
          Object.defineProperty(Utils, "shouldSkipRemoteActivity", was.skip);
          Utils.fetchLatestChanges = was.latest; Utils.fetchChangesetsBundle = was.bundle;
          proto.maybeSync = was.sync; proto.validateCollectionSignature = was.valid;
        }
      })().then(done, e => done({ error: String(e) }));
    """, asynchronous=True)
    assert r == {"skipped": ["password-rules"], "bundle": ["main/webfox-test-b"], "all": ["ai-window-prompts", "password-rules"]}, r
    return r


@test
def memory(m, opts):
    # with uBlock Origin and Privacy Badger, if extension_install ran
    return settled_memory(m, opts.memory_budget)


# ---------------------------------------------------------------- runner
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def webfox_prefs():
    """the package's default prefs as user prefs"""
    with open(os.path.join(ROOT, "tools", "package-webos.sh")) as f:
        block = f.read().split("<<'PREFS'\n", 1)[1].split("\nPREFS\n", 1)[0]
    prefs = re.findall(r'^(?:sticky_)?pref\((".*)$', block, re.M)
    assert len(prefs) > 50, "prefs not found in tools/package-webos.sh"
    # this one is about the TV's FFmpeg; the desktop's decodes H.264
    return "".join(f"user_pref({p}\n" for p in prefs if not p.startswith('"media.ffmpeg.system-video.enabled"'))


def start_browser(window):
    port = free_port()
    profile = tempfile.mkdtemp(prefix="fxw-test-", dir=os.path.join(ROOT, "build"))
    with open(os.path.join(profile, "prefs.js"), "w") as f:   # run-desktop.sh writes user.js
        f.write(webfox_prefs())
    env = dict(os.environ, FXW_PROFILE=profile, FXW_MARIONETTE_PORT=str(port))
    args = [os.path.join(ROOT, "tools", "run-desktop.sh")] + ([] if window else ["--headless"]) + ["about:blank"]
    log = open(os.path.join(ROOT, "build", "test-out", "browser.log"), "w")
    proc = subprocess.Popen(args, env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            return proc, profile, Marionette(port=port)
        except OSError:
            if proc.poll() is not None:
                raise RuntimeError("browser exited during startup, see build/test-out/browser.log")
            time.sleep(0.5)
    raise RuntimeError("Marionette did not come up within 60 s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", default="", help="only tests whose name contains this")
    ap.add_argument("--window", action="store_true")
    ap.add_argument("--memory-budget", type=int, default=390)
    ap.add_argument("--plain-budget", type=int, default=300, help="the same without extensions")
    opts = ap.parse_args()
    os.makedirs(os.path.join(ROOT, "build", "test-out"), exist_ok=True)

    selected = [t for t in TESTS if opts.k in t.__name__]
    proc, profile, m = start_browser(opts.window)
    m.cmd("WebDriver:SetTimeouts", {"script": 90000, "pageLoad": 60000})
    results, failed = [], 0
    try:
        for t in selected:
            t0 = time.time()
            try:
                detail = t(m, opts)
                status = "pass"
            except AssertionError as e:
                detail, status = str(e), "FAIL"
            except Exception as e:  # noqa: BLE001
                detail, status = f"{type(e).__name__}: {e}", "ERROR"
                traceback.print_exc(file=sys.stderr)
            dt = time.time() - t0
            failed += status != "pass"
            results.append({"test": t.__name__, "status": status, "seconds": round(dt, 1), "detail": detail})
            print(f"{status:5} {t.__name__:18} {dt:5.1f}s  {json.dumps(detail, ensure_ascii=False)[:150]}")
    finally:
        try:
            m.cmd("Marionette:Quit", {"flags": ["eForceQuit"]})
        except Exception:  # noqa: BLE001
            proc.terminate()
        proc.wait(timeout=30)
        shutil.rmtree(profile, ignore_errors=True)

    with open(os.path.join(ROOT, "build", "test-out", "results.json"), "w") as f:
        json.dump({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "results": results}, f, indent=2, ensure_ascii=False)
    print(f"\n{len(selected) - failed}/{len(selected)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
