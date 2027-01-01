/* Hardware video (#47, #57): the protocol between Firefox and the launcher's player.
 *
 * A Unix stream socket (path: environment variable WEBFOX_VIDEO_SOCKET), one connection per video. Every message is a
 * struct wv_msg, followed by `size` bytes. Same machine, same program version: native byte order, no versioning.
 * Times are media times in microseconds.
 *
 * SPDX-License-Identifier: MPL-2.0
 */
#ifndef WEBFOX_VIDEOPLAYER_H
#define WEBFOX_VIDEOPLAYER_H
#include <stdint.h>
#include <sys/types.h>

struct wv_msg {
  uint32_t type, size;
  int64_t time_us;
};

/* Firefox -> player */
enum {
  WV_OPEN = 1, /* struct wv_open; time_us: where playback starts. First message, once */
  WV_VIDEO,    /* one H.264 access unit, Annex B, in decoding order */
  WV_AUDIO,    /* S16LE interleaved PCM */
  WV_PLAY,
  WV_PAUSE,
  WV_SEEK,     /* time_us: drop what is buffered; the next samples start at this time */
  WV_VOLUME,   /* uint32_t, 0..100 */
  WV_EOS,      /* no more samples until a WV_SEEK */
};
struct wv_open {
  uint32_t width, height, fps_milli; /* fps_milli 0: unknown */
  uint32_t rate, channels;           /* of the PCM; rate 0: a video without sound */
};
/* Where the picture goes, in window pixels (1920x1080). Firefox's main process knows that, for each frame it draws. It
 * writes the newest place into the file `<socket>.place`; the player reads it from there. Parts
 * of it may be off the screen. */
struct wv_rect {
  int32_t x, y, w, h;
};

/* player -> Firefox */
enum {
  WV_READY = 101, /* loaded; the picture comes with WV_PLAY */
  WV_POSITION,    /* time_us */
  WV_SEEKED,      /* answers WV_SEEK; positions after it belong to the new place */
  WV_ENDED,       /* everything up to WV_EOS was shown */
  WV_FAILED,      /* text: why. The player is gone, play this video in software */
};

#define WV_MAX_MESSAGE (8u << 20)  /* one sample */
#define WV_MAX_QUEUED (24u << 20)  /* not yet taken by LG's player; Firefox should stay about 1-2 s ahead */

/* Starts the process that waits for videos on `socket_path`. Call it in the launcher, before any threads exist.
 * Returns its pid, or -1. It ends with this process. */
pid_t videoplayer_start(const char *appid, const char *socket_path);

#endif
