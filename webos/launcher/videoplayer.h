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
  WV_SEEK,     /* time_us: drop what is buffered; the next samples start at this time. Optional int64_t: the time to show,
                * if that is later: the video before it is rushed through, and sound has to start there */
  WV_VOLUME,   /* uint32_t, 0..100 */
  WV_EOS,      /* no more samples until a WV_SEEK */
  WV_LEVEL,    /* uint32_t, enum wv_level */
  WV_SIZE,     /* uint32_t width, height: the size of the video changes with the next sample */
};
/* The TV has one decoder. A video that is started takes it from one of the same or a lower level. */
enum wv_level { WV_IDLE, WV_MUTED, WV_AUDIBLE };
struct wv_open {
  uint32_t width, height, fps_milli; /* fps_milli 0: unknown */
  uint32_t rate, channels;           /* of the PCM; rate 0: a video without sound */
  uint32_t level;                    /* enum wv_level */
  uint32_t take;                     /* 0: take the decoder only from an idle video (asking again after WV_BUSY) */
};
/* Where the picture goes, in window pixels (1920x1080). Firefox's main process knows that, for each frame it draws. It
 * writes the newest place into the file `<socket>.place`; the player reads it from there. Parts
 * of it may be off the screen. */
struct wv_rect {
  int32_t x, y, w, h;
};

/* player -> Firefox */
enum {
  WV_ACCEPTED = 100, /* answers WV_OPEN: this video has the decoder. Or: */
  WV_READY = 101, /* loaded; the picture comes with WV_PLAY */
  WV_POSITION,    /* time_us */
  WV_SEEKED,      /* answers each WV_SEEK; positions after it belong to the new place */
  WV_ENDED,       /* everything up to WV_EOS was shown */
  WV_FAILED,      /* text: why. The player is gone */
  WV_LOST,        /* another video took the decoder; the player is gone */
  WV_BUSY,        /* answers WV_OPEN: another video has the decoder; the connection ends */
};

#define WV_MAX_MESSAGE (8u << 20)  /* one sample */
#define WV_MAX_QUEUED (48u << 20)  /* not yet taken by LG's player; Firefox should stay about 1-2 s ahead, after a seek
                                    * also the seconds from the keyframe to the place to show */

/* Starts the process that waits for videos on `socket_path`. Call it in the launcher, before any threads exist.
 * Returns its pid, or -1. It ends with this process. If LG's player turns out not to work on this TV, the socket is
 * removed: that tells Firefox not to offer H.264 any more. */
pid_t videoplayer_start(const char *appid, const char *socket_path);

#endif
