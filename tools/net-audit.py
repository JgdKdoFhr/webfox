#!/usr/bin/env python3
"""Outgoing connections of webfox on a fresh profile (#25): drive the phases, then list every host per phase.

Start the browser (desktop build, installed like the IPK: webfox.cfg, webos/chrome, the package prefs) on a fresh
profile with Marionette, without Marionette's "recommended prefs" (they point Mozilla's services to localhost):

    user.js:  user_pref("marionette.port", 2828); user_pref("remote.prefs.recommended", false);
    env:      MOZ_LOG=timestamp,sync,nsHostResolver:4,nsHttp:3 MOZ_LOG_FILE=<dir>/net
    args:     --marionette -remote-allow-system-access

    tools/net-audit.py [--port N] run <phases.json>       phases: start (from process start), page, addons, daily
                                                         (forced once-a-day tasks), restart (second start)
    tools/net-audit.py report <phases.json> <log> ...    hosts per phase, with example requests (path, no query)

The log holds DNS lookups and HTTP request headers of a test profile; read it locally, don't upload it.
"""
import argparse
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

spec = importlib.util.spec_from_file_location("fxq", os.path.join(os.path.dirname(os.path.abspath(__file__)), "fxq.py"))
fxq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fxq)

PAGE = "https://example.com/"
WAIT = {"start": 180, "page": 30, "addons": 30, "daily": 90, "restart": 120}

DAILY = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const out = [];
  const step = async (name, fn) => { try { await fn(); out.push(name); } catch (e) { out.push(`${name}: ${e}`); } };
  // the update timer manager runs due timers (add-on updates, ...): make them all due
  for (const name of Services.prefs.getChildList("app.update.lastUpdateTime.")) {
    Services.prefs.setIntPref(name, 0);
  }
  // the JS object takes a stand-in timer (it sets the next delay on it); through XPCOM it would need a real nsITimer
  await step("timers", () => {
    const tm = Cc["@mozilla.org/updates/timer-manager;1"].getService(Ci.nsITimerCallback);
    (tm.wrappedJSObject || tm).notify({ delay: 0 });
  });
  await step("idle-daily", () => Services.obs.notifyObservers(null, "idle-daily"));
  const { AddonManagerPrivate } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
  await step("addon-updates", () => AddonManagerPrivate.backgroundUpdateCheck());
  const { RemoteSettings } = ChromeUtils.importESModule("resource://services-settings/remote-settings.sys.mjs");
  await step("remote-settings", () => RemoteSettings.pollChanges({ trigger: "manual" }));
  return out;
})().then(done, e => done(String(e)));
"""


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def connect(port, tries=60):
    for _ in range(tries):
        try:
            return fxq.Marionette(port=port)
        except OSError:
            time.sleep(1)
    raise SystemExit(f"no Marionette on port {port}")


def run(port, out):
    phases = [{"name": "start", "at": None}]  # from process start
    m = connect(port)
    m.cmd("WebDriver:SetTimeouts", {"script": 120000})
    time.sleep(WAIT["start"])

    phases.append({"name": "page", "at": now(), "url": PAGE})
    m.cmd("Marionette:SetContext", {"value": "content"})
    m.cmd("WebDriver:Navigate", {"url": PAGE})
    time.sleep(WAIT["page"])

    phases.append({"name": "addons", "at": now()})
    m.cmd("WebDriver:Navigate", {"url": "about:addons"})
    time.sleep(WAIT["addons"])
    m.cmd("WebDriver:Navigate", {"url": "about:blank"})

    phases.append({"name": "daily", "at": now()})
    m.cmd("Marionette:SetContext", {"value": "chrome"})
    phases[-1]["steps"] = m.cmd("WebDriver:ExecuteAsyncScript", {"script": DAILY, "args": []}).get("value")
    time.sleep(WAIT["daily"])

    phases.append({"name": "restart", "at": now()})
    try:
        m.cmd("Marionette:Quit", {"flags": ["eRestart", "eAttemptQuit"]})
    except Exception:
        pass
    time.sleep(10)
    m = connect(port)
    time.sleep(WAIT["restart"])
    phases.append({"name": "end", "at": now()})
    with open(out, "w") as f:
        json.dump(phases, f, indent=2)
    print(json.dumps(phases, indent=2))


TS = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC - \[([^\]]+)\]: \w/(\w+) (.*)$")
RESOLVE = re.compile(r"Resolving host \[([^\]]+)\]")
REQLINE = re.compile(r"^\s*(GET|POST|PUT|HEAD|OPTIONS|DELETE|PATCH|CONNECT) (\S+) HTTP/")
HOSTHDR = re.compile(r"^\s*Host: (\S+)", re.I)


def report(phases_file, logs):
    phases = json.load(open(phases_file))
    bounds = [(p["name"], p["at"]) for p in phases]

    def phase_of(ts):
        name = bounds[0][0]
        for n, at in bounds[1:]:
            if at and ts >= at:
                name = n
        return name

    hosts = {}  # host -> {phases: set, requests: {path: count}}
    pending = {}  # thread -> request line waiting for its Host header
    for log in logs:
        for line in open(log, errors="replace"):
            mt = TS.match(line.rstrip("\n"))
            if not mt:
                continue
            ts, thread, module, msg = mt.groups()
            ph = phase_of(ts)
            r = RESOLVE.search(msg)
            if r and module == "nsHostResolver":
                h = r.group(1)
                hosts.setdefault(h, {"phases": set(), "requests": {}})["phases"].add(ph)
                continue
            if module != "nsHttp":
                continue
            rl = REQLINE.match(msg)
            if rl:
                pending[thread] = (rl.group(1), rl.group(2).split("?")[0][:90], ph)
                continue
            hh = HOSTHDR.match(msg)
            if hh and thread in pending:
                method, path, rph = pending.pop(thread)
                h = hh.group(1).split(":")[0]
                e = hosts.setdefault(h, {"phases": set(), "requests": {}})
                e["phases"].add(rph)
                key = f"{rph}: {method} {path}"
                e["requests"][key] = e["requests"].get(key, 0) + 1

    order = [n for n, _ in bounds]
    for h in sorted(hosts, key=lambda h: (min(order.index(p) for p in hosts[h]["phases"]), h)):
        e = hosts[h]
        print(f"{h}  [{', '.join(p for p in order if p in e['phases'])}]")
        for k, n in sorted(e["requests"].items())[:12]:
            print(f"    {k}" + (f"  x{n}" if n > 1 else ""))
        if len(e["requests"]) > 12:
            print(f"    ... {len(e['requests']) - 12} more")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=fxq.PORT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("phases")
    p = sub.add_parser("report")
    p.add_argument("phases")
    p.add_argument("logs", nargs="+")
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.port, a.phases)
    else:
        report(a.phases, a.logs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
