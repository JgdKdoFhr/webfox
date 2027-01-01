/* Hardware video (#47, #57): plays H.264 on LG's buffered player, on the TV's video plane below the window. Firefox
 * (the content process) sends compressed video and PCM over a socket; the protocol is in videoplayer.h.
 *
 * Why here: webOS gives the names an app's player needs only to the program named as "main" in appinfo.json, which is
 * the launcher. Processes, all this same program:
 *   launcher -> server (waits for connections, never loads LG's libraries) -> one session per video
 * LG's libraries leave threads behind and can crash; a session's end cleans up everything, and a crash costs one video.
 * The TV has one H.264 decoder for apps: a video that is started takes it from the one before (WV_LOST), unless that one
 * has sound and the new one has not (WV_BUSY).
 *
 * In a session, the main thread reads the socket and the worker thread talks to LG's player. Load can block for 20 s.
 *
 * SPDX-License-Identifier: MPL-2.0 AND BSD-3-Clause
 * The player calls (symbols, order, load message, feed format, events) are adapted from WebOS-Chromium's
 * source/package/launcher/cnrun.c, BSD-3-Clause, Copyright 2026 The WebOS Chromium Authors
 * (licenses/texts/webos-chromium.txt).
 */
#define _GNU_SOURCE
#include "videoplayer.h"

#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define LOG(...) (fprintf(stderr, "[webfox-video] " __VA_ARGS__), fputc('\n', stderr))

static const char *app_id;
static int place_file = -1;
/* the session, for the server */
static struct {
  volatile uint32_t level; /* enum wv_level */
  volatile bool ending;    /* it gives the decoder back */
  volatile bool worked;    /* LG's player got ready once: it works on this TV */
} *shared;
enum { END_OK = 0, END_FAILED = 2, END_UNUSABLE = 3 }; /* exit codes of a session */

static long long now_ms(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}

/* ---- LG's player (StarfishMediaAPIs) and ACB, which places the picture ------------------------------------ */
/* C++ member functions, called as plain functions with `this` first; Feed returns a std::string through a hidden
 * first argument */
static struct {
  void (*ctor)(void *, const char *), (*dtor)(void *);
  void (*feed)(void *ret, void *self, const char *);
  const char *(*media_id)(void *);
  bool (*fg)(void *), (*play)(void *), (*pause)(void *), (*flush)(void *), (*eos)(void *), (*unload)(void *);
  bool (*load)(void *, const char *, void (*)(int, long long, const char *));
  bool (*volume)(void *, const char *);
} smp;
static struct {
  long (*create)(void);
  bool (*init)(long, int, const char *, void (*)(long, long, long, long, long, const char *));
  bool (*media_id)(long, const char *), (*sink)(long, int);
  int (*vdata)(long, const char *, long *), (*adata)(long, const char *, long *);
  int (*state)(long, int, int, long *);
  int (*window)(long, long, long, long, long, bool, long *);
  /* part of the video (in its pixels) -> place on the screen */
  int (*custom)(long, long, long, long, long, long, long, long, long, bool, long *);
  void (*destroy)(long);
} acb;
enum { ACB_FOREGROUND = 1, ACB_UNLOADED = 0, ACB_LOADED = 1, ACB_PLAYING = 2, ACB_PAUSED = 3 };

