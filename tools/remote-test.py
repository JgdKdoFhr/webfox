#!/usr/bin/env python3
"""Test webos/chrome/WebfoxRemote.sys.mjs (the remote's Back key, #48 #54) over Marionette.

Presses Back as a trusted "BrowserBack" keydown/keyup (nsITextInputProcessor, the key Firefox gets from the webOS GDK
patch) in each situation and checks what it did. The GDK side (Back claimed from LG's system UI, keycode 420 ->
XF86Back) only exists on the TV: there, also press Back on the remote.

Needs Marionette with system access (see tools/memguard-test.py), and webos/chrome/ installed into the build's GRE
dir as tools/package-webos.sh does. No web server needed: the test pages are data: URLs.

    tools/remote-test.py [--port N] state   last action, open popups per window
    tools/remote-test.py [--port N] back    every step below; opens and closes its own tabs and windows
    tools/remote-test.py [--port N] arrows  the arrow keys on a test page (WebfoxSpatialNavChild.sys.mjs), in the
                                            first tab of a freshly started browser (Marionette's content context)
    tools/remote-test.py [--port N] toolbar the arrow keys between the page, the toolbar and the tabs, also in the
                                            first tab; opens and closes 3 more tabs

Steps: app menu (subview back, close), context menu (submenu, menu), window-modal and tab-modal prompts, a settings
page dialog, the find bar, the address bar (results, typed text), fullscreen, history back (the page must not see the
key), a tab opened from another tab, the exit hint (quit is stubbed), About, Library and Page Info windows.
Exit code 1 if a check failed. Run it on a freshly started browser: on the desktop (headless Weston) the app menu can
get stuck in "showing" after many tab and window changes, also in tools/memguard-test.py all.
"""
import argparse
import importlib.util
import json
import os
import sys
import time
import urllib.parse

spec = importlib.util.spec_from_file_location("fxq", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fxq.py"))
fxq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fxq)

PRELUDE = r"""
const { WebfoxRemote: R } = ChromeUtils.importESModule("resource://webfox/WebfoxRemote.sys.mjs");
const win = Services.wm.getMostRecentWindow("navigator:browser");
const gB = win.gBrowser, doc = win.document;
// not win.setTimeout: a window-modal dialog suspends the window's timers
const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const P = Services.scriptSecurityManager.getSystemPrincipal();
const checks = [];
const check = (name, ok, info) => checks.push({ name, ok: !!ok, info });
const waitFor = async (cond, ms = 8000) => { const end = Date.now() + ms;
  while (Date.now() < end) { try { if (await cond()) return true; } catch (e) {} await sleep(100); } return false; };
const page = (name, extra = "") => "data:text/html," + encodeURIComponent(
  `<!doctype html><title>${name}</title><h1>${name}</h1>${extra}`);
// Back as Firefox gets it from GDK: a trusted BrowserBack keydown + keyup in the given window
const press = async (w = win) => {
  R._exitUntil = R._exitUntil > Date.now() ? R._exitUntil : 0;
  R.lastAction = null;
  const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
  if (!tip.beginInputTransactionForTests(w)) throw new Error("no input transaction");
  const ev = new w.KeyboardEvent("", { key: "BrowserBack" });
  tip.keydown(ev);
  tip.keyup(ev);
  await sleep(300);
  return R.lastAction;
};
const shown = popup => Promise.race([new Promise(r => popup.addEventListener("popupshown", r, { once: true })), sleep(5000)]);
const newTab = async (url, opts = {}) => {
  const tab = gB.addTrustedTab(url, { triggeringPrincipal: P, ...opts });
  if (!opts.inBackground) gB.selectedTab = tab;
  await waitFor(() => tab.linkedBrowser.currentURI.spec == url);
  await sleep(300);
  return tab;
};
const close = tabs => { for (const t of tabs) if (t?.isConnected && !t.closing) gB.removeTab(t, { skipPermitUnload: true, animate: false }); };
const waitWindow = async type => { let w = null;
  await waitFor(() => (w = Services.wm.getMostRecentWindow(type)) && w.document.readyState == "complete");
  await sleep(500); return w; };
"""

