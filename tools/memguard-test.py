#!/usr/bin/env python3
"""Test webos/chrome/WebfoxMemoryGuard.sys.mjs (tab limiter, memory watchdog, WebGL menu item) over Marionette.

Needs Marionette with system access in the running browser (TV: MOZ_MARIONETTE=1 and MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1
in /media/developer/temp/webfox-debug.env, then `ssh -L 2828:127.0.0.1:2828 <tv>`; desktop: FXW_MARIONETTE_PORT=2828
tools/run-desktop.sh, with webos/chrome/ installed into the build's GRE dir as tools/package-webos.sh does).
No web server needed: the test pages are data: URLs.

    tools/memguard-test.py [--port N] state       loaded tabs, cap, memory level, last events
    tools/memguard-test.py [--port N] mem         MemAvailable/CMA + memory (resident - shared) of every process
    tools/memguard-test.py [--port N] cap         fills the window up to 7 tabs: 7 - cap least recently used ones are
                                                  unloaded, never the selected tab; pinned + private tabs count too
    tools/memguard-test.py [--port N] limiter     opens cap+3 tabs, checks the cap, LRU order, reload on select,
                                                  and that a page with unsaved input (beforeunload) is kept
    tools/memguard-test.py [--port N] webgl       app menu "WebGL" item: present, checked = on, switches webgl.disabled
    tools/memguard-test.py [--port N] watchdog    feeds a fake /proc/meminfo through low -> critical -> normal
    tools/memguard-test.py [--port N] minimize    one full minimizeMemoryUsage() round, memory before/after
    tools/memguard-test.py [--port N] all         cap, limiter, webgl, watchdog

The tests open their own tabs and close them again; they leave the user's tabs alone, but the cap/limiter/watchdog
tests may discard some of them (that is what they do). The webgl test restores webgl.disabled afterwards.
Exit code 1 if a check failed.
"""
import argparse
import importlib.util
import json
import os
import sys

spec = importlib.util.spec_from_file_location("fxq", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fxq.py"))
fxq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fxq)

PRELUDE = r"""
const { WebfoxMemoryGuard: G, computeLevel } = ChromeUtils.importESModule("resource://webfox/WebfoxMemoryGuard.sys.mjs");
const win = Services.wm.getMostRecentWindow("navigator:browser");
const gB = win.gBrowser;
const sleep = ms => new Promise(r => win.setTimeout(r, ms));
const P = Services.scriptSecurityManager.getSystemPrincipal();
const checks = [];
const check = (name, ok, info) => checks.push({ name, ok: !!ok, info });
const page = (name, extra = "") =>
  "data:text/html," + encodeURIComponent(`<!doctype html><title>${name}</title><h1>${name}</h1>` +
    `<script>window.ballast = new Array(300000).fill("${name}");</script>${extra}`);
const loadedCount = () => G.state().loaded.length;
const waitFor = async (cond, ms = 15000) => { const end = Date.now() + ms;
  while (Date.now() < end) { if (cond()) return true; await sleep(250); } return false; };
const openBg = async name => {
  const tab = gB.addTrustedTab(page(name), { inBackground: true, triggeringPrincipal: P });
  await waitFor(() => !tab.linkedPanel || tab.linkedBrowser.currentURI.spec.startsWith("data:"), 10000);
  await sleep(600);
  return tab;
};
const settle = () => sleep(Services.prefs.getIntPref("webfox.tabs.unloadDelayMs", 1000) + 2500);
const close = tabs => { for (const t of tabs) if (t.isConnected && !t.closing) gB.removeTab(t, { skipPermitUnload: true, animate: false }); };
"""

STATE = PRELUDE + "return G.state();"

