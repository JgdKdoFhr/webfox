#!/usr/bin/env python3
"""Test "no screen saver while a video plays" (#50) without a TV.

    tools/screensaver-test.py launcher        webos/launcher/screensaver.c, compiled for this computer, against a fake
                                              libhelpers.so.2 that asks like the TV; needs only gcc
    tools/screensaver-test.py [--port N] firefox
                                              webos/chrome/WebfoxScreenSaver.sys.mjs over Marionette: which videos
                                              create the file. Start Firefox with WEBFOX_VIDEO_FLAG=<file>

What only a TV shows: that LG's service accepts webfox's answers (log: "[webfox-screensaver]").
Exit code 1 if a check failed.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FAKE = r"""
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
typedef struct H { int (*cb)(void *, void *, struct H *); void *u, *x; int multiple, pub; unsigned long t; } H;
static H *sub;
static void *tv(void *unused) { /* like libhelpers: on its own thread */
  const char *q[] = {"{\"subscribed\":true,\"returnValue\":true}",
    "{\"state\":\"Active\",\"timestamp\":\"111\",\"returnValue\":true}", "{\"state\" : \"Active\", \"timestamp\" : 222}",
    "{\"timestamp\":\"3\\\"bad\"}", "{\"state\":\"Active\",\"timestamp\":\"444\"}"};
  for (int i = 0; i < 5; i++) { usleep(300000); sub->cb(0, (void *)q[i], sub); }
  return unused;
}
int HLunaServiceCall(const char *uri, const char *payload, H *c) {
  printf("%s %d %d %s\n", strrchr(uri, '/') + 1, c->multiple, c->pub, payload); fflush(stdout);
  if (c->multiple) { pthread_t t; sub = c; pthread_create(&t, 0, tv, 0); }
  return 0;
}
const char *HLunaServiceMessage(void *m) { return m; }
"""
MAIN = r"""
#include <signal.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>
#include "screensaver.h"
int main(int c, char **v) { pid_t p = screensaver_start(v[1], v[2]); if (p < 0) return 3;
  usleep(atoi(v[3]) * 1000); return c > 4 ? 0 : waitpid(p, 0, WNOHANG) == p ? 2 : (kill(p, SIGKILL), 0); }
"""


def launcher(check):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (("fake.c", FAKE), ("main.c", MAIN)):
            with open(f"{tmp}/{name}", "w") as f:
                f.write(text)
        src = f"{ROOT}/webos/launcher"
        os.mkdir(f"{tmp}/lib")
        subprocess.run(["gcc", "-shared", "-fPIC", "-o", f"{tmp}/lib/libhelpers.so.2", f"{tmp}/fake.c", "-lpthread"], check=True)
        subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", f"-I{src}", "-o", f"{tmp}/t", f"{tmp}/main.c",
                        f"{src}/screensaver.c", "-ldl"], check=True)
        flag, env = f"{tmp}/flag", dict(os.environ, LD_LIBRARY_PATH=f"{tmp}/lib")
        open(flag, "w").close()
        p = subprocess.Popen([f"{tmp}/t", "io.test.app", flag, "2000"], env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        time.sleep(0.2)
        check("a file left over from a crash is removed", not os.path.exists(flag))
        time.sleep(0.55)                     # the first question (0.6 s) finds no video
        open(flag, "w").close()              # the second one (0.9 s) does
        time.sleep(0.45)
        os.remove(flag)
        out, err = p.communicate(timeout=10)
        calls = [line.split(" ", 3) for line in out.splitlines()]
        check("registers once, as a subscription on the public bus",
              [c[:3] for c in calls if c[0].startswith("register")] == [["registerScreenSaverRequest", "1", "1"]], calls)
        answers = [json.loads(c[3]) for c in calls if c[0] == "responseScreenSaverRequest"]
        want = [{"clientName": "io.test.app", "ack": a, "timestamp": t} for a, t in ((True, "111"), (False, 222), (True, "444"))]
        check("answers: yes without a video, no with one, yes after it; nothing for a broken message", answers == want, answers)
        check("still running afterwards", p.returncode == 0, p.returncode)
        check("the log says why", "no, a video plays" in err and "registered: " in err, err)
        p = subprocess.run([f"{tmp}/t", "io.test.app", flag, "300", "leave"], env=env, capture_output=True, text=True, timeout=10)
        check("ends with the launcher", p.returncode == 0)   # its output pipes close only when the child is gone
        p = subprocess.run([f"{tmp}/t", "io.test.app", flag, "500"], capture_output=True, text=True, timeout=10)
        check("TV without the library: says so and ends", p.returncode == 2 and "not available" in p.stderr, p.stderr)
        p = subprocess.run([f"{tmp}/t", 'x","ack":"', flag, "100"], env=env, capture_output=True, timeout=10)
        check("refuses an app ID that is not one", p.returncode == 3)


JS = r"""
const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const win = Services.wm.getMostRecentWindow("navigator:browser"), gB = win.gBrowser;
const P = Services.scriptSecurityManager.getSystemPrincipal();
const PREF = "webfox.screensaver.offDuringVideo";
const checks = [], check = (name, ok, info) => checks.push({ name, ok: !!ok, info });
const file = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
file.initWithPath(Services.env.get("WEBFOX_VIDEO_FLAG"));
const becomes = async want => { for (let i = 0; i < 60; i++) { if (file.exists() === want) { await sleep(400); return file.exists() === want; }
  await sleep(50); } return false; };
