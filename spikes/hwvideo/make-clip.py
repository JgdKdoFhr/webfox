#!/usr/bin/env python3
"""Makes the spike's test clip: 1080p30 H.264 (High, B-frames, closed 1 s GOPs), as Annex B access units with timestamps.

Usage: make-clip.py OUT.hwv [seconds]     (needs the Python packages av and numpy)
File: "HWV1", u32 count, count x (u32 size, i32 pts_ms, u32 keyframe), then the access units in decoding order.
Picture: white 8 px edge and four coloured corners (is anything cut off or moved?), a bar moving 8 px per frame (does it
judder?), a seconds counter, and a white square for the first 100 ms of every second (the program beeps then).
SPDX-License-Identifier: MPL-2.0
"""
import struct
import sys
from fractions import Fraction

import av
import numpy as np

W, H, FPS = 1920, 1080, 30
SEG = {0: "abcdef", 1: "bc", 2: "abged", 3: "abgcd", 4: "fgbc", 5: "afgcd", 6: "afgedc", 7: "abc", 8: "abcdefg", 9: "abcdfg"}
BOX = {"a": (0, 0, 100, 16), "b": (84, 0, 16, 100), "c": (84, 84, 16, 100), "d": (0, 168, 100, 16),
       "e": (0, 84, 16, 100), "f": (0, 0, 16, 100), "g": (0, 84, 100, 16)}


def background():
    y = np.linspace(0, 1, H)[:, None]
    img = np.zeros((H, W, 3), np.uint8)
    img[..., 0], img[..., 1], img[..., 2] = 11 + 40 * y, 22 + 5 * y, 34 + 60 * y
    rng = np.random.default_rng(7)
    for sy, sx in zip(rng.integers(20, H - 20, 250), rng.integers(20, W - 20, 250)):
        img[sy:sy + 2, sx:sx + 2] = 220
    img[:8], img[-8:], img[:, :8], img[:, -8:] = 255, 255, 255, 255
    for (cy, cx), c in {(8, 8): (230, 40, 40), (8, W - 108): (40, 200, 60), (H - 108, 8): (60, 90, 240),
                        (H - 108, W - 108): (240, 210, 40)}.items():
        img[cy:cy + 100, cx:cx + 100] = c
    return img


def main():
    out, seconds = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 30
    base, units = background(), []
    ctx = av.CodecContext.create("libx264", "w")
    ctx.width, ctx.height, ctx.pix_fmt = W, H, "yuv420p"
    ctx.time_base, ctx.framerate = Fraction(1, FPS), Fraction(FPS)
    ctx.options = {"preset": "veryfast", "crf": "20", "profile": "high", "level": "4.1",
                   "x264-params": f"keyint={FPS}:min-keyint={FPS}:scenecut=0:bframes=2:open-gop=0:aud=1:"
                                  "repeat-headers=1:annexb=1:colorprim=bt709:transfer=bt709:colormatrix=bt709"}

    def take(packets):
        for p in packets:
            units.append((bytes(p), round(p.pts * 1000 / FPS), int(p.is_keyframe)))

    for n in range(seconds * FPS):
        img = base.copy()
        x = n * 8 % (W - 16 - 24) + 8
        img[300:360, x:x + 24] = (0, 220, 255)
        for i, digit in enumerate(f"{n // FPS:02d}"):
            for s in SEG[int(digit)]:
                bx, by, bw, bh = BOX[s]
                img[480 + by:480 + by + bh, 840 + i * 130 + bx:840 + i * 130 + bx + bw] = 255
        if n % FPS < 3:
            img[760:960, 860:1060] = 255
        frame = av.VideoFrame.from_ndarray(img, format="rgb24").reformat(format="yuv420p", dst_colorspace="ITU709")
        frame.pts, frame.time_base = n, ctx.time_base
        take(ctx.encode(frame))
    take(ctx.encode(None))
    for data, _, _ in units:
        assert data[:5] in (b"\0\0\0\1\x09",) or data[:4] == b"\0\0\1\x09", data[:8].hex()
    with open(out, "wb") as f:
        f.write(b"HWV1" + struct.pack("<I", len(units)))
        for data, pts, key in units:
            f.write(struct.pack("<IiI", len(data), pts, key))
        for data, _, _ in units:
            f.write(data)
    print(f"{out}: {len(units)} access units, {sum(len(u[0]) for u in units) / 1e6:.1f} MB")


main()