MEM = r"""
const bytes = await IOUtils.read("/proc/meminfo", { maxBytes: 16384 });
const mi = {}; for (const l of new TextDecoder().decode(bytes).split("\n")) { const m = /^(\w+):\s+(\d+)/.exec(l); if (m) mi[m[1]] = Math.round(m[2] / 1024); }
const info = await ChromeUtils.requestProcInfo();
const procs = [{ type: "parent", pid: info.pid, MB: Math.round(info.memory / 1048576) }]
  .concat(info.children.map(c => ({ type: c.type, pid: c.pid, origin: c.origin, MB: Math.round(c.memory / 1048576) })));
return { MemTotal: mi.MemTotal, MemAvailable: mi.MemAvailable, MemFree: mi.MemFree, CmaTotal: mi.CmaTotal,
         CmaFree: mi.CmaFree, "processes (resident - shared, MB)": procs,
         totalMB: procs.reduce((n, p) => n + p.MB, 0) };
"""

LIMITER = PRELUDE + r"""
const cap = G.effectiveCap;
check("module started by webfox.cfg", G.state().started && G.state().windows > 0, G.state());
const mine = [];
// 1. open cap+3 background tabs -> at most `cap` tabs loaded, the oldest ones discarded
for (let i = 1; i <= cap + 3; i++) mine.push(await openBg("t" + i));
await settle();
check(`at most ${cap} tabs loaded after opening ${cap + 3}`, loadedCount() <= cap, G.state().loaded);
check("oldest test tabs discarded first", !mine[0].linkedPanel && !mine[1].linkedPanel && mine.at(-1).linkedPanel,
      mine.map(t => t.label + (t.linkedPanel ? ":loaded" : ":unloaded")));
// 2. select a discarded tab -> it reloads, still at most `cap`
const before = G.state().unloaded;
gB.selectedTab = mine[0];
const reloaded = await waitFor(() => mine[0].linkedPanel && mine[0].linkedBrowser.currentURI.spec.startsWith("data:")
                                     && !mine[0].hasAttribute("busy"));
await settle();
check("discarded tab reloads when selected", reloaded && mine[0].label == "t1", mine[0].label);
check(`still at most ${cap} loaded after selecting it`, loadedCount() <= cap, G.state().loaded);
check("another tab was unloaded for it", G.state().unloaded > before, G.state().events.slice(-3));
// 3. a page that objects (beforeunload with unsaved input) stays loaded; the next LRU tab goes instead
const prefUI = "dom.require_user_interaction_for_beforeunload";
const hadUI = Services.prefs.prefHasUserValue(prefUI);
Services.prefs.setBoolPref(prefUI, false);   // no real user typing in a test
try {
  const bu = gB.addTrustedTab(page("unsaved", `<textarea>draft</textarea><script>
    addEventListener("beforeunload", e => { e.preventDefault(); e.returnValue = "x"; });</script>`),
    { inBackground: true, triggeringPrincipal: P });
  mine.push(bu);
  await sleep(1500);
  const refusedBefore = G.state().refused;
  for (let i = 1; i <= cap; i++) mine.push(await openBg("u" + i));   // makes `bu` the least recently used
  await settle();
  check("tab with unsaved input kept loaded", !!bu.linkedPanel, bu.label);
  check("refusal recorded", G.state().refused > refusedBefore, G.state().events.slice(-4));
  check(`cap still respected apart from the refusing tab`, loadedCount() <= cap + 1, G.state().loaded);
} finally {
  if (hadUI) Services.prefs.setBoolPref(prefUI, false); else Services.prefs.clearUserPref(prefUI);
  close(mine);
}
return { checks, events: G.state().events.slice(-12) };
"""

