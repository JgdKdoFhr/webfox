#!/usr/bin/env python3
"""Test TV mode (webos/chrome/WebfoxTvMode.sys.mjs, #49) over Marionette, against a small web server of its own.

The server plays the part of YouTube on localhost: normal pages, and a page /tv that uses LG's Back key (461) on a
video and ignores it on its start page. YouTube itself is not contacted (it answers automated visits with a robot
check); how YouTube's own TV interface behaves is tested by hand.

Needs Marionette with system access (see tools/memguard-test.py), and webos/chrome/ installed into the build's GRE
dir as tools/package-webos.sh does.   tools/tv-mode-test.py [--port N]      Exit code 1 if a check failed.
"""
import argparse
import http.server
import importlib.util
import json
import os
import sys
import threading

spec = importlib.util.spec_from_file_location("fxq", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fxq.py"))
fxq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fxq)

TV = """<!doctype html><title>tv</title><a id=a href="#x">a</a><br><br><a id=b href="#y">b</a><script>
const keys = []; const show = () => { document.title = JSON.stringify({ tv: 1, ua: navigator.userAgent, keys,
  focus: document.activeElement.id }); };
addEventListener("keydown", e => { keys.push(e.keyCode); if (e.keyCode == 461 && location.hash.startsWith("#/watch"))
  location.hash = "#/"; setTimeout(show, 50); });
a.focus(); fetch("/tv-data").then(show);
</script>"""
PAGE = """<!doctype html><title>page</title><h1>page</h1><script>
fetch("/page-data").then(() => { document.title = JSON.stringify({ page: location.pathname + location.search,
  ua: navigator.userAgent }); });</script>"""


