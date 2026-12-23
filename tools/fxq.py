#!/usr/bin/env python3
"""Minimal Marionette client (no dependencies): run JavaScript in a running firefox-webos build.

Start the browser with FXW_MARIONETTE_PORT=2828 tools/run-desktop.sh, then e.g.
    tools/fxq.py gfx            renderer / GPU / WebGL
    tools/fxq.py media          codecs: MediaSource types, smooth/hw at 720p/1080p, about:support codec table
    tools/fxq.py addon <url>    install an extension (xpi URL) through the AddonManager, report errors
    tools/fxq.py js '<code>'    run code in chrome context, prints the returned value
"""
import json
import socket
import sys

PORT = 2828


class Marionette:
    def __init__(self, host="127.0.0.1", port=PORT, capabilities=None):
        self.sock = socket.create_connection((host, port), timeout=120)
        self.buf = b""
        self.msgid = 0
        self._read()  # server greeting
        # Marionette takes the capabilities themselves as parameters (geckodriver unwraps alwaysMatch/firstMatch)
        self.cmd("WebDriver:NewSession", capabilities or {"capabilities": {}})

    def _read(self):
        while b":" not in self.buf:
            self.buf += self.sock.recv(65536)
        n, rest = self.buf.split(b":", 1)
        n = int(n)
        while len(rest) < n:
            rest += self.sock.recv(65536)
        self.buf = rest[n:]
        return json.loads(rest[:n])

    def cmd(self, name, params=None):
        self.msgid += 1
        data = json.dumps([0, self.msgid, name, params or {}]).encode()
        self.sock.sendall(str(len(data)).encode() + b":" + data)
        while True:
            msg = self._read()
            if msg[0] == 1 and msg[1] == self.msgid:
                if msg[2]:
                    raise RuntimeError(f"{name}: {msg[2].get('error')}: {msg[2].get('message')}")
                return msg[3]

    def js(self, script, context="chrome", asynchronous=False):
        self.cmd("Marionette:SetContext", {"value": context})
        name = "WebDriver:ExecuteAsyncScript" if asynchronous else "WebDriver:ExecuteScript"
        return self.cmd(name, {"script": script, "args": [], "scriptTimeout": 110000}).get("value")


GFX = r"""
const gi = Cc["@mozilla.org/gfx/info;1"].getService(Ci.nsIGfxInfo);
const win = Services.wm.getMostRecentWindow("navigator:browser");
const c = win.document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
const gl = c.getContext("webgl2") || c.getContext("webgl");
let webgl = "unavailable";
if (gl) { const e = gl.getExtension("WEBGL_debug_renderer_info");
  webgl = e ? gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER); }
return { compositor: win.windowUtils.layerManagerType, webgl,
         adapter: gi.adapterDescription, driver: gi.adapterDriverVendor + " " + gi.adapterDriverVersion,
         windowProtocol: gi.windowProtocol, testType: gi.testType || "" };
"""

MEDIA = r"""
const r = {};
r.audioBackend = Services.prefs.getStringPref("media.cubeb.backend", "(default)");
r.ffmpegVaapi = Services.prefs.getBoolPref("media.ffmpeg.vaapi.enabled", false);
// about:support's codec table (SW/HW decoding per codec); filled once a decoder module has been created, so run
// this after a page played or probed media (the "page" part below does that)
try {
  const gi = Cc["@mozilla.org/gfx/info;1"].getService(Ci.nsIGfxInfo);
  r.codecSupport = (gi.CodecSupportInfo || "").split("\n").filter(Boolean);
} catch (e) { r.codecSupport = "unavailable: " + e; }
return r;
"""

# what a web page sees: MediaSource types, and MediaCapabilities (supported / smooth / power efficient) at 720p and
# 1080p for the codecs YouTube uses (run in the selected tab: content context)
MEDIA_PAGE = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const types = {
    "H.264 (mp4)": 'video/mp4; codecs="avc1.4d4028"', "VP9 (webm)": 'video/webm; codecs="vp9"',
    "AV1 (mp4)": 'video/mp4; codecs="av01.0.08M.08"', "AAC (mp4)": 'audio/mp4; codecs="mp4a.40.2"',
    "Opus (webm)": 'audio/webm; codecs="opus"' };
  const out = { mse: {}, capabilities: {} };
  for (const [k, v] of Object.entries(types)) out.mse[k] = MediaSource.isTypeSupported(v);
  for (const [k, v] of Object.entries(types)) {
    if (!v.startsWith("video")) continue;
    for (const [w, h, fps] of [[1280, 720, 30], [1920, 1080, 30], [1920, 1080, 60]]) {
      try {
        const i = await navigator.mediaCapabilities.decodingInfo({ type: "media-source",
          video: { contentType: v, width: w, height: h, framerate: fps, bitrate: 5000000 } });
        out.capabilities[`${k} ${h}p${fps}`] =
          (i.supported ? "supported" : "unsupported") + (i.smooth ? ", smooth" : "") + (i.powerEfficient ? ", hw" : "");
      } catch (e) { out.capabilities[`${k} ${h}p${fps}`] = "error " + e; }
    }
  }
  return out;
})().then(done, e => done("ERR " + e));
"""

ADDON = r"""
const [url, done] = [%s, arguments[arguments.length - 1]];
const { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const install = await AddonManager.getInstallForURL(url, { telemetryInfo: { source: "fxq" } });
install.addListener({
  onDownloadFailed: i => done({ state: "download failed", error: i.error }),
  onInstallFailed: i => done({ state: "install failed", error: i.error }),
  onInstallEnded: (i, a) => done({ state: "installed", id: a.id, name: a.name, version: a.version,
                                    signed: a.signedState }),
});
install.install().catch(e => done({ state: "exception", error: String(e) }));
"""


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    m = Marionette()
    what = sys.argv[1]
    if what == "gfx":
        out = m.js(GFX)
    elif what == "media":
        page = m.js(MEDIA_PAGE, context="content", asynchronous=True)
        out = m.js(MEDIA)
        out["page"] = page
    elif what == "addon":
        out = m.js("(async () => {" + ADDON % json.dumps(sys.argv[2]) + "})()", asynchronous=True)
    elif what == "js":
        out = m.js(sys.argv[2])
    else:
        print(__doc__)
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
