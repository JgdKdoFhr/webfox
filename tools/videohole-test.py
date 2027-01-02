#!/usr/bin/env python3
"""Test the hole that shows hardware video below the window (#59), without a TV.

    /usr/bin/python3 tools/videohole-test.py [folder for the screenshots]      (needs Pillow: python3-pil)

Runs the desktop build (build/obj-desktop) in a small desktop of its own (Weston, .tools/weston) with a magenta background,
the launcher's player and the fake LG player. Where the hole is, magenta has to show: that covers the transparent pixels
and the window's opaque region. The place the player gets has to be where the hole is. What only a TV shows: the picture.
Exit code 1 if a check failed.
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = f"{ROOT}/.tools/weston"
LIB = f"{W}/usr/lib/x86_64-linux-gnu"
G = f"{ROOT}/.tools/gtkroot"
MAGENTA = (255, 0, 255)


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), f"{ROOT}/tools/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fxq, hw = load("fxq"), load("hwvideo-test")
vp = hw.vp
results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f'   {info}'}", flush=True)


class Desktop:
    """Weston without a screen: magenta, and the browser's window over all of it"""

    def __init__(self, tmp):
        self.dir = f"{tmp}/weston"
        os.mkdir(self.dir, 0o700)
        with open(f"{self.dir}/weston.ini", "w") as f:
            f.write("[core]\nshell=kiosk-shell.so\nidle-time=0\nrequire-input=false\n[shell]\nbackground-color=0xffff00ff\n")
        modules = {"headless-backend.so": f"{LIB}/libweston-14/headless-backend.so", "kiosk-shell.so": f"{LIB}/weston/kiosk-shell.so",
                   "weston-screenshooter": f"{W}/usr/bin/weston-screenshooter", "weston-keyboard": "/bin/true"}
        self.env = dict(os.environ, XDG_RUNTIME_DIR=self.dir, WAYLAND_DISPLAY="wayland-t", XKB_CONFIG_ROOT=f"{G}/usr/share/X11/xkb",
                        WESTON_MODULE_MAP=";".join(f"{a}={b}" for a, b in modules.items()),
                        LD_LIBRARY_PATH=f"{LIB}:{LIB}/weston:{G}/usr/lib/x86_64-linux-gnu:{G}/lib/x86_64-linux-gnu")
        with open(f"{self.dir}/log", "w") as f:
            self.p = subprocess.Popen([f"{W}/usr/bin/weston", "--backend=headless-backend.so", "--renderer=pixman", "--width=1920",
                                       "--height=1080", "--socket=wayland-t", f"--config={self.dir}/weston.ini", "--debug"],
                                      env=self.env, stdout=f, stderr=f)
        vp.Player.wait(lambda: os.path.exists(f"{self.dir}/wayland-t"))

    def shot(self, save=None):
        from PIL import Image
        d = tempfile.mkdtemp(dir=self.dir)
        subprocess.run([f"{W}/usr/bin/weston-screenshooter"], cwd=d, env=self.env, check=True, capture_output=True, timeout=20)
        im = Image.open(f"{d}/{os.listdir(d)[0]}").convert("RGB")
        if save:
            im.save(save)
        return im

    def stop(self):
        self.p.terminate()
        self.p.wait(10)


def hole(im):
    """bounding box (x, y, w, h) of the magenta pixels, or None"""
    r, g, b = im.split()
    from PIL import ImageChops
    mask = ImageChops.darker(ImageChops.darker(r.point(lambda v: 255 * (v > 250)), b.point(lambda v: 255 * (v > 250))),
                             g.point(lambda v: 255 * (v < 5)))
    box = mask.getbbox()
    return box and (box[0], box[1], box[2] - box[0], box[3] - box[1])


PAGE = """
document.head.innerHTML = '<base href="/">';
document.body.style.cssText = "margin:0;height:3000px;background:#0000ff";
document.body.innerHTML = `<div id=box style="position:absolute;left:200px;top:150px;width:840px;height:480px;background:#000">
  <video muted loop style="width:100%;height:100%"></video>
  <div style="position:absolute;left:60px;right:0;bottom:0;height:60px;background:rgba(0,128,0,.5)"></div>
  <div style="position:absolute;left:0;top:0;width:60px;height:60px;background:#00ff00"></div></div>`;
"""
# where the page starts, in window pixels
RECT = """
const win = Services.wm.getMostRecentWindow("navigator:browser"), b = win.gBrowser.selectedBrowser.getBoundingClientRect();
return [Math.round(b.x * win.devicePixelRatio), Math.round(b.y * win.devicePixelRatio)];
"""