STATE_BODY = r"""
const wins = [];
for (const w of Services.wm.getEnumerator(null)) {
  wins.push({ type: w.document.documentElement.getAttribute("windowtype"), popups: (R._popups.get(w) || []).map(p => p.id || p.localName) });
}
return { lastAction: R.lastAction, windows: wins };
"""

# One script call per step, state shared in win.__webfoxRemoteTest. While a prompt is open, Marionette returns null
# from a running script and refuses new commands (WebDriver user prompts), so the prompt steps (third field True) run
# in the background and leave their checks in T.later; COLLECT picks them up once the prompt is gone.
STEPS = [
    ("setup", r"""
const T = win.__webfoxRemoteTest = { tabs: [], quits: 0, realQuit: R.quit, later: [] };
R.quit = () => { T.quits++; };
R._exitUntil = 0;
T.base = await newTab(page("webfox-remote-base"));
T.tabs.push(T.base);
"""),
    ("app menu: subview -> main view -> closed", r"""
const appMenu = doc.getElementById("appMenu-popup");
const p = shown(appMenu); win.PanelUI.show(); await p; await sleep(300);
doc.getElementById("appMenu-history-button").click();
await waitFor(() => doc.getElementById("PanelUI-history")?.hasAttribute("visible"));
await sleep(500);
let a = await press();
await sleep(500);
check("app menu subview: back to main view", a == "panel back" && appMenu.state == "open", a);
a = await press();
await waitFor(() => appMenu.state == "closed");
check("app menu: closed", a == "close panel" && appMenu.state == "closed", a);
"""),
    ("tab context menu: submenu -> menu -> closed", r"""
const ctx = doc.getElementById("tabContextMenu");
let p = shown(ctx); ctx.openPopupAtScreen(200, 200, true); await p;
const moveMenu = doc.getElementById("context_moveTabOptions");
const sub = moveMenu?.menupopup;
let a;
if (sub && !moveMenu.disabled) {
  p = shown(sub); moveMenu.openMenu(true); await p;
  a = await press();
  await waitFor(() => sub.state == "closed");
  check("context submenu closed, menu stays", a == "close menupopup" && sub.state == "closed" && ctx.state == "open", a);
}
a = await press();
await waitFor(() => ctx.state == "closed");
check("context menu: closed", a == "close menupopup" && ctx.state == "closed", a);
"""),
    ("window dialog (Clear recent history)", r"""
const { Sanitizer } = ChromeUtils.importESModule("resource:///modules/Sanitizer.sys.mjs");
const result = Sanitizer.showUI(win);
await waitFor(() => win.gDialogBox.isOpen && win.gDialogBox.dialog?._frame?.contentDocument?.readyState == "complete");
await sleep(800);
const a = await press();
const r = await Promise.race([result, sleep(3000).then(() => "timeout")]);
check("window dialog (Clear recent history): cancelled", a == "close window dialog" && r == "cancel", { a, r });
"""),
    # a window prompt for a page opens a separate modal window (spins a nested event loop until it closes): opened
    # from its own runnable, so this task keeps running inside that loop
    ("window prompt (separate window)", r"""
const T = win.__webfoxRemoteTest;
T.pending = (async () => {
  let done = false, w = null;
  Services.tm.dispatchToMainThread(() => {
    Services.prompt.asyncAlert(gB.selectedBrowser.browsingContext, Services.prompt.MODAL_TYPE_WINDOW, "webfox", "window prompt")
      .then(() => { done = true; });
  });
  await waitFor(() => {
    for (const x of Services.wm.getEnumerator(null)) if (x.location.href.includes("commonDialog")) w = x;
    return w && w.document.readyState == "complete";
  });
  await sleep(500);
  const a = w ? await press(w) : "no prompt window";
  await waitFor(() => done && w.closed, 3000);
  T.later.push({ name: "window prompt (separate window): closed by Back", ok: a == "cancel dialog window" && w.closed, info: a });
  if (w && !w.closed) w.close(); // or Marionette stays blocked
})().catch(e => T.later.push({ name: "window prompt: error", ok: false, info: String(e) }));
""", True),
] + [(f"{name}", rf"""
const T = win.__webfoxRemoteTest;
// runs on after this script call returns: while a prompt is open, Marionette refuses commands
T.pending = (async () => {{
  let done = false;
  Services.prompt.asyncAlert(gB.selectedBrowser.browsingContext, Services.prompt.MODAL_TYPE_{kind}, "webfox", "{name}")
    .then(() => {{ done = true; }});
  await waitFor(() => {ready}); await sleep(500);
  const a = await press();
  await waitFor(() => done, 3000);
  T.later.push({{ name: "{name}: closed", ok: a == "close tab dialog" && done, info: a }});
  if (!done) {{ // Back failed: close it anyway, or Marionette stays blocked
    const box = gB.selectedBrowser.tabDialogBox;
    box?._tabDialogManager?.abortDialogs();
    box?._contentDialogManager?.abortDialogs();
  }}
}})().catch(e => T.later.push({{ name: "{name}: error", ok: false, info: String(e) }}));
""", True) for kind, name, ready in [
    ("TAB", "tab prompt", "gB.selectedBrowser.tabDialogBox?._tabDialogManager?.hasDialogs"),
    ("CONTENT", "page prompt", "gB.selectedBrowser.tabDialogBox?._contentDialogManager?.hasDialogs"),
]] + [
    ("settings page dialog", r"""
const T = win.__webfoxRemoteTest;
const prefs = await newTab("about:preferences");
T.tabs.push(prefs);
await waitFor(() => prefs.linkedBrowser.contentDocument?.readyState == "complete"); await sleep(800);
const cw = prefs.linkedBrowser.contentWindow;
cw.gSubDialog.open("chrome://browser/content/preferences/dialogs/fonts.xhtml");
await waitFor(() => cw.gSubDialog.hasDialogs && cw.gSubDialog._topDialog._frame.contentDocument?.readyState == "complete");
await sleep(800);
const a = await press();
await waitFor(() => !cw.gSubDialog.hasDialogs);
check("settings page dialog: closed", a == "close page dialog" && !cw.gSubDialog.hasDialogs, a);
close([prefs]); gB.selectedTab = T.base; await sleep(300);
"""),
    ("find bar, address bar, fullscreen", r"""
const fb = await gB.getFindBar();
fb.open(); await sleep(300);
let a = await press();
check("find bar: closed", a == "close find bar" && fb.hidden, a);
win.gURLBar.focus();
win.gURLBar.search("webfox remote test");
await waitFor(() => win.gURLBar.view.isOpen); await sleep(300);
a = await press();
check("address bar results: closed", a == "close address bar results" && !win.gURLBar.view.isOpen, a);
a = await press();
check("address bar typed text: reverted", a == "revert address bar" && !win.gURLBar.valueIsTyped && !win.gURLBar.focused, a);
try {
  await doc.documentElement.requestFullscreen();
  await waitFor(() => doc.fullscreenElement);
  a = await press();
  await waitFor(() => !doc.fullscreenElement);
  check("fullscreen: left", a == "exit fullscreen" && !doc.fullscreenElement, a);
} catch (e) {
  check("fullscreen: could not enter (skipped)", true, String(e));
}
"""),
    ("history back; the page must not see the key", r"""
const T = win.__webfoxRemoteTest;
const spy = `<script>addEventListener("keydown", e => { document.title = "SAW " + e.key; }, true)</script>`;
const hist = await newTab(page("webfox-remote-1", spy));
T.tabs.push(hist);
hist.linkedBrowser.loadURI(Services.io.newURI(page("webfox-remote-2", spy)), { triggeringPrincipal: P });
await waitFor(() => hist.linkedBrowser.currentURI.spec.includes("remote-2") && gB.canGoBack); await sleep(500);
hist.linkedBrowser.focus(); await sleep(200);
const a = await press();
await waitFor(() => hist.linkedBrowser.currentURI.spec.includes("remote-1"));
await sleep(300);
check("history back", a == "history back" && hist.linkedBrowser.currentURI.spec.includes("remote-1"), a);
check("page did not see Back", !(hist.linkedBrowser.contentTitle || "").startsWith("SAW"), hist.linkedBrowser.contentTitle);
"""),
    ("tab opened from another tab", r"""
const T = win.__webfoxRemoteTest;
gB.selectedTab = T.base; await sleep(200);
const child = await newTab(page("webfox-remote-child"), { ownerTab: T.base });
let a = await press();
await waitFor(() => !child.isConnected);
check("tab from owner: closed, owner selected", a == "close tab, back to opener" && !child.isConnected && gB.selectedTab == T.base, a);
const child2 = await newTab(page("webfox-remote-child2"), { relatedToCurrent: true, inBackground: true });
gB.selectedTab = child2; await sleep(300);
a = await press();
await waitFor(() => !child2.isConnected);
check("tab from opener: closed, opener selected", a == "close tab, back to opener" && !child2.isConnected && gB.selectedTab == T.base, a);
"""),
    ("exit hint, then quit (stubbed)", r"""
const T = win.__webfoxRemoteTest;
R._exitUntil = 0;
gB.selectedTab = T.base; await sleep(200);
let a = await press();
await waitFor(() => win.gNotificationBox.getNotificationWithValue("webfox-back-exit"));
check("exit hint shown", a == "exit hint" && win.gNotificationBox.getNotificationWithValue("webfox-back-exit"), a);
a = await press();
check("second Back quits", a == "quit" && T.quits == 1, a);
await sleep(3200);
check("exit hint gone after 3 s", !win.gNotificationBox.getNotificationWithValue("webfox-back-exit"));
R._exitUntil = 0;
"""),
    ("separate windows: About, Library, Page Info", r"""
let a;
for (const [name, type, open] of [
  ["About", "Browser:About", () => win.openAboutDialog()],
  ["Library", "Places:Organizer", () => win.PlacesCommandHook.showPlacesOrganizer("History")],
  ["Page Info", "Browser:page-info", () => win.BrowserCommands.pageInfo()],
]) {
  open();
  const w = await waitWindow(type);
  if (!w) { check(`${name} window: opened`, false); continue; }
  a = await press(w);
  const gone = await waitFor(() => w.closed);
  check(`${name} window: closed by Back`, gone, a);
}
check("no popups left open", !(R._popups.get(win) || []).some(p => p.state == "open"));
"""),
]