static const char *load_libraries(void) { /* NULL, or what is missing */
  void *p = dlopen("libplayerAPIs.so.1", RTLD_NOW | RTLD_GLOBAL);
  void *a = p ? dlopen("libAcbAPI.so.1", RTLD_NOW | RTLD_GLOBAL) : NULL;
  if (!a) return "this TV does not have the player (libplayerAPIs.so.1, libAcbAPI.so.1)";
#define S(slot, n) if (!(*(void **)&(slot) = dlsym(p, "_ZN17StarfishMediaAPIs" n))) return "StarfishMediaAPIs" n
  S(smp.ctor, "C1EPKc");
  S(smp.dtor, "D1Ev");
  S(smp.media_id, "10getMediaIDEv");
  S(smp.fg, "16notifyForegroundEv");
  S(smp.load, "4LoadEPKcPFvixS1_E");
  S(smp.feed, "4FeedB5cxx11EPKc");
  S(smp.play, "4PlayEv");
  S(smp.pause, "5PauseEv");
  S(smp.flush, "5flushEv");
  S(smp.eos, "7pushEOSEv");
  S(smp.unload, "6UnloadEv");
  *(void **)&smp.volume = dlsym(p, "_ZN17StarfishMediaAPIs9setVolumeEPKc");
#define A(slot, n) if (!(*(void **)&(slot) = dlsym(a, "AcbAPI_" n))) return "AcbAPI_" n
  A(acb.create, "create");
  A(acb.init, "initialize");
  A(acb.media_id, "setMediaId");
  A(acb.sink, "setSinkType");
  A(acb.state, "setState");
  A(acb.window, "setDisplayWindow");
  A(acb.vdata, "setMediaVideoData");
  A(acb.destroy, "destroy");
  *(void **)&acb.adata = dlsym(a, "AcbAPI_setMediaAudioData");
  *(void **)&acb.custom = dlsym(a, "AcbAPI_setCustomDisplayWindow");
  return NULL;
}

/* ---- one session ------------------------------------------------------------------------------------------ */
struct item {
  struct item *next;
  uint32_t type, size;
  int64_t time_us;
  unsigned char data[];
};
static int sock;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER, send_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake = PTHREAD_COND_INITIALIZER;
/* under `lock`: what the main thread wants from the worker */
static struct item *queue, **queue_end = &queue;
static size_t queued;
static int want_seek; /* seeks not done yet; only the last one counts, but each gets its answer */
static bool want_play, want_quit, got_eos, volume_changed;
static int64_t seek_us, seek_target_us;
static uint32_t volume = 100;
static struct wv_open stream;

static void *api; /* LG's player object */
static long acb_id;
static volatile bool loaded, load_busy, failed;
static char fail_text[200];
static int end_code = END_FAILED;
static volatile sig_atomic_t taken;
/* The player's clock starts at 0, also after a flush. A seek starts at a keyframe, often seconds before its target: the
 * video between them gets LEAD times close together, so the player rushes through it. From the target on, media time and
 * the player's clock run alike. */
static volatile int64_t base_us, target_us, lead_us, fed_us, shown_us = -1;
#define LEAD_STEP 20000 /* one buffer of silence */
#define LEAD_MAX 500000
static void start_at(int64_t start, int64_t target) {
  int64_t gap = target > start ? target - start : 0, lead = (gap / 10 + LEAD_STEP - 1) / LEAD_STEP * LEAD_STEP;
  base_us = start, target_us = start + gap, lead_us = gap ? (lead < LEAD_MAX ? lead : LEAD_MAX) : 0;
  if (gap && !lead_us) lead_us = LEAD_STEP;
}
static int64_t player_time(int64_t t) {
  if (t >= target_us) return t - target_us + lead_us;
  return t > base_us ? (t - base_us) * lead_us / (target_us - base_us) : 0;
}
static volatile long long shown_ms; /* when shown_us last moved */
static volatile bool settling;      /* after a flush: positions of the old place may still arrive */

/* Closing a socket with unread data resets the connection, and the other side can lose our last message (why it failed):
 * read on until it hangs up, for a second at most. */
