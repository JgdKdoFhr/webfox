#!/usr/bin/env python3
"""Test the launcher's hardware video player (webos/launcher/videoplayer.c, #57) against a fake LG player.

    tools/videoplayer-test.py          compiled for this computer; needs gcc and g++ (CI)
    tools/videoplayer-test.py --arm    compiled for the TV, in qemu: also checks the calls against the ARM ABI.
                                       Needs the webOS toolchain and the TV's C library (tools/fetch-tvroot.sh)

Plays Firefox's part on the socket. What only a TV shows: LG's real player and the picture (spikes/hwvideo).
Exit code 1 if a check failed.
"""
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = f"{ROOT}/webos/launcher"
ARM = "--arm" in sys.argv
OPEN, VIDEO, AUDIO, PLAY, PAUSE, SEEK, VOLUME, EOS, LEVEL, SIZE = range(1, 11)
ACCEPTED, READY, POSITION, SEEKED, ENDED, FAILED, LOST, BUSY = range(100, 108)
IDLE, MUTED, AUDIBLE = range(3)
MAIN = """
#include "videoplayer.h"
#include <unistd.h>
int main(int c, char **v) { (void)c; if (videoplayer_start("io.test.app", v[1]) < 0) return 3; for (;;) pause(); }
"""
results = []


def check(case, name, ok, info=""):
    results.append(bool(ok))
    print(f"{'ok  ' if ok else 'FAIL'} {case}: {name}{'' if ok else f'   {info}'}", flush=True)


class Player:
    """The launcher part with one behaviour of the fake player"""

    def __init__(self, tmp, mode):
        self.dir = tempfile.mkdtemp(dir=tmp)
        self.path, self.log = f"{self.dir}/s", f"{self.dir}/log"
        env = dict(os.environ, MOCK=mode, MOCK_MARK=f"{self.dir}/mark")
        cmd = [f"{tmp}/t", self.path]
        if ARM:
            cmd = [f"{ROOT}/.tools/bin/qemu-arm", "-L", f"{ROOT}/.tools/tvroot", "-E", f"LD_LIBRARY_PATH={tmp}", *cmd]
        elif mode != "nolib":
            env["LD_LIBRARY_PATH"] = tmp
        with open(self.log, "w") as f:
            self.p = subprocess.Popen(cmd, env=env, stderr=f)
        self.wait(lambda: os.path.exists(self.path))

    @staticmethod
    def wait(cond, s=10):
        end = time.time() + s
        while time.time() < end and not cond():
            time.sleep(0.02)
        return cond()

    def text(self):
        with open(self.log) as f:
            return f.read()

    def place(self, *rect):
        """Firefox's main process: where the picture goes"""
        with open(f"{self.path}.place", "r+b") as f:
            f.write(struct.pack("=4i", *rect))

    def stop(self):
        self.p.send_signal(signal.SIGKILL)
        self.p.wait()


class Video:
    """Firefox's side of one connection"""

    def __init__(self, player, start=0, rate=48000, channels=2, size=(1920, 1080), level=AUDIBLE, take=True):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(player.path)
        self.got, self.pos, self.buf = [], [], b""
        self.send(OPEN, struct.pack("=7I", *size, 30000, rate, channels, level, take), start)

    def send(self, kind, data=b"", t=0):
        try:
            self.s.sendall(struct.pack("=IIq", kind, len(data), t) + data)
        except BrokenPipeError:
            pass

    def samples(self, start, seconds, sound=True):
        for i in range(int(seconds * 30)):
            t = start + i * 1000000 // 30
            self.send(VIDEO, b"\0\0\0\1" + bytes([0x65 if i == 0 else 0x41]) * 3000, t)
            if sound:
                self.send(AUDIO, bytes(6400), t)

    def until(self, kind, s=10):
        """reads answers until one of this kind; None when time is up or the connection ends"""
        end = time.time() + s
        while time.time() < end:
            while len(self.buf) >= 16:
                k, n, t = struct.unpack("=IIq", self.buf[:16])
                if len(self.buf) < 16 + n:
                    break
                text, self.buf = self.buf[16:16 + n].decode(), self.buf[16 + n:]
                self.got.append((k, t, text))
                if k == POSITION:
                    self.pos.append(t)
                if k == kind:
                    return t, text
            if select.select([self.s], [], [], 0.05)[0]:
                d = self.s.recv(65536)
                if not d:
                    return None
                self.buf += d
        return None

    def play_for(self, s):
        self.until(-1, s)