COLLECT = r"""
const T = win.__webfoxRemoteTest;
await T.pending;
return { checks: T.later.splice(0) };
"""

CLEANUP = r"""
const T = win.__webfoxRemoteTest;
if (T) {
  R.quit = T.realQuit;
  close(T.tabs);
  delete win.__webfoxRemoteTest;
}
R._exitUntil = 0;
"""


# --- arrow keys (#48): a test page in the first tab; keys through nsITextInputProcessor, like the remote's
ARROW_PAGE = "data:text/html," + urllib.parse.quote("""<!doctype html><title>arrows</title>
<style>body{margin:0;font:20px sans-serif} .row{display:flex;gap:60px;margin:40px}
a,button,input,[tabindex]{display:inline-block;width:160px;height:40px}</style>
<div class=row><a id=a1 href=#a1>A1</a><a id=a2 href=#a2>A2</a><a id=a3 href=#a3>A3</a></div>
<div class=row><button id=b1>B1</button><input id=t1 value="hello"><button id=b3>B3</button></div>
<div class=row><div id=r1 role=button tabindex=0 onclick="document.title='clicked r1'">R1</div>
  <div id=skip tabindex=-1>container</div><div id=game tabindex=0>game</div></div>
<div style="height:3000px"></div><a id=far href=#far>far</a>
<script>
document.getElementById("game").addEventListener("keydown", e => {
  if (e.key == "ArrowRight") { e.preventDefault(); document.title = "game got ArrowRight"; }
});
</script>""")

