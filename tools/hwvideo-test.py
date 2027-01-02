#!/usr/bin/env python3
"""Test hardware video from the page to the TV's player (#58), without a TV.

    tools/hwvideo-test.py [ok] [two] [size] [breaks] [gone] [refuse] [off]

Starts headless desktop builds (build/obj-desktop) with the launcher's player (webos/launcher/videoplayer.c) and the fake
LG player of tools/videoplayer-test.py, and plays Firefox's own H.264 test files:
    ok       a file and a stream (MediaSource): play, pause, seek, volume, end, loop, running out of data, a second video
    two      several videos share the decoder; as on the TV, H.264 has no software decoder (also in size, breaks, gone)
    size     a stream changes its size
    breaks   LG's player fails in the middle of a video: it goes on there
    gone     LG's player never works: H.264 is not offered any more
    refuse   LG's player refuses the video: it has to play in software
    off      pref off: the player must not be asked
What only a TV shows: the picture, sound in sync, LG's real player. Exit code 1 if a check failed.
"""
import functools
import http.server
import importlib.util
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA = f"{os.environ.get('FXW_SRC', '')}/dom/media"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), f"{ROOT}/tools/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fxq, vp = load("fxq"), load("videoplayer-test")

JS = r"""
const mode = "@MODE@", checks = [], check = (name, ok, info) => checks.push({ name, ok: !!ok, info: String(info ?? "") });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (f, ms = 8000) => { const e = performance.now() + ms; while (performance.now() < e) { if (f()) return true; await sleep(20); } return false; };
const on = (v, e, ms = 8000) => new Promise(r => { v.addEventListener(e, () => r(true), { once: true }); setTimeout(r, ms, false); });
const get = async f => (await fetch(f)).arrayBuffer();
const near = (a, b, d = 0.15) => Math.abs(a - b) <= d;
const video = () => { const v = document.body.appendChild(document.createElement("video")); v.events = [];
  for (const e of ["waiting", "playing", "seeking", "seeked", "ended", "error", "loadeddata"]) v.addEventListener(e, () => v.events.push(e)); return v; };
const info = v => `${v.currentTime} rs${v.readyState} ${v.error?.message} ${v.events}`;
const H264 = 'video/mp4; codecs="avc1.4d4015"', VP9 = 'video/webm; codecs="vp9"', offered = t => MediaSource.isTypeSupported(t);
const runs = async (v, ms = 700) => { const t = v.currentTime; await sleep(ms); return v.currentTime - t > ms / 2000; };
try {
  const file = URL.createObjectURL(new Blob([await get("test/gizmo.mp4")], { type: "video/mp4" }));
  const v = video();
  if (mode === "two") {
    const [a, b, c] = [video(), video(), video()]; b.muted = true;
    for (const x of [a, b, c]) { x.src = file; check("loads without the decoder", await on(x, "loadeddata") && x.paused, info(x)); }
    b.currentTime = 1; check("seek before the first play", await on(b, "seeked") && near(b.currentTime, 1), info(b));
    await a.play(); check("the first plays", await until(() => a.currentTime > 0.4), info(a));
    b.play().catch(() => {}); await sleep(1500);
    check("a muted one waits", near(b.currentTime, 1, 0.01) && !b.error, info(b));
    check("meanwhile the first runs on", await runs(a), info(a));
    b.muted = false; check("unmuted, it takes the decoder", await until(() => b.currentTime > 1.3) && a.paused, [info(a), info(b)]);
    b.muted = true; const was = a.currentTime; await a.play().catch(() => {}); check("the first takes it back", await until(() => b.paused && a.currentTime > was + 0.3), info(a));
    b.currentTime = 1; await on(b, "seeked"); b.play().catch(() => {}); await sleep(300);
    a.pause(); check("its turn when the first is paused", await until(() => b.currentTime > 1.3), info(b));
    await c.play().catch(() => {}); check("one with sound takes the decoder", await until(() => c.currentTime > 0.4), info(c));
    check("the other is paused", b.paused && !b.error, info(b)); const at = b.currentTime, ata = a.currentTime;
    c.pause(); await b.play().catch(() => {}); check("and goes on where it was", await until(() => b.currentTime > at + 0.2) && b.currentTime < at + 1.5, [at, info(b)]);
    await a.play().catch(() => {}); check("the first too", await until(() => a.currentTime > ata + 0.3) && a.currentTime < ata + 1.5, [ata, info(a)]);
    a.currentTime = 5; check("plays to the end", await until(() => a.ended), info(a));
    await b.play().catch(() => {}); check("a muted one gets it after the end", await until(() => !b.paused && b.currentTime > at + 0.5), info(b));
    b.pause(); await a.play().catch(() => {}); check("played again from the start", await until(() => a.currentTime > 0.3 && a.currentTime < 2), info(a));
    check("offered: H.264", offered(H264) && offered('video/mp4; codecs="avc1.640028"; width=1920; height=1080; framerate=60'));
    check("not offered: 4K, 120 fps, 10 bit", !['"avc1.640028"; width=3840; height=2160', '"avc1.640028"; framerate=120', '"avc1.6e0028"'].some(t => offered(`video/mp4; codecs=${t}`)));
    check("VP9 is hidden from sites on the list", !offered(VP9) && offered('audio/webm; codecs="opus"'));
    return checks;
  }
  if (mode === "size") {
    const m = new MediaSource(), s = video(); s.src = URL.createObjectURL(m); await on(m, "sourceopen");
    const b = m.addSourceBuffer('video/mp4; codecs="avc1.4d4015,mp4a.40.2"'), add = async f => { const d = await get("mediasource/test/bipbop/" + f); b.appendBuffer(d); await on(b, "updateend"); };
    await add("bipbopinit.mp4"); await add("bipbop1.m4s"); await add("bipbop2.m4s"); const w = s.videoWidth, end = b.buffered.end(0);
    b.timestampOffset = end; await add("bipbop_480_624kbps-videoinit.mp4"); await add("bipbop_480_624kbps-video1.m4s"); m.endOfStream();
    await s.play(); check("plays across the change", await until(() => s.currentTime > end + 0.3), info(s));
    check("the page sees the new size", s.videoWidth > w, [w, s.videoWidth]);
    return checks;
  }
  if (mode === "gone") {
    check("VP9 is hidden at first", !offered(VP9) && offered(H264));
    for (const i of [1, 2]) { const x = video(); x.src = file; x.play().catch(() => {}); check("error, no endless waiting", await until(() => x.error, 15000), info(x)); x.remove(); x.src = ""; await sleep(600); }
    check("H.264 is not offered any more", !offered(H264) && !document.createElement("video").canPlayType(H264));
    check("VP9 is back", offered(VP9));
    return checks;
  }
  v.volume = 0.3; v.src = file;
  check("first picture", await on(v, "loadeddata"), info(v));
  check("size and length are known", v.videoWidth === 560 && near(v.duration, 5.6, 0.2), [v.videoWidth, v.duration]);
  await v.play();
  check("plays", await until(() => v.currentTime > 0.4), info(v));
  if (mode === "breaks") {
    let back = 0, last = 0; const t = setInterval(() => { back = Math.max(back, last - v.currentTime); last = v.currentTime; }, 20);
    check("goes on after the failure", await until(() => v.currentTime > 2.5, 12000) && !v.error && !v.paused, info(v));
    check("where it was", back < 0.5, back); clearInterval(t);
    return checks;
  }
  if (mode === "ok") {
    v.pause(); await sleep(400); const t = v.currentTime; await sleep(500);
    check("pause holds", v.currentTime === t, [t, v.currentTime]);
    await v.play(); check("plays on", await runs(v), info(v));
    v.currentTime = 3.3; check("seek", await on(v, "seeked") && near(v.currentTime, 3.3), info(v));
    check("plays after the seek", await until(() => v.currentTime > 3.7) && v.currentTime < 4.6, info(v));
    v.currentTime = 2.9; await on(v, "seeked"); let still = 0, last = v.currentTime, since = performance.now(), low = 9;
    for (const e = since + 1500; performance.now() < e; await sleep(20)) { const n = v.currentTime; low = Math.min(low, n); if (n !== last) { last = n; since = performance.now(); } still = Math.max(still, performance.now() - since); }
    check("after a seek the time soon goes on, from the target", still < 1000 && low >= 2.85 && last > 3.2, [still, low, last]);
    v.currentTime = 1; v.currentTime = 4; v.currentTime = 2;
    check("three seeks in a row: the last one counts", await until(() => !v.seeking) && near(v.currentTime, 2), info(v));
    check("and plays", await until(() => v.currentTime > 2.3) && v.currentTime < 3.5, info(v));
    v.pause(); v.currentTime = 0.5; await on(v, "seeked"); await sleep(400);
    check("seek while paused", near(v.currentTime, 0.5) && v.paused, info(v));
    v.volume = 0.7; v.muted = true; await sleep(200); v.muted = false;
    await v.play(); await until(() => v.currentTime > 0.7);
    const w = video(); w.muted = true; w.src = file; await w.play().catch(() => {});
    check("a second video plays in software", await until(() => w.currentTime > 0.4, 12000), info(w)); w.remove(); w.src = "";
    await v.play(); v.currentTime = 4.8;
    check("ends", await on(v, "ended") && near(v.currentTime, v.duration, 0.25), info(v));
    await v.play(); check("plays again from the start", await until(() => v.currentTime > 0.3 && v.currentTime < 2), info(v));
    v.loop = true; v.currentTime = 4.9; await on(v, "seeked");
    check("loops", await until(() => v.currentTime > 0.2 && v.currentTime < 3), info(v));
    v.pause(); v.removeAttribute("src"); v.load(); v.remove();

    const type = 'video/mp4; codecs="avc1.4d4015,mp4a.40.2"', m = new MediaSource(), s = video();
    check("H.264 is offered to pages", MediaSource.isTypeSupported(type));
    s.src = URL.createObjectURL(m); await on(m, "sourceopen");
    const b = m.addSourceBuffer(type), add = async f => { const d = await get("mediasource/test/bipbop/" + f); b.appendBuffer(d); await on(b, "updateend"); };
    await add("bipbopinit.mp4"); for (const i of [1, 2, 3]) await add(`bipbop${i}.m4s`);
    await s.play(); check("stream plays", await until(() => s.currentTime > 0.5), info(s));
    check("no more data: waits", await until(() => s.events.includes("waiting")), info(s));
    const end = b.buffered.end(0), at = s.currentTime; await sleep(600);
    check("stands still meanwhile", near(s.currentTime, at, 0.3) && s.currentTime <= end, [s.currentTime, at, end]);
    for (const i of [4, 5, 6, 7, 8]) await add(`bipbop${i}.m4s`);
    check("goes on with new data", await until(() => s.currentTime > end + 0.3), info(s));
    s.currentTime = 0.4; check("stream: seek back", await on(s, "seeked") && near(s.currentTime, 0.4), info(s));
    check("stream: plays after it", await until(() => s.currentTime > 0.8), info(s));
    const far = b.buffered.end(0) + 0.5; s.currentTime = far; await sleep(400);
    check("seek to a place without data: waits", s.seeking, info(s));
    for (const i of [9, 10, 11, 12, 13]) await add(`bipbop${i}.m4s`);
    check("arrives once it is there", await until(() => !s.seeking) && near(s.currentTime, far, 0.3), info(s));
    check("and plays from there", await until(() => s.currentTime > far + 0.3), info(s));
    m.endOfStream(); check("stream ends", await until(() => s.ended, 12000), info(s));
  } else {
    await v.pause(); v.currentTime = 3; check("seek", await until(() => !v.seeking) && near(v.currentTime, 3), info(v));
    await v.play(); check("plays on", await runs(v), info(v));
  }
} catch (e) { check("the test runs", false, e + " " + e.stack); }
return checks;
"""