CAP = PRELUDE + r"""
// Fill the window up to 7 tabs (selected tab + background tabs): exactly 7 - cap of them get unloaded, the least
// recently used ones, never the selected tab.
const TOTAL = 7;
const cap = G.effectiveCap;
const sel = gB.selectedTab;
const mine = [];
let pw = null;
try {
  while (gB.tabs.length < TOTAL) mine.push(await openBg("c" + (mine.length + 1)));
  await settle();
  const want = Math.max(0, gB.tabs.length - cap);
  const unloaded = gB.tabs.filter(t => !t.linkedPanel);
  const lru = gB.tabs.filter(t => t != sel).sort((a, b) => a.lastAccessed - b.lastAccessed).slice(0, want);
  const st = G.state();
  const n = gB.tabs.length;
  check(`${n} tabs: ${n - want} loaded (cap ${cap})`, st.loaded.length == n - want, st.loaded);
  check(`${want} tabs unloaded`, unloaded.length == want,
        gB.tabs.map(t => t.label + (t.linkedPanel ? ":loaded" : ":unloaded")));
  check("the least recently used ones", lru.every(t => !t.linkedPanel), lru.map(t => t.label));
  check("selected tab never unloaded", sel.selected && !!sel.linkedPanel, sel.label);
  // pinned and private tabs count and are unloaded like any other (webfox.tabs.unloadPinned / unloadPrivate)
  const pinned = await openBg("pinned");
  mine.push(pinned);
  gB.pinTab(pinned);
  pw = win.OpenBrowserWindow({ private: true });
  await waitFor(() => pw.gBrowserInit?.delayedStartupFinished, 15000);
  const priv = pw.gBrowser.addTrustedTab(page("private"), { inBackground: true, triggeringPrincipal: P });
  await waitFor(() => !priv.linkedPanel || priv.linkedBrowser.currentURI.spec.startsWith("data:"), 10000);
  for (let i = 1; i <= cap; i++) mine.push(await openBg("d" + i));
  await settle();
  check("pinned tab unloaded when least recently used", pinned.pinned && !pinned.linkedPanel, G.state().loaded);
  check("private tab unloaded when least recently used", !priv.linkedPanel, G.state().loaded);
  check(`still at most ${cap} loaded with two windows`, loadedCount() <= cap, G.state().loaded);
} finally {
  close(mine);
  pw?.close();
}
return { checks, events: G.state().events.slice(-8) };
"""

WEBGL = PRELUDE + r"""
// The app menu item: present, checked = WebGL on, a click flips webgl.disabled, new pages follow without a restart.
const PREF = "webgl.disabled", ID = "appMenu-webfox-webgl-button";
const hadUser = Services.prefs.prefHasUserValue(PREF), orig = Services.prefs.getBoolPref(PREF, false);
// Does a page loaded now get a WebGL context? "yes", or "no: <reason>" (headless has no GL at all, but a different
// reason than "WebGL is currently disabled.").
const probe = async name => {
  const tab = gB.addTrustedTab("data:text/html," + encodeURIComponent(`<title>${name}</title><script>
    const c = document.createElement("canvas"); let why = "";
    c.addEventListener("webglcontextcreationerror", e => { why = e.statusMessage; });
    document.title = c.getContext("webgl") ? "yes" : "no: " + why;</script>`),
    { inBackground: true, triggeringPrincipal: P });
  await waitFor(() => /^(yes|no:)/.test(tab.linkedBrowser.contentTitle), 10000);
  const r = tab.linkedBrowser.contentTitle;
  close([tab]);
  return r;
};
const panel = win.PanelUI.panel;
const openMenu = async () => { win.PanelUI.show(); await waitFor(() => panel.state == "open", 5000); await sleep(300);
                               return win.document.getElementById(ID); };
const closeMenu = async () => { win.PanelUI.hide(); await waitFor(() => panel.state == "closed", 5000); };
try {
  Services.prefs.clearUserPref(PREF);
  const before = await probe("before");
  let item = await openMenu();
  check("app menu opened", panel.state == "open", panel.state);
  check("WebGL item in the app menu", !!item, [...(win.document.querySelector("#appMenu-mainView .panel-subview-body")
    ?.children || [])].map(e => e.id || e.localName));
  if (item) {
    const label = item.getAttribute("label"), checked = item.hasAttribute("checked");
    check("checkbox item, label WebGL, checked (default: on)",
          item.getAttribute("type") == "checkbox" && label == "WebGL" && checked,
          { label, checked, after: item.previousElementSibling?.id });
    item.click();
    await sleep(300);
    check("click: webgl.disabled = true (user pref)",
          Services.prefs.getBoolPref(PREF, false) && Services.prefs.prefHasUserValue(PREF),
          Services.prefs.getBoolPref(PREF, false));
    check("click: unchecked, menu stays open", !item.hasAttribute("checked") && panel.state == "open", panel.state);
    const off = await probe("off");
    check("page loaded after switching off: WebGL disabled", off.startsWith("no:") && off.includes("disabled"),
          { before, off });
    await closeMenu();
    item = await openMenu();
    check("reopened menu still unchecked", item && !item.hasAttribute("checked"));
    item?.click();
    await sleep(300);
    check("click again: WebGL on, checked", !Services.prefs.getBoolPref(PREF, false) && item?.hasAttribute("checked"),
          Services.prefs.getBoolPref(PREF, false));
    const on = await probe("on");
    check("page loaded after switching on: same WebGL result as before", on == before && !before.includes("disabled"),
          { before, on });
    await closeMenu();
    Services.prefs.setBoolPref(PREF, true);   // changed elsewhere (about:config): the menu follows when it opens
    item = await openMenu();
    check("check mark follows the pref when the menu opens", item && !item.hasAttribute("checked"));
    await closeMenu();
    // every browser window gets the item
    const w2 = win.OpenBrowserWindow();
    try {
      await waitFor(() => w2.gBrowserInit?.delayedStartupFinished, 15000);
      w2.PanelUI.show();
      await waitFor(() => w2.PanelUI.panel.state == "open", 5000);
      const item2 = w2.document.getElementById(ID);
      check("second window: item in its app menu, unchecked like the pref", item2 && !item2.hasAttribute("checked"),
            w2.PanelUI.panel.state);
    } finally {
      w2.close();
    }
  }
} finally {
  await closeMenu();
  if (hadUser) Services.prefs.setBoolPref(PREF, orig); else Services.prefs.clearUserPref(PREF);
}
return { checks, events: G.state().events.filter(e => e.includes("WebGL")).slice(-6) };
"""