class Site(http.server.BaseHTTPRequestHandler):
    log = []

    def do_GET(self):
        path = self.path.split("?")[0]
        Site.log.append({"path": self.path, "tv": "Web0S" in self.headers.get("User-Agent", "")})
        body = (TV if path == "/tv" else "{}" if path.endswith("-data") else PAGE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if path.endswith("-data") else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


TEST = r"""
const { WebfoxRemote: R } = ChromeUtils.importESModule("resource://webfox/WebfoxRemote.sys.mjs");
const { WebfoxTvMode: TV } = ChromeUtils.importESModule("resource://webfox/WebfoxTvMode.sys.mjs");
const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");
const win = Services.wm.getMostRecentWindow("navigator:browser"), gB = win.gBrowser, doc = win.document;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const checks = [];
const check = (name, ok, info) => checks.push({ name, ok: !!ok, info });
const waitFor = async (cond, ms = 6000) => { const end = Date.now() + ms;
  while (Date.now() < end) { try { if (await cond()) return true; } catch (e) {} await sleep(50); } return false; };
const P = Services.scriptSecurityManager.getSystemPrincipal();
const b = () => gB.selectedBrowser;
const url = () => b().currentURI.spec.replace(SITE, "");
const title = () => { try { return JSON.parse(b().contentTitle); } catch (e) { return {}; } };
const load = async (path, ready) => {
  b().fixupAndLoadURIString(path.includes(":") ? path : SITE + path, { triggeringPrincipal: P });
  const ok = await waitFor(() => ready(title())); await sleep(300); return ok; };
const key = async (k, code = 0) => { const t = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
  t.beginInputTransactionForTests(win); const e = new win.KeyboardEvent("", { key: k, keyCode: code });
  R.lastAction = null; t.keydown(e); t.keyup(e); await sleep(1100); return R.lastAction; };
// hidden: out of the window, and the page has all of it
const hidden = () => doc.getElementById("navigator-toolbox").getBoundingClientRect().bottom <= 0 &&
  b().getBoundingClientRect().top === 0 && Math.abs(b().getBoundingClientRect().height - win.innerHeight) < 1;
const errors = [];
const listener = { observe(m) { if (m instanceof Ci.nsIScriptError && /urlbar|webfox/i.test(m.sourceName)) errors.push(m.errorMessage); } };
Services.console.registerListener(listener);
const mouse = async (type, y) => { win.synthesizeMouseEvent(type, 900, y, { button: 0, clickCount: type == "mousemove" ? 0 : 1 }); await sleep(300); };
const isTv = t => t.tv && t.ua.includes("Web0S"), isPage = path => t => t.page === path && t.ua.includes("Firefox/");
const PREFS = ["webfox.tv.enabled", "webfox.tv.hosts"];
const realQuit = R.quit; let quits = 0; R.quit = () => { quits++; };
const old = gB.selectedTab, tabs = [];
const open = async () => { const t = gB.addTrustedTab("about:blank", { triggeringPrincipal: P }); tabs.push(t); gB.selectedTab = t; await sleep(300); };
try {
  Services.prefs.setStringPref("webfox.tv.hosts", "localhost");
  await open();
  // where pages go, and what they are told
  await load("/", isTv);
  check("home page opens the TV interface, with the TV user agent", url() == "/tv" && isTv(title()), [url(), title()]);
  check("toolbar hidden", hidden());
  await load("/watch?v=abc_1-2&t=5", t => isTv(t) && url().includes("watch"));
  check("a video opens in the TV interface", url() == "/tv#/watch?v=abc_1-2", url());
  // keys
  await key("ArrowDown", 40);
  check("arrow keys: the page's, webfox does not move the focus", title().keys?.includes(40) && title().focus == "a", title());
  await key("BrowserBack");
  check("Back on a video: the page uses it", url() == "/tv#/" && title().keys.includes(461), [url(), title(), R.lastAction]);
  let a = await key("BrowserBack");
  check("Back not used, nothing before the TV interface: exit hint, toolbar shown and focused",
        a == "exit hint" && !hidden() && R.zone(win).kind == "toolbar", [a, hidden(), R.zone(win).kind]);
  a = await key("BrowserBack");
  check("second Back quits", a == "quit" && quits == 1, [a, quits]);
  R._exitUntil = 0;
  a = await key("BrowserBack");
  check("Back in the toolbar: to the page, toolbar hidden again", a == "back to page" && hidden(), [a, hidden()]);
  // other pages
  await load("/@channel", isPage("/@channel"));
  check("other pages of the site: normal, Firefox's user agent", isPage("/@channel")(title()) && !hidden(), title());
  await load("/tv", isTv);
  a = await key("BrowserBack");
  await waitFor(() => isPage("/@channel")(title()));
  check("Back not used: to the page before the TV interface", url() == "/@channel" && !b().browsingContext.customUserAgent, [a, url()]);
  await load("/shorts/xyz", t => isTv(t) && url().includes("xyz"));
  check("Shorts open as a video", url() == "/tv#/watch?v=xyz", url());
  await load(SITE.replace("localhost", "127.0.0.1") + "/watch?v=q", isPage("/watch?v=q"));
  check("other sites are left alone", isPage("/watch?v=q")(title()) && !hidden(), title());
  // tabs
  const pageTab = gB.selectedTab;
  await open(); await load("/", isTv);
  const tvTab = gB.selectedTab;
  gB.selectedTab = pageTab; await sleep(500);
  check("other tab selected: toolbar back", !hidden());
  gB.selectedTab = tvTab; await sleep(500);
  check("TV tab selected: toolbar hidden", hidden());
  // pointer
  await mouse("mousemove", 400); check("pointer on the page: still hidden", hidden());
  await mouse("mousemove", 0); check("pointer at the top edge: toolbar shown", !hidden());
  await mouse("mousedown", 700); await mouse("mouseup", 700); check("click on the page: hidden again", hidden());
  // menu
  const item = async () => { win.PanelUI.show(); await waitFor(() => win.PanelUI.panel.state == "open"); await sleep(300);
    return doc.getElementById("appMenu-webfox-tv-button"); };
  await load("/watch?v=abc", t => isTv(t) && url().includes("watch"));
  let i = await item();
  check("menu item, checked", i?.getAttribute("label") == "YouTube for TV" && i.hasAttribute("checked"), i?.outerHTML);
  i.click(); await waitFor(() => isPage("/watch?v=abc")(title())); await sleep(400);
  check("switched off: same video on the normal page, toolbar shown", url() == "/watch?v=abc" && isPage("/watch?v=abc")(title()) && !hidden(), [url(), title()]);
  await load("/", isPage("/"));
  check("off: home page stays normal", url() == "/" && isPage("/")(title()), title());
  await load("/watch?v=abc", isPage("/watch?v=abc"));
  i = await item();
  check("menu item unchecked", i && !i.hasAttribute("checked"));
  i.click(); await waitFor(() => isTv(title())); await sleep(400);
  check("switched on: same video in the TV interface", url() == "/tv#/watch?v=abc" && hidden(), url());
} finally {
  R.quit = realQuit; R._exitUntil = 0;
  for (const p of PREFS) Services.prefs.clearUserPref(p);
  gB.selectedTab = old;
  for (const t of tabs) gB.removeTab(t, { animate: false });
}
await sleep(300);
check("afterwards: toolbar shown", !hidden());
Services.console.unregisterListener(listener);
check("no errors from the address bar or webfox", !errors.length, errors.slice(0, 5));
return { checks };
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=fxq.PORT)
    a = ap.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    m = fxq.Marionette(port=a.port)
    m.cmd("WebDriver:SetTimeouts", {"script": 110000})
    script = f"const SITE = 'http://localhost:{server.server_port}';" + TEST
    out = m.js("const done = arguments[arguments.length - 1];"
               "(async () => {" + script + "})().then(done, e => done({ error: String(e), stack: e.stack }));",
               asynchronous=True)
    checks = out.get("checks", [])
    # every request the server saw: the TV user agent on /tv and what it loads, nowhere else
    wrong = [r for r in Site.log if r["tv"] != r["path"].startswith("/tv") and r["path"] != "/favicon.ico"]
    checks.append({"name": "server: TV user agent for the TV interface only", "ok": bool(Site.log) and not wrong,
                   "info": wrong or f"{len(Site.log)} requests"})
    print(json.dumps(out, indent=2, ensure_ascii=False))
    bad = [c for c in checks if not c["ok"]]
    print(f"tv mode: {len(checks) - len(bad)}/{len(checks)} checks passed", file=sys.stderr)
    return 1 if bad or "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