def run(mode, tmp, http_port):
    out = []

    def check(name, ok, info=""):
        out.append(bool(ok))
        print(f"{'ok  ' if ok else 'FAIL'} {mode}: {name}{'' if ok else f'   {info}'}", flush=True)

    player = vp.Player(tmp, {"gone": "noload"}.get(mode, mode) if mode in ("refuse", "gone", "breaks") else "ok")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = f"{player.dir}/firefox.log"
    env = dict(os.environ, FXW_PROFILE=f"{player.dir}/profile", FXW_MARIONETTE_PORT=str(port), WEBFOX_VIDEO_SOCKET=player.path,
               MOZ_DISABLE_CONTENT_SANDBOX="1", MOZ_LOG="WebOSPlayer:4,MediaDecoder:3")   # the TV's app has no sandbox either
    os.mkdir(env["FXW_PROFILE"])
    with open(f"{env['FXW_PROFILE']}/prefs.js", "w") as f:   # run-desktop.sh writes user.js
        f.write(f'user_pref("media.webos.hwvideo.enabled", {"false" if mode == "off" else "true"});\n'
                f'user_pref("media.ffmpeg.system-video.enabled", {"false" if mode in ("two", "size", "breaks", "gone") else "true"});\n'
                f'user_pref("media.webos.hwvideo.only-h264-sites", "{"127.0.0.1" if mode in ("two", "gone") else ""}");\n'
                'user_pref("media.autoplay.default", 0);\nuser_pref("media.autoplay.blocking_policy", 0);\n')
    with open(log, "w") as f:
        fx = subprocess.Popen([f"{ROOT}/tools/run-desktop.sh", "--headless", "about:blank"], env=env, stdout=f, stderr=f,
                              start_new_session=True)

    def up():
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return True
        except OSError:
            return False
    try:
        player.wait(up, 40)
        m = fxq.Marionette(port=port)
        m.cmd("WebDriver:SetTimeouts", {"script": 110000, "pageLoad": 20000})
        m.cmd("Marionette:SetContext", {"value": "content"})
        m.cmd("WebDriver:Navigate", {"url": f"http://127.0.0.1:{http_port}/test/"})
        m.cmd("WebDriver:ExecuteScript", {"script": "document.head.innerHTML = '<base href=\"/\">'; document.body.textContent = '';", "args": []})
        js = "const done = arguments[arguments.length - 1]; (async () => {" + JS.replace("@MODE@", mode) + "})().then(done);"
        for c in m.js(js, "content", asynchronous=True):
            check(c["name"], c["ok"], c["info"])
        m.cmd("WebDriver:Navigate", {"url": "about:blank"})
        text = player.text()
        if mode == "off":
            check("the player was not asked", "mock" not in text and "video" not in text, text)
        elif mode == "refuse":
            check("the player was asked, and refused", "mock load" in text and "refuses" in text, text)
        elif mode == "two":
            check("each video took the decoder when it was played", 8 <= text.count("mock load") <= 11, text.count("mock load"))
        elif mode == "size":
            check("the player was told", "now 640x480" in text, text[-1500:])
        elif mode == "breaks":
            check("the player was started again, once", text.count("mock load") == 2, text[-1500:])
        elif mode == "gone":
            check("the launcher gave up", text.count("mock load") == 2 and "no more hardware video" in text, text[-1500:])
        else:
            check("it was the TV's player", text.count("mock load") >= 2 and "mock play" in text, text[-1500:])
            check("volume arrives", all(f"mock volume {v}\n" in text for v in (30, 70, 0)), text[-1500:])
            check("the player is given back", player.wait(lambda: player.text().count("mock unload") == player.text().count("mock load")),
                  player.text()[-1500:])
        check("calls are valid", "VIOLATION" not in text, text[-1500:])
        with open(log) as f:
            t = f.read()
        if mode == "ok":   # only the stream whose data stops may run dry, not every start and seek
            check("starts and seeks without a stutter", t.count("out of samples") <= 2, t.count("out of samples"))
        check("no crash", "Assertion" not in t and "Exiting due to channel error" not in t and fx.poll() is None, t[-1500:])
    except Exception as e:  # a broken browser must not hide the others
        check("runs", False, f"{type(e).__name__}: {e}")
    finally:
        os.killpg(fx.pid, signal.SIGTERM)
        try:
            fx.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(fx.pid, signal.SIGKILL)
        player.stop()
        if os.environ.get("KEEP_LOGS"):
            for name, path in (("firefox", log), ("player", player.log)):
                with open(path) as f, open(f"{os.environ['KEEP_LOGS']}/{mode}-{name}.log", "w") as g:
                    g.write(f.read())
    return out


class Files(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    modes = sys.argv[1:] or ["ok", "two", "size", "breaks", "gone", "refuse", "off"]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Files, directory=MEDIA))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    t = time.time()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        vp.build(tmp)
        with ThreadPoolExecutor(3) as ex:
            results = [r for part in ex.map(lambda m: run(m, tmp, srv.server_port), modes) for r in part]
    print(f"hwvideo: {sum(results)}/{len(results)} checks passed in {time.time() - t:.0f} s")
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