PRESS = r"""
const key = arguments[0];
const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
if (!tip.beginInputTransactionForTests(win)) throw new Error("no input transaction");
const codes = { ArrowUp: 38, ArrowDown: 40, ArrowLeft: 37, ArrowRight: 39, Enter: 13 };
const ev = new win.KeyboardEvent("", { key, code: key, keyCode: codes[key] });
tip.keydown(ev);
tip.keyup(ev);
await sleep(400);
return true;
"""

STATE_JS = """return { focus: document.activeElement?.id || document.activeElement?.localName, y: Math.round(scrollY),
  title: document.title, caret: document.activeElement?.selectionStart ?? null };"""


def chrome(m, body):
    w = ("const done = arguments[arguments.length - 1];(async () => {" + PRELUDE + body +
         "})().then(done, e => done({ error: String(e), stack: e.stack }));")
    m.cmd("Marionette:SetContext", {"value": "chrome"})
    return m.cmd("WebDriver:ExecuteAsyncScript", {"script": w, "args": []}).get("value")


def content(m, js):
    m.cmd("Marionette:SetContext", {"value": "content"})
    try:
        return m.cmd("WebDriver:ExecuteScript", {"script": js, "args": []}).get("value")
    finally:
        m.cmd("Marionette:SetContext", {"value": "chrome"})