def test(tmp, keep):
    desktop = Desktop(tmp)
    player = vp.Player(tmp, "ok")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(hw.Files, directory=hw.MEDIA))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    profile, log = f"{player.dir}/profile", f"{player.dir}/firefox.log"
    os.mkdir(profile)
    prefs = {"media.webos.hwvideo.enabled": "true", "media.autoplay.default": "0", "media.autoplay.blocking_policy": "0",
             "gfx.webrender.software": "true", "full-screen-api.allow-trusted-requests-only": "false",
             "full-screen-api.warning.timeout": "0", "full-screen-api.transition-duration.enter": '"0 0"',
             "full-screen-api.transition-duration.leave": '"0 0"'}
    with open(f"{profile}/prefs.js", "w") as f:
        f.writelines(f'user_pref("{k}", {v});\n' for k, v in prefs.items())
    # Here Firefox draws on a second surface, over GTK's black window; on a TV there is only one (patch 0002). So GTK's
    # window gets transparent: its background, and no opaque region (Firefox sets that on both, the same way).
    shim = f"{player.dir}/shim.so"
    subprocess.run(["gcc", "-shared", "-fPIC", "-x", "c", "-", "-o", shim], check=True, text=True,
                   input="void gdk_window_set_opaque_region(void *w, void *r) { (void)w, (void)r; }\n")
    os.makedirs(f"{player.dir}/gtk-3.0")
    with open(f"{player.dir}/gtk-3.0/gtk.css", "w") as f:
        f.write("window, .background, window decoration { background: transparent; }\n")
    env = dict(os.environ, XDG_CONFIG_HOME=player.dir, LD_PRELOAD=shim, FXW_PROFILE=profile, FXW_MARIONETTE_PORT=str(port), WEBFOX_VIDEO_SOCKET=player.path,
               MOZ_DISABLE_CONTENT_SANDBOX="1", XDG_RUNTIME_DIR=desktop.dir, WAYLAND_DISPLAY="wayland-t", MOZ_LOG="WebOSPlayer:4")
    env.pop("DISPLAY", None)
    with open(log, "w") as f:
        fx = subprocess.Popen([f"{ROOT}/tools/run-desktop.sh", "about:blank"], env=env, stdout=f, stderr=f, start_new_session=True)

    def up():
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return True
        except OSError:
            return False

    def shot(name):
        time.sleep(0.7)
        return desktop.shot(keep and f"{keep}/{name}.png")

    def placed():
        lines = [line for line in player.text().splitlines() if line.startswith("mock place")]
        xy, wh = lines[-1].split()[2:4] if lines else ("0,0", "0x0")
        return (*map(int, xy.split(",")), *map(int, wh.split("x")))
    try:
        player.wait(up, 40)
        m = fxq.Marionette(port=port)
        m.cmd("Marionette:SetContext", {"value": "content"})
        m.cmd("WebDriver:Navigate", {"url": f"http://127.0.0.1:{srv.server_port}/test/"})
        m.js(PAGE, "content")
        ox, oy = m.js(RECT)
        check("before the video: no hole", hole(shot("0-before")) is None)
        play = "const d = arguments[arguments.length - 1], v = document.querySelector('video'); v.src = 'test/gizmo.mp4'; v.play(); " \
               "const t = setInterval(() => { if (v.currentTime > 0.3) { clearInterval(t); d(true); } }, 50); setTimeout(d, 8000, false);"
        check("plays", m.js(play, "content", asynchronous=True))
        im, want = shot("1-page"), (ox + 200, oy + 150, 840, 480)
        check("in the page: the hole is where the video is", hole(im) == want, (hole(im), want))
        check("the player gets the same place", placed() == want, (placed(), want))
        check("a solid control over it is solid", im.getpixel((want[0] + 30, want[1] + 30)) == (0, 255, 0), im.getpixel((want[0] + 30, want[1] + 30)))
        r, g, b = im.getpixel((want[0] + 400, want[1] + 450))
        check("a half-transparent bar lets it through", abs(r - 127) < 4 and abs(g - 64) < 4 and abs(b - 127) < 4, (r, g, b))
        check("the page around it is not transparent", im.getpixel((want[0] - 5, want[1] + 50)) == (0, 0, 255))

        corners = "document.querySelector('#box').style.cssText += ';border-radius:12px;overflow:%s'"
        for how in "hidden", "clip":   # YouTube's player; drawn without a layer of its own, the hole would be black
            m.js(corners % how, "content")
            im = shot(f"1-round-{how}")
            check(f"in round corners ({how}): still a hole", im.getpixel((want[0] + 420, want[1] + 200)) == MAGENTA and placed() == want, hole(im))
        m.js("const b = document.querySelector('#box').style; b.borderRadius = b.overflow = ''; "
             "document.querySelector('#box').insertAdjacentHTML('beforeend', '<div id=blur style=\"position:absolute;right:20px;top:20px;width:90px;height:50px;backdrop-filter:blur(8px)\"></div>')", "content")
        im = shot("1-blur")
        check("with a button that blurs what is behind it: still a hole", im.getpixel((want[0] + 420, want[1] + 200)) == MAGENTA, hole(im))
        m.js("document.querySelector('#blur').remove()", "content")

        other = "const d = arguments[arguments.length - 1], v = document.body.appendChild(document.createElement('video')); v.id = 'other'; " \
                "v.style.cssText = 'position:absolute;left:1200px;top:150px;width:560px;height:320px'; v.onloadeddata = () => d(true); " \
                "v.src = 'test/gizmo.mp4'; setTimeout(d, 8000, false);"
        check("a second video loads", m.js(other, "content", asynchronous=True))
        im = shot("1-two")
        check("not played yet, it is black and no second hole", hole(im) == want == placed() and im.getpixel((ox + 1480, oy + 310)) == (0, 0, 0),
              (hole(im), placed(), im.getpixel((ox + 1480, oy + 310))))
        m.js("document.querySelector('#other').remove()", "content")

        m.js("scrollTo(0, 100)", "content")
        im, want = shot("2-scrolled"), (ox + 200, oy + 50, 840, 480)
        check("scrolled: hole and place follow", hole(im) == want == placed(), (hole(im), placed(), want))

        m.js("scrollTo(0, 250)", "content")
        shot("2-partly")
        part = [line for line in player.text().splitlines() if line.startswith("mock part")]
        check("scrolled partly off the screen: under the toolbar, all of it still fits", not part and placed() == (ox + 200, oy - 100, 840, 480), (part, placed()))
        m.js("const b = document.querySelector('#box').style; b.left = '-210px'; scrollTo(0, 0)", "content")
        im = shot("2-left")   # the bar covers the lowest 60 pixels
        part = [line for line in player.text().splitlines() if line.startswith("mock part")]
        check("a quarter off the left edge: the rest of the video", part and part[-1] == f"mock part 140,0 420x320 at 0,{oy + 150} 630x480"
              and hole(im) == (0, oy + 150, 630, 420), (part, hole(im)))
        m.js("document.querySelector('#box').style.left = '200px'", "content")

        full = "const d = arguments[arguments.length - 1]; document.querySelector('%s').requestFullscreen().then(() => d('ok'), e => d(String(e)));"
        check("full screen with the page's controls", m.js(full % "#box", "content", asynchronous=True) == "ok")
        m.js("const b = document.querySelector('#box'); b.was = b.style.cssText; b.style.cssText = 'background:#000'", "content")
        im, want = shot("3-full"), (15, 0, 1890, 1080)   # 560x320 between two black bars
        check("the hole is the picture without the bars", hole(im) == want == placed(), (hole(im), placed(), want))
        check("the bars are black", im.getpixel((7, 540)) == im.getpixel((1912, 540)) == (0, 0, 0), im.getpixel((7, 540)))
        check("the controls are there", im.getpixel((40, 30)) == (0, 255, 0) and im.getpixel((960, 1050)) != MAGENTA, im.getpixel((40, 30)))
        leave = "const d = arguments[arguments.length - 1]; document.exitFullscreen().then(() => d('ok'), e => d(String(e)));"
        m.js(leave, "content", asynchronous=True)
        check("full screen of the video alone", m.js(full % "video", "content", asynchronous=True) == "ok")
        im = shot("4-full-video")
        check("the same place", hole(im) == want == placed(), (hole(im), placed(), want))
        m.js(leave, "content", asynchronous=True)

        m.js("document.querySelector('video').pause()", "content")
        m.js("const b = document.querySelector('#box'); b.style.cssText = b.was; scrollTo(0, 0)", "content")
        im, want = shot("5-paused"), (ox + 200, oy + 150, 840, 480)
        check("back in the page, paused: still there", hole(im) == want == placed(), (hole(im), placed(), want))
        m.js("document.querySelector('#box').remove()", "content")
        check("without the video the window is solid again", hole(shot("6-after")) is None)
        check("it was the TV's player", "mock load" in player.text() and "VIOLATION" not in player.text(), player.text()[-800:])
        check("no crash", fx.poll() is None)
    except Exception as e:
        check("runs", False, f"{type(e).__name__}: {e}")
    finally:
        os.killpg(fx.pid, signal.SIGTERM)
        try:
            fx.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(fx.pid, signal.SIGKILL)
        player.stop()
        desktop.stop()
        if keep:
            for name, path in (("firefox", log), ("player", player.log)):
                with open(path) as f, open(f"{keep}/{name}.log", "w") as g:
                    g.write(f.read())


def main():
    keep = sys.argv[1] if len(sys.argv) > 1 else None
    if not os.path.exists(f"{W}/usr/bin/weston"):
        print("no Weston: run tools/setup-desktop-runtime.sh")
        return 1
    if keep:
        os.makedirs(keep, exist_ok=True)
    t = time.time()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        vp.build(tmp)
        test(tmp, keep)
    print(f"videohole: {sum(results)}/{len(results)} checks passed in {time.time() - t:.0f} s")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