static void hang_up(int fd) {
  static char sink[65536];
  long long end = now_ms() + 1000, left;
  shutdown(fd, SHUT_WR);
  while ((left = end - now_ms()) > 0) {
    struct pollfd p = {.fd = fd, .events = POLLIN};
    if (poll(&p, 1, (int)left) > 0 && recv(fd, sink, sizeof sink, MSG_DONTWAIT) == 0) break;
  }
}
static void send_msg(uint32_t type, int64_t time_us, const char *text) {
  struct wv_msg m = {type, text ? (uint32_t)strlen(text) : 0, time_us};
  pthread_mutex_lock(&send_lock);
  if (send(sock, &m, sizeof m, MSG_NOSIGNAL) == sizeof m && text) (void)!send(sock, text, m.size, MSG_NOSIGNAL);
  pthread_mutex_unlock(&send_lock);
}
static bool size_ok(uint32_t w, uint32_t h) { /* 1920x1080, also upright */
  return w && h && (w > h ? w : h) <= 1920 && (w > h ? h : w) <= 1088;
}
static void fail(const char *why) {
  if (failed) return;
  snprintf(fail_text, sizeof fail_text, "%s", why);
  failed = true;
  LOG("failed: %s", fail_text);
}
static void acb_state(int st) {
  long task = 0;
  if (acb.state(acb_id, ACB_FOREGROUND, st, &task) != 1) LOG("ACB state %d refused", st);
}

/* setDisplayWindow is a bus call, answered after about 75 ms; more than one at a time get rejected (webOS 4.10). So
 * place() sends the newest place when the last one is answered, or after 300 ms. */
static volatile bool place_busy;
static volatile long place_task;
static void on_acb(long id, long task, long ev, long app, long play, const char *reply) {
  static int errors;
  (void)id, (void)app, (void)play;
  if (ev < 0 && errors++ < 3) LOG("ACB error %ld: %.200s", ev, reply ? reply : "");
  if (task == place_task || place_task == -1) place_busy = false;
}
static struct wv_rect placed;
static void place(void) {
  struct wv_rect r, v;
  static long long sent;
  long task = 0;
  if (place_busy && now_ms() - sent < 300) return;
  if (pread(place_file, &r, sizeof r, 0) != sizeof r || !memcmp(&r, &placed, sizeof r)) return;
  if (r.w <= 0 || r.h <= 0 || r.w > 32767 || r.h > 32767 || abs(r.x) > 32767 || abs(r.y) > 32767) return;
  /* LG refuses places outside the screen: show only the part that is on it */
  v.x = r.x > 0 ? r.x : 0;
  v.y = r.y > 0 ? r.y : 0;
  v.w = (r.x + r.w < 1920 ? r.x + r.w : 1920) - v.x;
  v.h = (r.y + r.h < 1080 ? r.y + r.h : 1080) - v.y;
  bool part = memcmp(&r, &v, sizeof r) != 0;
  long sx = (long)(v.x - r.x) * (long)stream.width / r.w, sw = (long)v.w * (long)stream.width / r.w;
  long sy = (long)(v.y - r.y) * (long)stream.height / r.h, sh = (long)v.h * (long)stream.height / r.h;
  if (v.w <= 0 || v.h <= 0 || (part && (!acb.custom || sw < 16 || sh < 16))) return; /* (nearly) nothing to see */
  placed = r;
  sent = now_ms();
  place_task = -1; /* the answer may come before the call returns */
  place_busy = true;
  int ok = part ? acb.custom(acb_id, sx, sy, sw, sh, v.x, v.y, v.w, v.h, false, &task)
                : acb.window(acb_id, r.x, r.y, r.w, r.h, r.w == 1920 && r.h == 1080, &task);
  if (ok != 1) place_busy = false;
  place_task = task;
}

static void on_event(int type, long long num, const char *str) { /* LG's thread */
  switch (type) {
    case 0x0: { /* position, ns */
      int64_t t = num / 1000;
      if (settling && t > 1500000) return;
      settling = false;
      t = target_us + (t > lead_us ? t - lead_us : 0);
      if (t != shown_us) shown_ms = now_ms();
      shown_us = t;
      send_msg(WV_POSITION, shown_us, NULL);
      break;
    }
    case 0x16: /* load completed */
      acb.sink(acb_id, 0);
      acb_state(ACB_LOADED);
      loaded = true;
      pthread_cond_signal(&wake);
      break;
    case 0x4:
      if (str) acb.vdata(acb_id, str, NULL);
      break;
    case 0x7:
      if (str && acb.adata) acb.adata(acb_id, str, NULL);
      break;
    case 0x12:
      if (num == 601) { /* no decoder free: player_open() tries again */
        load_busy = true;
        break;
      } /* fall through */
    case 0x13: {
      char b[160];
      snprintf(b, sizeof b, "LG's player: error 0x%x %lld %.100s", type, num, str ? str : "");
      fail(b);
      break;
    }
  }
}