def press_key(m, key):
    chrome(m, PRESS.replace("const key = arguments[0];", f"const key = {json.dumps(key)};"))


def arrows(m):
    checks = []

    def check(name, ok, info=None):
        checks.append({"name": name, "ok": bool(ok), "info": info})

    def press(key):
        press_key(m, key)
        return content(m, STATE_JS)

    chrome(m, "gB.selectedTab = gB.tabs[0]; await sleep(200);")
    m.cmd("Marionette:SetContext", {"value": "content"})
    m.cmd("WebDriver:Navigate", {"url": ARROW_PAGE})
    m.cmd("Marionette:SetContext", {"value": "chrome"})
    chrome(m, "gB.selectedBrowser.focus(); await sleep(300);")

    st = press("ArrowDown")
    check("nothing focused: Down starts at the top left", st["focus"] == "a1", st)
    st = press("ArrowRight")
    check("Right: next link in the row", st["focus"] == "a2", st)
    press("ArrowRight")
    st = press("ArrowRight")
    check("Right at the end of the row: stays (nothing there)", st["focus"] == "a3", st)
    st = press("ArrowDown")
    check("Down: the button below", st["focus"] == "b3", st)
    st = press("ArrowLeft")
    check("Left: onto the text field", st["focus"] == "t1", st)
    caret = st["caret"]
    st = press("ArrowRight" if caret == 0 else "ArrowLeft")
    check("in the text field: the caret moves, the focus stays", st["focus"] == "t1" and st["caret"] != caret, st)
    content(m, "document.activeElement.setSelectionRange(0, 0);")
    st = press("ArrowLeft")
    check("caret at the start: Left leaves the field", st["focus"] == "b1", st)
    st = press("ArrowDown")
    check("Down: role=button element below (tabindex=-1 container skipped)", st["focus"] == "r1", st)
    st = press("Enter")
    check("OK on a role=button element clicks it", st["title"] == "clicked r1", st)
    st = press("ArrowRight")
    check("Right skips the tabindex=-1 container", st["focus"] == "game", st)
    st = press("ArrowRight")
    check("a page that uses the key itself gets it", st["focus"] == "game" and st["title"] == "game got ArrowRight", st)
    content(m, "document.getElementById('r1').focus();")
    y0 = content(m, STATE_JS)["y"]
    st = press("ArrowDown")
    check("nothing visible below: the page scrolls, the focus stays", st["focus"] == "r1" and st["y"] > y0, st)
    chrome(m, 'Services.prefs.setBoolPref("webfox.remote.arrowNavigation", false);')
    try:
        content(m, "scrollTo(0, 0); document.getElementById('a1').focus();")
        st = press("ArrowRight")
        check("webfox.remote.arrowNavigation = false: arrows don't move the focus", st["focus"] == "a1", st)
    finally:
        chrome(m, 'Services.prefs.clearUserPref("webfox.remote.arrowNavigation");')
    return checks