def case_play(pl, c):
    v = Video(pl, start=5_000_000)
    v.samples(5_000_000, 3)
    check(c, "gets ready", v.until(READY))
    v.play_for(0.5)
    check(c, "stands still until PLAY", not v.pos, v.pos)
    v.send(PLAY)
    pl.place(100, 50, 960, 540)
    v.send(VOLUME, struct.pack("=I", 30))
    v.play_for(1.3)
    check(c, "positions are media times and go up", v.pos and 5_000_000 <= v.pos[0] < v.pos[-1] < 6_500_000, v.pos)
    v.send(PAUSE)
    v.play_for(0.3)
    n = len(v.pos)
    v.play_for(0.6)
    check(c, "pause holds", len(v.pos) == n, v.pos)
    v.send(SEEK, t=60_000_000)
    v.samples(60_000_000, 2)
    check(c, "seek is answered", v.until(SEEKED) == (60_000_000, ""))
    v.pos.clear()
    v.send(PLAY)
    v.play_for(1)
    check(c, "after the seek: only positions of the new place", v.pos and all(60_000_000 <= p < 62_000_000 for p in v.pos), v.pos)
    v.send(EOS)
    end = v.until(ENDED, 4)
    check(c, "the end is reported, once the last picture was shown", end and v.pos[-1] > 61_500_000, (end, v.pos[-3:]))
    for i in range(60):   # a page that scrolls
        pl.place(0, i, 640, 360)
        time.sleep(0.005)
    v.play_for(0.5)
    for rect in (-320, -180, 640, 360), (1600, 900, 640, 360), (2000, 0, 640, 360), (0, -355, 640, 360), (5, 5, 0, 0):
        pl.place(*rect)
        v.play_for(0.3)
    pl.place(-320, -180, 640, 360)
    v.send(SIZE, struct.pack("=2I", 640, 360))
    v.play_for(0.4)
    v.s.close()
    check(c, "session ends", pl.wait(lambda: "video ended" in pl.text()))
    log = pl.text()
    places = [line for line in log.splitlines() if line.startswith("mock place")]
    check(c, "volume reaches the player", "mock volume 30" in log)
    check(c, "scrolling: few places, the last one counts", len(places) < 14 and places[-1] == "mock place 0,59 640x360", places)
    v_sizes = log.count('now 640x360')
    check(c, "the new size of the video is used", v_sizes == 1, v_sizes)
    parts = [line for line in log.splitlines() if line.startswith("mock part")]
    check(c, "partly off the screen: that part of the video; outside: nothing",
          parts == ["mock part 960,540 960x540 at 0,0 320x180", "mock part 0,0 960x540 at 1600,900 320x180",
                    "mock part 960,540 960x540 at 0,0 320x180", "mock part 320,180 320x180 at 0,0 320x180"], parts)
    check(c, "player unloaded", "mock unload" in log)
    w = Video(pl)
    w.samples(0, 1)
    check(c, "the next video plays", w.until(READY))


def case_silent(pl, c):
    v = Video(pl, rate=0, channels=0)
    v.samples(0, 2, sound=False)
    v.send(PLAY)
    v.until(READY)
    v.play_for(1)
    check(c, "video without sound runs", v.pos and v.pos[-1] > 500_000, v.pos)