static bool player_load(void) {
  char msg[3072];
  const char *mid;
  api = calloc(1, 64 * 1024); /* larger than the object is; never freed (late callbacks) */
  if (!api) return false;
  smp.ctor(api, NULL);
  acb_id = acb.create();
  if (!acb_id || !acb.init(acb_id, 10 /* MSE */, app_id, on_acb)) return fail("ACB not available"), false;
  smp.fg(api);
  mid = smp.media_id(api);
  acb.media_id(acb_id, mid ? mid : "");
  /* a video without sound gets silence (feed_silence): only video with sound is a tested load on webOS 4 */
  snprintf(msg, sizeof msg,
           "{\"args\":[{\"mediaTransportType\":\"BUFFERSTREAM\",\"option\":{\"appId\":\"%s\","
           "\"externalStreamingInfo\":{\"contents\":{\"codec\":{\"video\":\"H264\",\"audio\":\"PCM\"},"
           "\"esInfo\":{\"pauseAtDecodeTime\":true,\"ptsToDecode\":0,\"seperatedPTS\":true},\"format\":\"RAW\","
           "\"provider\":\"Chrome\",\"pcmInfo\":{\"channelMode\":\"%s\",\"format\":\"S16LE\",\"sampleRate\":%.2f,"
           "\"bitsPerSample\":16,\"layout\":\"interleaved\"}},"
           "\"streamQualityInfo\":true,\"audioSync\":true,\"streamQualityInfoCorruptedFrame\":true,"
           "\"streamQualityInfoNonFlushable\":true,\"restartStreaming\":false,"
           "\"bufferingCtrInfo\":{\"bufferMaxLevel\":0,\"bufferMinLevel\":0,\"preBufferByte\":0,"
           "\"qBufferLevelAudio\":0,\"qBufferLevelVideo\":0,\"srcBufferLevelAudio\":{\"minimum\":1,\"maximum\":1048576},"
           "\"srcBufferLevelVideo\":{\"minimum\":1,\"maximum\":8388608}}},\"needAudio\":false,\"queryPosition\":false,"
           "\"adaptiveStreaming\":{\"audioOnly\":false,\"maxWidth\":%d,\"maxHeight\":%d,\"maxFrameRate\":60}}}]}",
           app_id, stream.channels == 1 ? "mono" : "stereo", (stream.rate ? stream.rate : 48000) / 1000.0,
           stream.height > stream.width ? 1080 : 1920, stream.height > stream.width ? 1920 : 1080);
  return smp.load(api, msg, on_event);
}
/* Load blocks for up to 20 s when the decoder is not free; the TV may still be taking it from another app */
static bool player_open(void) {
  for (int i = 0; i < 3 && !want_quit; i++) {
    load_busy = false;
    if (player_load()) return true;
    if (!load_busy || !api || !acb_id) break;
    LOG("no decoder free, trying again");
    smp.unload(api);
    acb_state(ACB_UNLOADED);
    acb.destroy(acb_id);
    smp.dtor(api);
    api = NULL, acb_id = 0;
    sleep(1);
  }
  if (!load_busy && !want_quit) end_code = END_UNUSABLE;
  fail(load_busy ? "no decoder free" : "LG's player refused to load");
  return false;
}