ZONE_JS = """
const el = Services.focus.getFocusedElementForWindow(win, false, {});
const tabs = gB.tabContainer;
return { id: el?.id || el?.localName,
  zone: !el ? "none" : el.closest("#nav-bar") ? "toolbar" : el.closest("#TabsToolbar") ? "tabs"
    : el === gB.selectedBrowser ? "page" : "other",
  aria: tabs.ariaFocusableItems.indexOf(tabs.ariaFocusedItem), selected: gB.tabs.indexOf(gB.selectedTab),
  tabs: gB.tabs.length, action: R.lastAction };
"""


def toolbar(m):
    """Arrow keys between the page, the toolbar and the tabs (WebfoxRemote.sys.mjs)."""
    checks = []

    def check(name, ok, info=None):
        checks.append({"name": name, "ok": bool(ok), "info": info})

    def press(key):
        chrome(m, "R.lastAction = null;")
        press_key(m, key)
        return chrome(m, ZONE_JS)

    plain = "data:text/html," + urllib.parse.quote("<!doctype html><title>plain</title><p>no links here</p>")
    chrome(m, "gB.selectedTab = gB.tabs[0]; await sleep(200);")
    m.cmd("Marionette:SetContext", {"value": "content"})
    m.cmd("WebDriver:Navigate", {"url": ARROW_PAGE})
    m.cmd("Marionette:SetContext", {"value": "chrome"})
    chrome(m, f"""win.__tbTabs = [];
for (let i = 0; i < 2; i++) win.__tbTabs.push(gB.addTrustedTab({json.dumps(plain)}, {{ triggeringPrincipal: P, inBackground: true }}));
await sleep(800); gB.selectedBrowser.focus(); await sleep(300);""")
    try:
        content(m, "scrollTo(0, 0); document.getElementById('a2').focus();")
        st = press("ArrowUp")
        check("Up from the top row of a page: the address bar", st["zone"] == "toolbar" and st["id"] == "urlbar-input", st)
        st = press("ArrowLeft")
        left_of_urlbar = st["id"]
        check("Left from the address bar: a toolbar button", st["zone"] == "toolbar" and st["id"] != "urlbar-input", st)
        st = press("ArrowRight")
        check("Right: back to the address bar (one row across Firefox's groups)", st["id"] == "urlbar-input", st)
        st = press("ArrowRight")
        check("Right from the address bar: the next button or the end", st["zone"] == "toolbar", st)
        if st["id"] != "urlbar-input":
            press("ArrowLeft")
        st = press("ArrowUp")
        check("Up from the toolbar: the selected tab", st["zone"] == "tabs" and st["aria"] == st["selected"] == 0, st)
        st = press("ArrowRight")
        check("Right in the tabs: the frame moves, the tab does not switch", st["aria"] == 1 and st["selected"] == 0, st)
        press("ArrowRight")
        st = press("ArrowRight")
        check("Right after the last tab: the new-tab button", st["id"] == "tabs-newtab-button", st)
        st = press("ArrowLeft")
        check("Left from the new-tab button: the last tab", st["zone"] == "tabs" and st["aria"] == 2, st)
        press("ArrowLeft")
        st = press("Enter")
        check("OK on a tab: switches to it and goes to the page", st["selected"] == 1 and st["zone"] == "page", st)
        chrome(m, "await sleep(500);")
        st = press("ArrowUp")
        check("Up on a page without links: the toolbar, where it was left", st["zone"] == "toolbar" and st["id"] == "urlbar-input", st)
        st = press("ArrowDown")
        check("Down from the toolbar: the page", st["zone"] == "page", st)
        press("ArrowUp")
        press("ArrowUp")
        st = press("ArrowDown")
        check("Down from the tabs: the toolbar", st["zone"] == "toolbar", st)
        st = press("BrowserBack")
        check("Back in the toolbar: back to the page", st["zone"] == "page" and st["action"] == "back to page", st)
        chrome(m, "gB.selectedTab = gB.tabs[0]; await sleep(500); gB.selectedBrowser.focus(); await sleep(300);")
        content(m, "const f = document.getElementById('far'); f.scrollIntoView(); f.focus();")
        y0 = content(m, "return scrollY")
        st = press("ArrowUp")
        y1 = content(m, "return scrollY")
        check("Up on a scrolled page with nothing above: scrolls, stays on the page", st["zone"] == "page" and y1 < y0, {**st, "y": [y0, y1]})
        chrome(m, """const t = gB.addTrustedTab("about:blank", { triggeringPrincipal: P }); win.__tbTabs.push(t);
gB.selectedTab = t; await sleep(800); gB.selectedBrowser.focus(); await sleep(300);""")
        st = press("ArrowUp")
        check("Up on a blank tab: the toolbar", st["zone"] == "toolbar", st)
        chrome(m, 'gB.selectedTab = gB.tabs[0]; await sleep(500); gB.selectedBrowser.focus(); await sleep(300);')
        content(m, "scrollTo(0, 0); document.getElementById('a2').focus();")
        chrome(m, 'Services.prefs.setBoolPref("webfox.remote.arrowNavigation", false);')
        st = press("ArrowUp")
        check("webfox.remote.arrowNavigation = false: Up stays on the page", st["zone"] == "page", st)
    finally:
        chrome(m, """Services.prefs.clearUserPref("webfox.remote.arrowNavigation");
for (const t of win.__tbTabs || []) if (t.isConnected) gB.removeTab(t, { skipPermitUnload: true, animate: false });""")
    return checks