def case_exact_seek(pl, c):
    """a seek starts at a keyframe, here 5 s before its target: that must not take 5 s, or show times before the target"""
    for sound in True, False:
        v = Video(pl) if sound else Video(pl, rate=0, channels=0)
        v.send(SEEK, struct.pack("=q", 65_000_000), t=60_000_000)
        v.send(PLAY)
        for i in range(210):
            v.send(VIDEO, b"\0\0\0\1" + bytes([0x65 if i == 0 else 0x41]) * 3000, 60_000_000 + i * 1000000 // 30)
            if sound and i >= 150:
                v.send(AUDIO, bytes(6400), 60_000_000 + i * 1000000 // 30)
        v.until(READY)
        v.play_for(1.5)
        kind = "with" if sound else "without"
        check(c, f"{kind} sound: no time before the target", v.pos and min(v.pos) >= 65_000_000, v.pos)
        check(c, f"{kind} sound: runs on soon", v.pos and 65_500_000 < v.pos[-1] < 66_500_000, v.pos)
        v.s.close()
        time.sleep(0.3)


def case_early_seek(pl, c):
    v = Video(pl)
    v.send(SEEK, t=30_000_000)
    v.send(PLAY)
    v.samples(30_000_000, 2)
    v.until(READY)
    v.play_for(0.8)
    check(c, "seek before the first sample", v.pos and 30_000_000 <= v.pos[0] < 31_000_000, v.pos)
    v.send(SEEK, t=90_000_000)
    v.send(SEEK, t=10_000_000)
    v.samples(10_000_000, 2)
    check(c, "each seek gets its answer", v.until(SEEKED) and v.until(SEEKED) == (10_000_000, ""))
    v.pos.clear()
    v.play_for(0.8)
    check(c, "two seeks in a row: the last one counts", v.pos and 10_000_000 <= v.pos[0] < 11_000_000, v.pos)


def case_two(pl, c):
    a = Video(pl, level=MUTED)
    a.samples(0, 2)
    a.send(PLAY)
    check(c, "the first one is accepted", a.until(ACCEPTED))
    a.until(READY)
    a.send(LEVEL, struct.pack("=I", AUDIBLE))
    a.play_for(0.2)
    t = time.time()
    check(c, "a muted video does not take the decoder from one with sound", Video(pl, level=MUTED).until(BUSY, 3), time.time() - t)
    check(c, "nor does one that asks again", Video(pl, take=False).until(BUSY, 3))
    a.pos.clear()
    a.play_for(0.5)
    a.samples(2_000_000, 1)
    a.play_for(0.5)
    check(c, "the first one plays on", a.pos, a.pos)
    b = Video(pl)
    b.samples(0, 1)
    check(c, "a video with sound takes it", b.until(ACCEPTED, 8) and b.until(READY))
    check(c, "the first one is told", a.until(LOST, 1), a.got[-3:])
    check(c, "and given no other reason", not any(k == FAILED for k, _, _ in a.got), a.got[-3:])
    b.send(LEVEL, struct.pack("=I", IDLE))
    b.play_for(0.2)
    d = Video(pl, level=MUTED, take=False)
    d.samples(0, 1)
    check(c, "a paused video gives it to anyone", d.until(READY) and b.until(LOST, 1))


def case_gone(pl, c):
    """LG's player never works: the socket goes, so Firefox stops offering H.264"""
    for i in range(2):
        check(c, f"still offered, try {i + 1}", os.path.exists(pl.path))
        v = Video(pl)
        v.samples(0, 1)
        v.until(FAILED, 20)
        v.s.close()
        time.sleep(0.5)
    check(c, "no longer offered", pl.wait(lambda: not os.path.exists(pl.path), 3))


def case_hang(pl, c):
    v = Video(pl)
    v.samples(0, 1)
    v.until(READY)
    v.s.close()
    time.sleep(3)
    t = time.time()
    w = Video(pl)
    w.samples(0, 1)
    check(c, "a session that hangs is ended, the next video plays", w.until(READY, 8), time.time() - t)


def failing(words):
    def case(pl, c):
        v = Video(pl)
        v.samples(0, 2)
        f = v.until(FAILED, 20)
        check(c, "reported", f and words in f[1], f)
    return case


def case_busy(pl, c):
    v = Video(pl)
    v.samples(0, 1)
    check(c, "decoder not free at first: tries again", v.until(READY) and "trying again" in pl.text())


def case_refused(pl, c):
    f = Video(pl, size=(3840, 2160)).until(FAILED)
    check(c, "4K is refused", f and "1920" in f[1], f)
    f = Video(pl, size=(1080, 1920))
    f.samples(0, 1)
    check(c, "an upright video is accepted", f.until(ACCEPTED))
    f.s.close()
    s = socket.socket(socket.AF_UNIX)
    s.connect(pl.path)
    s.sendall(b"GET / HTTP/1.1\r\n\r\n")
    s.settimeout(5)
    check(c, "something else than Firefox: closed", s.recv(10) == b"")
    check(c, "still there", pl.p.poll() is None and Video(pl, size=(0, 0)).until(FAILED))


CASES = [("ok", case_play), ("ok", case_silent), ("ok", case_early_seek), ("ok", case_exact_seek), ("ok", case_two), ("hang", case_hang),
         ("noload", failing("refused to load")), ("noready", failing("did not get ready")), ("refuse", failing("refuses the video")),
         ("error", failing("mock error")), ("noload", case_gone), ("busy", case_busy), ("ok", case_refused)]
if not ARM:
    CASES.append(("nolib", failing("does not have the player")))


def build(tmp):
    """compiles the launcher part and the fake player into `tmp` (also for tools/hwvideo-test.py)"""
    with open(f"{tmp}/main.c", "w") as f:
        f.write(MAIN)
    pre = f"{ROOT}/toolchain/arm-webos-linux-gnueabi_sdk-buildroot/bin/arm-webos-linux-gnueabi-" if ARM else ""
    subprocess.run([f"{pre}gcc", "-std=gnu11", "-g", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-format-truncation", f"-I{SRC}",
                    "-o", f"{tmp}/t", f"{tmp}/main.c", f"{SRC}/videoplayer.c", "-lpthread", "-ldl"], check=True)
    subprocess.run([f"{pre}g++", "-g", "-O1", "-Wall", "-fPIC", "-shared", *(["-static-libstdc++"] if ARM else []),
                    "-o", f"{tmp}/libplayerAPIs.so.1", f"{ROOT}/tools/mock-lg-player.cpp", "-lpthread"], check=True)
    os.symlink("libplayerAPIs.so.1", f"{tmp}/libAcbAPI.so.1")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)

        def run(case):
            mode, fn = case
            name = fn.__name__.replace("case_", "") if fn.__name__ != "case" else mode
            pl = Player(tmp, mode)
            try:
                fn(pl, name)
                check(name, "calls are valid", "VIOLATION" not in pl.text(), pl.text()[-600:])
            except Exception as e:  # a broken case must not hide the others
                check(name, "runs", False, f"{type(e).__name__}: {e}\n{pl.text()[-1500:]}")
            finally:
                pl.stop()
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(run, CASES))
    print(f"videoplayer{' (arm)' if ARM else ''}: {sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