enum { TAKEN, FULL, REFUSED };
static int feed(bool video, const void *p, unsigned n, int64_t t) { /* t: player's time */
  char json[160];
  void *slot[8] = {0}; /* std::string: {char *p; size_t n; char local[16]}; p points at local for short text */
  int r;
  snprintf(json, sizeof json, "{\"bufferAddr\":\"%p\",\"bufferSize\":%u,\"pts\":%lld,\"esData\":%d}", p, n,
           (long long)(t > 0 ? t : 0) * 1000, video ? 1 : 2);
  smp.feed(slot, api, json);
  char *s = slot[0];
  r = !s ? REFUSED : strstr(s, "BufferFull") ? FULL : strstr(s, "Ok") ? TAKEN : REFUSED;
  if (r == REFUSED) LOG("%s refused: %.100s", video ? "video" : "audio", s ? s : "");
  if (s && s != (char *)slot + sizeof(void *) + sizeof(size_t)) free(s);
  return r;
}
static int64_t silence_us; /* silence fed up to here (player's time): for a video without sound, and before a seek's target */
static int feed_silence(int64_t until_us) {
  static const short zero[960 * 2]; /* 20 ms */
  int r = TAKEN;
  while (silence_us < until_us && (r = feed(false, zero, sizeof zero, silence_us)) == TAKEN) silence_us += LEAD_STEP;
  return r == FULL ? FULL : TAKEN;
}

static void drop_queue(void) { /* under lock */
  while (queue) {
    struct item *i = queue;
    queue = i->next;
    free(i);
  }
  queue_end = &queue;
  queued = 0;
}

static void set_volume(uint32_t v) {
  char m[96];
  if (!smp.volume) return;
  snprintf(m, sizeof m, "{\"volume\":%u,\"ease\":{\"duration\":0,\"type\":\"Linear\"}}", v);
  smp.volume(api, m);
}