WATCHDOG = PRELUDE + r"""
const fake = PathUtils.join(PathUtils.tempDir, "webfox-fake-meminfo");
const low = Services.prefs.getIntPref("webfox.memory.lowMB", 400);
const crit = Services.prefs.getIntPref("webfox.memory.criticalMB", 300);
const critRec = Services.prefs.getIntPref("webfox.memory.criticalRecoverMB", 350);
const rec = Services.prefs.getIntPref("webfox.memory.recoverMB", 500);
const writeAvail = mb => IOUtils.writeUTF8(fake,
  `MemTotal:  1900000 kB\nMemFree:  ${mb * 1024} kB\nMemAvailable:  ${mb * 1024} kB\nCmaTotal:  400000 kB\nCmaFree:  20000 kB\n`);
const level = () => G.state().level;
const mine = [];
const saved = ["memory.meminfoPath", "memory.lowStepMs", "memory.minimizeCooldownMs"];
// Levels for a series of MemAvailable values, repeated levels left out.
const levels = (prev, values, t) => values.map(v => (prev = computeLevel(prev, v, t))).filter((l, i, a) => l != a[i - 1]);
const T = { lowMB: 400, criticalMB: 300, criticalRecoverMB: 350, recoverMB: 500 };
const seen = [365, 288, 303, 293, 301, 296, 305];   // LG C9, 0.3.0: flipped low/critical three times
check("values from the TV: critical once, no flipping", levels("normal", seen, T).join() == "low,critical", levels("normal", seen, T));
check("recovery goes critical -> low -> normal at 350 and 500 MB",
      levels("critical", [349, 350, 499, 500], T).join() == "critical,low,normal", levels("critical", [349, 350, 499, 500], T));
check("lowMB set below criticalRecoverMB: critical ends at lowMB",
      levels("critical", [310, 320], { ...T, lowMB: 320 }).join() == "critical,low", levels("critical", [310, 320], { ...T, lowMB: 320 }));
try {
  await writeAvail(rec + 300);
  Services.prefs.setIntPref("webfox.memory.lowStepMs", 1500);
  Services.prefs.setIntPref("webfox.memory.minimizeCooldownMs", 0);
  Services.prefs.setStringPref("webfox.memory.meminfoPath", fake);
  for (let i = 1; i <= G.effectiveCap; i++) mine.push(await openBg("w" + i));
  await settle();
  check("normal level with plenty of memory", await waitFor(() => level() == "normal", 6000), G.state().availableMB);
  const n0 = loadedCount();
  await writeAvail(low - 20);
  check("low level below lowMB", await waitFor(() => level() == "low", 6000), G.state().availableMB);
  await waitFor(() => loadedCount() < n0, 6000);
  const n1 = loadedCount();
  check("low: a background tab unloaded", n1 < n0, [n0, n1]);
  await waitFor(() => loadedCount() < n1, 8000);
  check("low: cap keeps going down step by step", loadedCount() < n1 || n1 <= 1, [n1, loadedCount(), G.effectiveCap]);
  const min0 = G.state().minimized;
  await writeAvail(crit - 20);
  check("critical level below criticalMB", await waitFor(() => level() == "critical", 6000), G.state().availableMB);
  await sleep(2500);
  const st = G.state();
  check("critical: only protected tabs stay loaded", st.loaded.every(t => t.protectedBy), st.loaded);
  check("critical: memory minimized", st.minimized > min0, st.events.slice(-4));
  await writeAvail(crit + 5);
  await sleep(3000);
  check("just above criticalMB: stays critical (hysteresis)", level() == "critical", level());
  await writeAvail(critRec + 5);
  check("low again above criticalRecoverMB", await waitFor(() => level() == "low", 6000), G.state().availableMB);
  await writeAvail((low + rec) >> 1);
  await sleep(3000);
  check("between low and recover: stays low (hysteresis)", level() == "low", level());
  await writeAvail(rec + 50);
  check("normal again above recoverMB", await waitFor(() => level() == "normal", 6000), G.state().availableMB);
  check("cap back to webfox.tabs.maxLoaded", G.effectiveCap == Services.prefs.getIntPref("webfox.tabs.maxLoaded", 5),
        G.effectiveCap);
} finally {
  for (const p of saved) Services.prefs.clearUserPref("webfox." + p);
  close(mine);
  await IOUtils.remove(fake, { ignoreAbsent: true });
}
return { checks, events: G.state().events.slice(-15) };
"""