const old = gB.selectedTab, tabs = [];
const open = async html => { const t = gB.addTab("data:text/html," + encodeURIComponent(html), { triggeringPrincipal: P });
  tabs.push(t); gB.selectedTab = t; await sleep(900); return t; };
const js = (t, code) => t.linkedBrowser.loadURI(Services.io.newURI("javascript:void(" + encodeURIComponent(code) + ")"), { triggeringPrincipal: t.linkedBrowser.contentPrincipal });
const STREAM = `<canvas id=c></canvas><video id=v muted autoplay></video><script>const x = c.getContext("2d");
  setInterval(() => { x.fillStyle = "#" + (Math.random() * 4096 | 0).toString(16).padStart(3, "0"); x.fillRect(0, 0, 300, 150); }, 50);
  v.srcObject = c.captureStream(20);</script>`;
// a silent recording of the same picture, as a file
const SILENT = STREAM.replace("</script>", `
  const r = new MediaRecorder(v.srcObject), d = []; r.ondataavailable = e => d.push(e.data);
  r.onstop = () => { v.pause(); const w = document.body.appendChild(document.createElement("video")); w.loop = w.muted = true;
    w.src = URL.createObjectURL(new Blob(d)); w.play().then(() => document.title = "plays"); };
  r.start(); setTimeout(() => r.stop(), 700);</script>`);
try {
  check("no video: no file", !file.exists());
  const t = await open(STREAM);
  check("video plays", await becomes(true));
  gB.selectedTab = old; check("other tab selected", await becomes(false));
  gB.selectedTab = t; check("video's tab again", await becomes(true));
  js(t, "v.pause()"); check("paused", await becomes(false));
  js(t, "v.play()"); check("plays again", await becomes(true));
  Services.prefs.setBoolPref(PREF, false); check("switched off while it plays", await becomes(false));
  Services.prefs.setBoolPref(PREF, true); check("switched on", await becomes(true));
  gB.removeTab(t, { animate: false }); tabs.pop(); check("tab closed", await becomes(false));
  const s = await open(SILENT); await sleep(1500);
  check("silent video file: no file", s.label === "plays" && !file.exists(), [s.label, file.exists()]);
  const l = await open("<title>x</title>still page"); await sleep(300);
  check("still page", !file.exists());
} finally {
  Services.prefs.clearUserPref(PREF); gB.selectedTab = old; for (const t of tabs) gB.removeTab(t, { animate: false });
}
return checks;
"""


def firefox(check, port):
    spec = importlib.util.spec_from_file_location("fxq", f"{ROOT}/tools/fxq.py")
    fxq = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fxq)
    m = fxq.Marionette(port=port)
    m.cmd("WebDriver:SetTimeouts", {"script": 60000})
    out = m.js("const done = arguments[arguments.length - 1];"
               "(async () => {" + JS + "})().then(done, e => done([{ name: String(e), ok: false, info: e.stack }]));",
               asynchronous=True)
    for c in out:
        check(c["name"], c["ok"], c.get("info"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=2828)
    ap.add_argument("what", choices=["launcher", "firefox"])
    a = ap.parse_args()
    results = []

    def check(name, ok, info=None):
        results.append(bool(ok))
        print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f'   {info}'}")

    launcher(check) if a.what == "launcher" else firefox(check, a.port)
    print(f"{a.what}: {sum(results)}/{len(results)} checks passed")
    sys.exit(0 if results and all(results) else 1)