static void *worker(void *unused) {
  bool playing = false, eos_sent = false, ended = false, told_ready = false, volume_again = true;
  int refused = 0;
  bool fed_any = false;
  struct item *it = NULL; /* taken from the queue, not yet taken by LG's player */
  (void)unused;
  if (!player_open()) goto out;
  long long load_ms = now_ms();
  for (;;) {
    struct timespec until;
    pthread_mutex_lock(&lock);
    if (!queue && !it && !want_quit && !want_seek && !failed) {
      clock_gettime(CLOCK_REALTIME, &until);
      until.tv_nsec += 10000000;
      if (until.tv_nsec >= 1000000000) until.tv_sec++, until.tv_nsec -= 1000000000;
      pthread_cond_timedwait(&wake, &lock, &until);
    }
    if (want_quit || failed) {
      pthread_mutex_unlock(&lock);
      break;
    }
    int seek = want_seek; /* how many */
    bool play = want_play, vol = volume_changed;
    int64_t to = seek_us, target = seek_target_us;
    uint32_t v = volume;
    if (seek && it) free(it), it = NULL; /* from before the seek */
    /* a flush before the load is complete is not tested on a TV: the seek waits, with the samples behind it. Before the
     * first sample there is nothing to flush (the load only completes with samples) */
    bool wait = seek && !loaded && fed_any;
    if (wait) seek = 0;
    else if (seek) want_seek = 0;
    else if (!it && queue) {
      it = queue;
      queue = it->next;
      if (!queue) queue_end = &queue;
      queued -= it->size;
    }
    bool eos = got_eos && !queue && !it && !wait;
    volume_changed = false;
    pthread_mutex_unlock(&lock);

    if (!loaded && now_ms() - load_ms > 15000) {
      end_code = END_UNUSABLE;
      fail("LG's player did not get ready");
      break;
    }
    if (loaded && !told_ready) {
      told_ready = vol = shared->worked = true;
      send_msg(WV_READY, 0, NULL);
    }
    if (loaded && volume_again && shown_us >= 0) volume_again = false, vol = true; /* lost if set too early */
    if (loaded && vol) set_volume(v);
    if (seek) {
      settling = fed_any;
      start_at(to, target);
      fed_us = target_us;
      silence_us = 0;
      shown_us = -1;
      shown_ms = now_ms();
      if (fed_any && !smp.flush(api)) LOG("flush refused");
      eos_sent = ended = false;
      while (seek--) send_msg(WV_SEEKED, to, NULL);
      continue;
    }
    if (loaded && play != playing) {
      bool ok = play ? smp.play(api) : smp.pause(api);
      if (!ok) LOG("%s refused", play ? "play" : "pause");
      acb_state(play ? ACB_PLAYING : ACB_PAUSED);
      playing = play;
      shown_ms = now_ms();
    }
    place();

    if (wait) {
      usleep(5000);
    } else if (it && it->type == WV_SIZE) {
      memcpy(&stream.width, it->data, 8); /* width, height */
      LOG("now %ux%u", stream.width, stream.height);
      memset(&placed, 0, sizeof placed); /* the part to show is in pixels of the video */
      free(it);
      it = NULL;
    } else if (it) {
      bool video = it->type == WV_VIDEO;
      int64_t t = player_time(it->time_us);
      int res = feed_silence(lead_us); /* LG's player needs sound from 0 on */
      if (res == TAKEN) res = feed(video, it->data, it->size, t);
      if (res == TAKEN && video && !stream.rate) feed_silence(t + 120000);
      if (res == FULL) {
        usleep(5000);
        continue;
      }
      if (res == REFUSED && ++refused >= 50) {
        fail("LG's player refuses the video");
        break;
      }
      if (res == TAKEN) {
        refused = 0;
        fed_any = true;
        if (it->time_us > fed_us) fed_us = it->time_us;
      }
      free(it);
      it = NULL;
    } else if (eos && loaded && !eos_sent) {
      if (!smp.eos(api)) LOG("end of stream refused");
      eos_sent = true;
      shown_ms = now_ms();
    } else if (eos_sent && !ended && playing && now_ms() - shown_ms > 700 && shown_us >= fed_us - 1000000) {
      /* no event for the end is known: the position stands still near the last sample */
      ended = true;
      shared->level = WV_IDLE;
      send_msg(WV_ENDED, fed_us, NULL);
    }
  }
out:
  shared->ending = true;
  if (failed && !taken) send_msg(WV_FAILED, 0, fail_text);
  if (api && acb_id) {
    smp.unload(api);
    acb_state(ACB_UNLOADED);
    acb.destroy(acb_id);
    smp.dtor(api);
  }
  LOG("video ended%s", failed ? " with an error" : "");
  if (failed) hang_up(sock); /* beside the main thread, which may be reading too: either of them gets the data */
  _exit(failed ? end_code : END_OK); /* LG's libraries leave threads behind */
}

static bool read_all(void *p, size_t n) {
  while (n) {
    ssize_t r = recv(sock, p, n, 0);
    if (r < 0 && errno == EINTR) continue;
    if (r <= 0) return false;
    p = (char *)p + r;
    n -= r;
  }
  return true;
}