MINIMIZE = r"""
const mem = async () => { const i = await ChromeUtils.requestProcInfo();
  return Math.round((i.memory + i.children.reduce((n, c) => n + c.memory, 0)) / 1048576); };
const before = await mem();
await new Promise(r => Cc["@mozilla.org/memory-reporter-manager;1"].getService(Ci.nsIMemoryReporterManager)
  .minimizeMemoryUsage(r));
await new Promise(r => Services.wm.getMostRecentWindow("navigator:browser").setTimeout(r, 3000));
return { "all processes, resident - shared (MB)": { before, after: await mem() } };
"""


def run(m, what):
    script = {"state": STATE, "mem": MEM, "cap": CAP, "limiter": LIMITER, "webgl": WEBGL, "watchdog": WATCHDOG,
              "minimize": MINIMIZE}[what]
    wrapped = ("const done = arguments[arguments.length - 1];"
               "(async () => {" + script + "})().then(done, e => done({ error: String(e), stack: e.stack }));")
    return m.js(wrapped, asynchronous=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=fxq.PORT)
    ap.add_argument("what", choices=["state", "mem", "cap", "limiter", "webgl", "watchdog", "minimize", "all"])
    a = ap.parse_args()
    m = fxq.Marionette(port=a.port)
    m.cmd("WebDriver:SetTimeouts", {"script": 110000})
    failed = 0
    for what in ["cap", "limiter", "webgl", "watchdog"] if a.what == "all" else [a.what]:
        out = run(m, what)
        print(json.dumps(out if a.what != "all" else {what: out}, indent=2, ensure_ascii=False))
        if isinstance(out, dict) and "error" in out:
            failed += 1
        elif isinstance(out, dict) and "checks" in out:
            bad = [c for c in out["checks"] if not c["ok"]]
            failed += len(bad)
            print(f"{what}: {len(out['checks']) - len(bad)}/{len(out['checks'])} checks passed", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