def run(m, script):
    wrapped = ("const done = arguments[arguments.length - 1];"
               "(async () => {" + script + "})().then(done, e => done({ error: String(e), stack: e.stack }));")
    return m.js(wrapped, asynchronous=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=fxq.PORT)
    ap.add_argument("what", choices=["state", "back", "arrows", "toolbar"])
    a = ap.parse_args()
    # the test opens prompts itself: Marionette must not dismiss them
    m = fxq.Marionette(port=a.port, capabilities={"unhandledPromptBehavior": "ignore"})
    m.cmd("WebDriver:SetTimeouts", {"script": 110000})
    if a.what == "state":
        print(json.dumps(run(m, PRELUDE + STATE_BODY), indent=2, ensure_ascii=False))
        return 0
    if a.what in ("arrows", "toolbar"):
        checks = arrows(m) if a.what == "arrows" else toolbar(m)
        print(json.dumps(checks, indent=2, ensure_ascii=False))
        bad = [c for c in checks if not c["ok"]]
        print(f"{a.what}: {len(checks) - len(bad)}/{len(checks)} checks passed", file=sys.stderr)
        return 1 if bad else 0
    checks = []
    try:
        for name, body, *background in STEPS:
            try:
                out = run(m, PRELUDE + body + "\nreturn { checks };")
            except RuntimeError as e:
                out = {"error": str(e)}
            if background:
                for _ in range(30):  # refused while the prompt is open
                    time.sleep(1)
                    try:
                        out = run(m, PRELUDE + COLLECT)
                        break
                    except RuntimeError as e:
                        out = {"error": str(e)}
            if isinstance(out, dict) and "error" in out:
                checks.append({"name": f"{name}: script error", "ok": False, "info": out})
                break
            checks += (out or {}).get("checks", [])
    finally:
        run(m, PRELUDE + CLEANUP + "\nreturn true;")
    print(json.dumps(checks, indent=2, ensure_ascii=False))
    bad = [c for c in checks if not c["ok"]]
    print(f"back: {len(checks) - len(bad)}/{len(checks)} checks passed", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