static void on_taken(int sig) {
  (void)sig;
  taken = 1;
  shutdown(sock, SHUT_RD); /* ends the loop in session() */
}
static void session(int fd) {
  struct wv_msg m;
  sigset_t set;
  const char *missing;
  bool no_player = false;
  pthread_t th;
  sock = fd;
  signal(SIGTERM, on_taken);
  sigemptyset(&set);
  sigaddset(&set, SIGTERM);
  sigprocmask(SIG_UNBLOCK, &set, NULL); /* server() */
  if (!read_all(&m, sizeof m) || m.type != WV_OPEN || m.size != sizeof stream || !read_all(&stream, sizeof stream)) {
    hang_up(sock);
    _exit(1);
  }
  LOG("video %ux%u, %u.%03u fps, sound %u Hz, %u channels", stream.width, stream.height, stream.fps_milli / 1000,
      stream.fps_milli % 1000, stream.rate, stream.channels);
  start_at(m.time_us, m.time_us);
  fed_us = m.time_us;
  if (stream.rate && (stream.channels < 1 || stream.channels > 2)) missing = "only mono and stereo sound";
  else if (!size_ok(stream.width, stream.height)) missing = "only up to 1920x1080";
  else missing = load_libraries(), no_player = missing != NULL;
  if (!missing) send_msg(WV_ACCEPTED, 0, NULL);
  if (missing || pthread_create(&th, NULL, worker, NULL)) {
    fail(missing ? missing : "no thread");
    send_msg(WV_FAILED, 0, fail_text);
    hang_up(sock);
    _exit(no_player ? END_UNUSABLE : END_FAILED);
  }
  while (read_all(&m, sizeof m) && m.size <= WV_MAX_MESSAGE) {
    struct item *it = malloc(sizeof *it + m.size + 1);
    bool keep = false;
    if (!it || !read_all(it->data, m.size)) break;
    pthread_mutex_lock(&lock);
    switch (m.type) {
      case WV_SIZE: {
        uint32_t size[2];
        if (m.size != sizeof size) break;
        memcpy(size, it->data, sizeof size);
        if (!size_ok(size[0], size[1])) {
          fail("only up to 1920x1080");
          break;
        }
      } /* fall through */
      case WV_VIDEO:
      case WV_AUDIO:
        if (!m.size) break;
        if (queued + m.size > WV_MAX_QUEUED) {
          fail("too much video waiting");
          break;
        }
        it->next = NULL, it->type = m.type, it->size = m.size, it->time_us = m.time_us;
        *queue_end = it;
        queue_end = &it->next;
        queued += m.size;
        keep = true;
        break;
      case WV_PLAY: want_play = true; break;
      case WV_PAUSE: want_play = false; break;
      case WV_SEEK:
        want_seek++, seek_us = seek_target_us = m.time_us, got_eos = false;
        if (m.size == sizeof seek_target_us) memcpy(&seek_target_us, it->data, sizeof seek_target_us);
        drop_queue();
        break;
      case WV_VOLUME:
        if (m.size == 4) memcpy(&volume, it->data, 4), volume = volume > 100 ? 100 : volume, volume_changed = true;
        break;
      case WV_EOS: got_eos = true; break;
      case WV_LEVEL:
        if (m.size == 4) {
          uint32_t level;
          memcpy(&level, it->data, 4);
          shared->level = level;
        }
        break;
    }
    pthread_cond_signal(&wake);
    pthread_mutex_unlock(&lock);
    if (!keep) free(it);
  }
  shared->ending = true;
  if (taken) {
    LOG("another video takes the decoder");
    send_msg(WV_LOST, 0, NULL);
  }
  pthread_mutex_lock(&lock);
  want_quit = true;
  pthread_cond_signal(&wake);
  pthread_mutex_unlock(&lock);
  signal(SIGALRM, SIG_DFL); /* LG's player hangs: the process ends anyway, which frees the decoder */
  alarm(5);
  pthread_join(th, NULL);
}

/* ---- server ----------------------------------------------------------------------------------------------- */
static pid_t child(const char *name) { /* fork; the child ends with its parent */
  pid_t parent = getpid(), pid = fork();
  if (pid != 0) return pid;
  prctl(PR_SET_PDEATHSIG, SIGKILL);
  prctl(PR_SET_NAME, name);
  if (getppid() != parent) _exit(0);
  return 0;
}

/* What a session's end says about LG's player. True: it does not work on this TV */
static bool unusable(int status) {
  static int bad;
  bad = WIFEXITED(status) && WEXITSTATUS(status) == END_UNUSABLE ? bad + 1 : 0;
  return bad >= 2 && !shared->worked; /* once may be chance */
}

static void server(const char *path) {
  struct sockaddr_un a = {.sun_family = AF_UNIX};
  int l = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  pid_t current = 0;
  sigset_t term;
  sigemptyset(&term);
  sigaddset(&term, SIGTERM);
  snprintf(a.sun_path, sizeof a.sun_path, "%s", path);
  shared = mmap(NULL, sizeof *shared, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
  if (shared == MAP_FAILED || l < 0 || bind(l, (struct sockaddr *)&a, sizeof a) || listen(l, 16)) {
    LOG("socket %s: %s", path, strerror(errno));
    return;
  }
  for (;;) {
    struct ucred who;
    struct pollfd p = {.fd = l, .events = POLLIN};
    struct timeval second = {.tv_sec = 1};
    struct { struct wv_msg m; struct wv_open o; } __attribute__((packed)) first;
    socklen_t n = sizeof who;
    int status;
    /* notice a session's end also while nobody asks: the socket may have to go */
    int asked = poll(&p, 1, current > 0 ? 200 : -1);
    for (pid_t gone; (gone = waitpid(-1, &status, WNOHANG)) > 0;) /* refusals too */
      if (gone == current) {
        current = 0;
        if (unusable(status)) {
          LOG("LG's player does not work here: no more hardware video");
          unlink(path);
          return;
        }
      }
    if (asked <= 0) continue;
    int fd = accept4(l, NULL, NULL, SOCK_CLOEXEC);
    if (fd < 0) {
      if (errno == EINTR || errno == ECONNABORTED) continue;
      LOG("accept: %s", strerror(errno));
      return;
    }
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &who, &n) || who.uid != getuid()) {
      close(fd);
      continue;
    }
    /* a look at the first message; the session reads it again */
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &second, sizeof second);
    bool open = recv(fd, &first, sizeof first, MSG_PEEK | MSG_WAITALL) == sizeof first && first.m.type == WV_OPEN;
    second.tv_sec = 0;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &second, sizeof second);
    /* Firefox ends a video and starts the next: 300 ms to notice it. Giving the decoder back takes longer */
    bool told = false;
    for (int i = 0; current > 0 && i < (shared->ending || told ? 600 : 30); i++) {
      pid_t gone = waitpid(current, NULL, WNOHANG);
      if (gone == current || (gone < 0 && errno == ECHILD)) {
        current = 0;
        break;
      }
      if (open && !told && !shared->ending &&
          (shared->level == WV_IDLE || (first.o.take && first.o.level >= shared->level))) {
        kill(current, SIGTERM); /* on_taken() */
        told = true;
      }
      usleep(10000);
    }
    if (current > 0) {
      struct wv_msg m = {WV_BUSY, 0, 0};
      (void)!send(fd, &m, sizeof m, MSG_NOSIGNAL);
      if (child("webfox-video") == 0) { /* not here: the server must not wait */
        hang_up(fd);
        _exit(0);
      }
    } else {
      shared->level = open ? first.o.level : WV_IDLE;
      shared->ending = false;
      sigprocmask(SIG_BLOCK, &term, NULL); /* until the session can handle it */
      if ((current = child("webfox-video")) == 0) {
        close(l);
        session(fd);
        _exit(0);
      }
      sigprocmask(SIG_UNBLOCK, &term, NULL);
    }
    close(fd);
  }
}

pid_t videoplayer_start(const char *appid, const char *socket_path) {
  static const struct wv_rect screen = {0, 0, 1920, 1080};
  char file[sizeof ((struct sockaddr_un *)0)->sun_path + 8];
  pid_t pid;
  if (appid[strspn(appid, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_")]) return -1;
  if (strlen(socket_path) >= sizeof ((struct sockaddr_un *)0)->sun_path) return -1;
  unlink(socket_path); /* of the last run */
  snprintf(file, sizeof file, "%s.place", socket_path);
  unlink(file);
  place_file = open(file, O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
  if (place_file < 0 || pwrite(place_file, &screen, sizeof screen, 0) != sizeof screen) LOG("%s: %s", file, strerror(errno));
  pid = child("webfox-vserver");
  if (pid != 0) return pid;
  app_id = appid;
  server(socket_path);
  _exit(1);
}
