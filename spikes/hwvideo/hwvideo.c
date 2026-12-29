/* Hardware video spike (#57): plays an H.264 clip on LG's buffered player, on the TV's video plane under a transparent
 * window, the way webfox's launcher would. Fixed programme of about 75 s, then it quits. Log: /tmp/hwvideo.log.
 *
 * Questions for the TV: may a developer-mode app use the player? Does ACB place the picture? Is the window transparent
 * where we want it? Can the picture follow a moving page element? Do pause and seek work? How steady is it?
 *
 * The box at the top left shows the state: yellow = waiting, green = player loaded, red = error. White dots next to it
 * count the current step.
 *
 * SPDX-License-Identifier: MPL-2.0 AND BSD-3-Clause
 * The player calls (symbols, order, load message, feed format, events) are adapted from WebOS-Chromium's
 * source/package/launcher/cnrun.c, BSD-3-Clause, Copyright 2026 The WebOS Chromium Authors; see LICENSE.webos-chromium.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#ifndef HWV_NOWINDOW
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <wayland-client.h>
#include <wayland-egl.h>
#include <wayland-webos-shell-client-protocol.h>
#endif

static long long now_ms(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}
static long long t_start;
static void L(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void L(const char *fmt, ...) {
  char b[4096];
  va_list ap;
  int n = snprintf(b, sizeof b, "[%7.3f] ", (now_ms() - t_start) / 1000.0);
  va_start(ap, fmt);
  vsnprintf(b + n, sizeof b - n - 1, fmt, ap);
  va_end(ap);
  strcat(b, "\n");
  if (write(2, b, strlen(b)) < 0) return;
}
static void on_fatal(int s) { /* async-signal-safe; the TV must never stay blocked */
  static const char m1[] = "FATAL signal\n", m2[] = "TIMEOUT: hard exit\n";
  ssize_t r = s == SIGALRM ? write(2, m2, sizeof m2 - 1) : write(2, m1, sizeof m1 - 1);
  (void)r;
  _exit(s == SIGALRM ? 3 : 4);
}

/* ---- clip (make-clip.py) ------------------------------------------------------------------------ */
struct unit { uint32_t size; int32_t pts; uint32_t key; };
static struct unit *units;
static unsigned char **unit_data;
static int n_units;
static long clip_ms;
static int load_clip(const char *path) {
  FILE *f = fopen(path, "rb");
  char magic[4];
  uint32_t n;
  if (!f || fread(magic, 1, 4, f) != 4 || memcmp(magic, "HWV1", 4) || fread(&n, 4, 1, f) != 1 || !n || n > 100000) return 0;
  units = calloc(n, sizeof *units);
  unit_data = calloc(n, sizeof *unit_data);
  if (!units || !unit_data || fread(units, sizeof *units, n, f) != n) return 0;
  for (uint32_t i = 0; i < n; i++) {
    unit_data[i] = malloc(units[i].size);
    if (!unit_data[i] || fread(unit_data[i], 1, units[i].size, f) != units[i].size) return 0;
  }
  fclose(f);
  n_units = n;
  clip_ms = n * 1000L / 30;
  L("clip: %d units, %ld ms", n_units, clip_ms);
  return 1;
}

/* ---- LG's player and ACB ------------------------------------------------------------------------- */
/* C++ member functions, called as plain functions with `this` first; Feed returns a std::string through a hidden
 * first argument */
static struct {
  void (*ctor)(void *, const char *), (*dtor)(void *);
  void (*feed)(void *ret, void *self, const char *);
  const char *(*media_id)(void *);
  bool (*fg)(void *), (*play)(void *), (*pause)(void *), (*flush)(void *), (*eos)(void *), (*unload)(void *);
  bool (*load)(void *, const char *, void (*)(int, long long, const char *));
} smp;
static struct {
  long (*create)(void);
  bool (*init)(long, int, const char *, void (*)(long, long, long, long, long, const char *));
  bool (*media_id)(long, const char *), (*sink)(long, int);
  int (*vdata)(long, const char *, long *), (*adata)(long, const char *, long *);
  int (*state)(long, int, int, long *);
  int (*window)(long, long, long, long, long, bool, long *);
  void (*destroy)(long);
} acb;
enum { FOREGROUND = 1, UNLOADED = 0, LOADED = 1, PLAYING = 2, PAUSED = 3 };

static void *sym(void *lib, const char *name, int needed) {
  void *p = dlsym(lib, name);
  if (!p) L("%s: %s", needed ? "MISSING" : "optional, missing", name);
  return p;
}
static int libs(void) {
  void *p = dlopen("libplayerAPIs.so.1", RTLD_NOW | RTLD_GLOBAL);
  if (!p) return L("dlopen: %s", dlerror()), 0;
  void *a = dlopen("libAcbAPI.so.1", RTLD_NOW | RTLD_GLOBAL);
  if (!a) return L("dlopen: %s", dlerror()), 0;
  int ok = 1;
#define S(slot, n) ok &= (*(void **)&(slot) = sym(p, "_ZN17StarfishMediaAPIs" n, 1)) != NULL
  S(smp.ctor, "C1EPKc");
  S(smp.dtor, "D1Ev");
  S(smp.media_id, "10getMediaIDEv");
  S(smp.fg, "16notifyForegroundEv");
  S(smp.load, "4LoadEPKcPFvixS1_E");
  S(smp.feed, "4FeedB5cxx11EPKc");
  S(smp.play, "4PlayEv");
  *(void **)&smp.pause = sym(p, "_ZN17StarfishMediaAPIs5PauseEv", 0);
  *(void **)&smp.flush = sym(p, "_ZN17StarfishMediaAPIs5flushEv", 0);
  S(smp.eos, "7pushEOSEv");
  S(smp.unload, "6UnloadEv");
#define A(slot, n, need) *(void **)&(slot) = sym(a, "AcbAPI_" n, need); if (need) ok &= (slot) != NULL
  A(acb.create, "create", 1);
  A(acb.init, "initialize", 1);
  A(acb.media_id, "setMediaId", 1);
  A(acb.sink, "setSinkType", 1);
  A(acb.state, "setState", 1);
  A(acb.window, "setDisplayWindow", 1);
  A(acb.vdata, "setMediaVideoData", 1);
  A(acb.destroy, "destroy", 1);
  A(acb.adata, "setMediaAudioData", 0);
  return ok;
}

static void *api;          /* the player object */
static long acb_id;
static volatile int ready, failed, no_decoder, acb_playing, fed_video, stop_feeding;
static volatile long long position_ns = -1;
static const char *app_id = "org.fxwebos.hwvideo";

static void acb_state(int st, const char *name) {
  long task = 0;
  int r = acb.state(acb_id, FOREGROUND, st, &task);
  L("ACB %s = %d", name, r);
}
/* setDisplayWindow is a bus call: at 60 a second the display service rejects them. So one at a time: place_poll() sends
 * the newest place when the last one is answered (or after 300 ms). */
static volatile long win_task;
static volatile long long win_sent, win_took;
static volatile int win_busy, win_ok, win_bad;
static void on_acb(long id, long task, long ev, long app, long play, const char *reply) {
  static int logged;
  if (ev < 0 ? win_bad++ < 3 : logged++ < 40)
    L("acb event %ld task %ld app %ld play %ld: %.900s", ev, task, app, play, reply ? reply : "-");
  if (win_busy && (task == win_task || win_task == -1)) {
    win_took += now_ms() - win_sent;
    if (ev >= 0) win_ok++;
    win_busy = 0;
  }
}
static void on_event(int type, long long num, const char *str) { /* LG's thread */
  static int logged;
  static long long shown, ticks;
  if (type == 0x0) {
    position_ns = num;
    return;
  }
  if (type == 0x31) { /* frames shown in the last 200 ms */
    shown += num;
    if (++ticks % 10 == 0) {
      L("frames shown in 2 s: %lld (%.1f fps)", shown, shown / 2.0);
      shown = 0;
    }
    return;
  }
  if (type == 0x30) L("dropped frame event %lld", num);
  else if (type != 0x26 && type != 0x27 && type != 0x2c && type != 0x2d && type != 0x2e && logged++ < 60)
    L("event 0x%x %lld %.400s", type, num, str ? str : "");
  switch (type) {
    case 0x16: /* load completed */
      acb.sink(acb_id, 0);
      acb_state(LOADED, "loaded");
      L("Play = %d", smp.play(api));
      ready = 1;
      break;
    case 0x4:
      if (str) acb.vdata(acb_id, str, NULL);
      break;
    case 0x7:
      if (str && acb.adata) acb.adata(acb_id, str, NULL);
      break;
    case 0x12:
      if (num == 601) { /* no hardware decoder free: opener() tries again */
        no_decoder = 1;
        break;
      } /* fall through */
    case 0x13:
      failed = 1;
      break;
  }
}

static int player_open(void) {
  char msg[3072];
  api = calloc(1, 64 * 1024); /* larger than the public header declares; never freed (late callbacks) */
  if (!api) return 0;
  smp.ctor(api, NULL);
  acb_id = acb.create();
  if (!acb_id || !acb.init(acb_id, 10 /* MSE */, app_id, on_acb)) return L("ACB create/initialize failed (%ld)", acb_id), 0;
  L("notifyForeground = %d", smp.fg(api));
  const char *mid = smp.media_id(api);
  L("media id %s", mid ? mid : "(none)");
  L("ACB setMediaId = %d", acb.media_id(acb_id, mid ? mid : ""));
  snprintf(msg, sizeof msg,
           "{\"args\":[{\"mediaTransportType\":\"BUFFERSTREAM\",\"option\":{\"appId\":\"%s\","
           "\"externalStreamingInfo\":{\"contents\":{\"codec\":{\"video\":\"H264\",\"audio\":\"PCM\"},"
           "\"esInfo\":{\"pauseAtDecodeTime\":true,\"ptsToDecode\":0,\"seperatedPTS\":true},\"format\":\"RAW\","
           "\"provider\":\"Chrome\",\"pcmInfo\":{\"channelMode\":\"stereo\",\"format\":\"S16LE\",\"sampleRate\":48.00,"
           "\"bitsPerSample\":16,\"layout\":\"interleaved\"}},"
           "\"streamQualityInfo\":true,\"audioSync\":true,\"streamQualityInfoCorruptedFrame\":true,"
           "\"streamQualityInfoNonFlushable\":true,\"restartStreaming\":false,"
           "\"bufferingCtrInfo\":{\"bufferMaxLevel\":0,\"bufferMinLevel\":0,\"preBufferByte\":0,"
           "\"qBufferLevelAudio\":0,\"qBufferLevelVideo\":0,\"srcBufferLevelAudio\":{\"minimum\":1,\"maximum\":1048576},"
           "\"srcBufferLevelVideo\":{\"minimum\":1,\"maximum\":8388608}}},\"needAudio\":false,\"queryPosition\":false,"
           "\"adaptiveStreaming\":{\"audioOnly\":false,\"maxWidth\":1920,\"maxHeight\":1080,\"maxFrameRate\":60}}}]}",
           app_id);
  L("Load %s", msg);
  bool r = smp.load(api, msg, on_event);
  L("Load = %d", r);
  return r;
}

/* Opener thread. Load blocks for up to 20 s when the decoder is not free, and the TV hands the decoder over only to an
 * app that is in front: so wait for the window, load beside the main loop, and try again when it was not free. */
static volatile int window_up, opened; /* opened: 1 = loaded, -1 = given up */
static void *opener(void *arg) {
  for (int i = 0; i < 500 && !window_up; i++) usleep(10000);
  L("window %s, waiting 2 s before the load", window_up ? "in front" : "NOT reported in front");
  usleep(getenv("HWV_SPEED") ? 100000 : 2000000);
  for (int i = 1; i <= 3; i++) {
    no_decoder = 0;
    L("load attempt %d", i);
    if (player_open()) return opened = 1, NULL;
    if (!no_decoder || !api || !acb_id) break;
    L("no decoder free, unload = %d", smp.unload(api));
    acb_state(UNLOADED, "unloaded");
    acb.destroy(acb_id);
    smp.dtor(api);
    api = NULL, acb_id = 0;
    sleep(1);
  }
  opened = -1;
  return NULL;
}

/* feeds one block; 1 = taken. A full queue is retried for up to 2 s. */
static int feed(int video, const void *p, unsigned n, long long pts_ns) {
  static int logged;
  char json[160], res[128] = "";
  snprintf(json, sizeof json, "{\"bufferAddr\":\"%p\",\"bufferSize\":%u,\"pts\":%lld,\"esData\":%d}", p, n,
           pts_ns, video ? 1 : 2);
  for (int i = 0; i < 400 && !stop_feeding && !failed; i++) {
    /* std::string result: {char *p; size_t n; char local[16]}; p points at local for short text */
    void *slot[8] = {0};
    smp.feed(slot, api, json);
    char *s = slot[0];
    snprintf(res, sizeof res, "%s", s ? s : "");
    if (s && s != (char *)slot + sizeof(void *) + sizeof(size_t)) free(s);
    if (!strstr(res, "BufferFull")) break;
    usleep(5000);
  }
  int ok = strstr(res, "Ok") != NULL;
  if (logged < 6 || (!ok && logged < 40)) {
    logged++;
    L("feed %s %s -> %s", video ? "video" : "audio", json, res);
  }
  return ok;
}

/* Feeder thread: keeps about 1 s ahead of a wall clock that stops while paused. The clip loops. A seek (the main
 * thread sets seek_to) flushes the player and goes on at that keyframe; the timestamps jump with it. */
static volatile int paused;
static volatile long seek_to = -1;
static void *feeder(void *arg) {
  static short pcm[1600 * 2]; /* one frame's worth: 33.3 ms at 48 kHz */
  int i = 0, loop = 0, refused = 0;
  long long clock_ms = 0, last = now_ms(), audio_n = 0;
  long long offset = 0; /* player time - clip time */
  while (!stop_feeding && !failed) {
    long long t = now_ms();
    if (!paused && ready) clock_ms += t - last;
    last = t;
    if (seek_to >= 0) {
      long target = seek_to;
      seek_to = -1;
      for (i = 0; i < n_units && !(units[i].key && units[i].pts >= target); i++) {
      }
      if (i == n_units) i = 0;
      long long at = now_ms();
      int r = smp.flush ? smp.flush(api) : -1;
      L("seek: flush = %d (%lld ms), going on at %d ms", r, now_ms() - at, units[i].pts);
      loop = 0;
      clock_ms = units[i].pts;
      audio_n = units[i].pts * 48LL / 1600;
      /* after a flush the player's clock starts again at 0: with other timestamps the picture stands still for as long
       * as they are ahead (20 s for a frame stamped 20 s, seen on webOS 4.10) */
      offset = -(long long)units[i].pts;
    }
    long long pts = units[i].pts + (long long)loop * clip_ms;
    if (paused || pts > clock_ms + 1000) {
      usleep(4000);
      continue;
    }
    if (feed(1, unit_data[i], units[i].size, (pts + offset) * 1000000)) {
      fed_video++;
      if (ready && !acb_playing) {
        acb_playing = 1;
        acb_state(PLAYING, "playing");
      }
    } else if (++refused == 50) {
      L("50 video feeds refused, giving up");
      failed = 1;
    }
    if (++i == n_units) {
      i = 0;
      loop++;
    }
    while (audio_n * 1600 / 48 <= pts + 100 && !stop_feeding && !paused && seek_to < 0) { /* beep: first 100 ms of each second */
      for (int k = 0; k < 1600; k++) {
        long long at = (audio_n * 1600 + k) % 48000;
        short v = at < 4800 ? ((at / 24) & 1 ? 2500 : -2500) : 0; /* 1 kHz, quiet */
        pcm[2 * k] = pcm[2 * k + 1] = v;
      }
      feed(0, pcm, sizeof pcm, audio_n * 100000000 / 3 + offset * 1000000);
      audio_n++;
    }
  }
  L("feeder done, %d video units, %d refused", fed_video, refused);
  return NULL;
}

/* ---- window -------------------------------------------------------------------------------------- */
static volatile int running = 1;
static int hx, hy, hw = 1920, hh = 1080; /* the hole = the video's place */
#ifndef HWV_NOWINDOW
static struct wl_display *dpy;
static struct wl_compositor *compositor;
static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell;
static EGLDisplay edpy;
static EGLSurface esurf;
static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};
static void ss_ping(void *d, struct wl_shell_surface *s, uint32_t serial) { wl_shell_surface_pong(s, serial); }
static void ss_configure(void *d, struct wl_shell_surface *s, uint32_t e, int32_t w, int32_t h) {}
static void ss_done(void *d, struct wl_shell_surface *s) {}
static const struct wl_shell_surface_listener ss_listener = {ss_ping, ss_configure, ss_done};
static void ws_state(void *d, struct wl_webos_shell_surface *s, uint32_t st) {
  L("window state %u", st);
  if (st == WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN) window_up = 1;
}
static void ws_pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) {}
static void ws_close(void *d, struct wl_webos_shell_surface *s) { L("window close"); running = 0; }
static void ws_exposed(void *d, struct wl_webos_shell_surface *s, struct wl_array *r) {}
static void ws_about(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static void ws_addon(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static const struct wl_webos_shell_surface_listener ws_listener = {ws_state, ws_pos, ws_close, ws_exposed, ws_about, ws_addon};

static int window_open(void) {
  dpy = wl_display_connect(NULL);
  if (!dpy) return L("wl_display_connect failed"), 0;
  wl_registry_add_listener(wl_display_get_registry(dpy), &reg_listener, NULL);
  wl_display_roundtrip(dpy);
  if (!compositor || !shell || !webos_shell) return L("missing Wayland globals"), 0;
  struct wl_surface *surf = wl_compositor_create_surface(compositor);
  struct wl_shell_surface *ss = wl_shell_get_shell_surface(shell, surf);
  wl_shell_surface_add_listener(ss, &ss_listener, NULL);
  wl_shell_surface_set_toplevel(ss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(webos_shell, surf);
  wl_webos_shell_surface_add_listener(ws, &ws_listener, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", app_id);
  wl_webos_shell_surface_set_property(ws, "displayAffinity", getenv("DISPLAY_ID") ? getenv("DISPLAY_ID") : "0");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  edpy = eglGetDisplay((EGLNativeDisplayType)dpy);
  EGLint maj, min, n, alpha = -1;
  if (!eglInitialize(edpy, &maj, &min)) return L("eglInitialize 0x%x", eglGetError()), 0;
  EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
                    EGL_ALPHA_SIZE, 8, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_NONE};
  EGLint cattrs[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
  EGLConfig cfg;
  if (!eglChooseConfig(edpy, attrs, &cfg, 1, &n) || n < 1) return L("eglChooseConfig failed"), 0;
  EGLContext ctx = eglCreateContext(edpy, cfg, EGL_NO_CONTEXT, cattrs);
  esurf = eglCreateWindowSurface(edpy, cfg, (EGLNativeWindowType)wl_egl_window_create(surf, 1920, 1080), NULL);
  if (!eglMakeCurrent(edpy, esurf, esurf, ctx)) return L("eglMakeCurrent 0x%x", eglGetError()), 0;
  glGetIntegerv(GL_ALPHA_BITS, &alpha);
  L("window: %s, alpha bits %d", glGetString(GL_RENDERER), alpha);
  return 1;
}
static void rect(int x, int y, int w, int h, float r, float g, float b, float a) {
  glEnable(GL_SCISSOR_TEST);
  glScissor(x, 1080 - y - h, w, h);
  glClearColor(r * a, g * a, b * a, a); /* premultiplied */
  glClear(GL_COLOR_BUFFER_BIT);
}
static void draw(int step) {
  rect(0, 0, 1920, 1080, 0.04f, 0.09f, 0.13f, 1);   /* "the page" */
  rect(hx, hy, hw, hh, 0, 0, 0, 0);                 /* the hole */
  if (step == 6) rect(0, 780, 1920, 300, 0.1f, 0.1f, 0.3f, 0.5f); /* half transparent, like video controls */
  if (failed) rect(150, 40, 60, 60, 0.9f, 0.1f, 0.1f, 1);
  else if (ready) rect(150, 40, 60, 60, 0.1f, 0.8f, 0.2f, 1);
  else rect(150, 40, 60, 60, 0.9f, 0.8f, 0.1f, 1);
  for (int i = 0; i < step; i++) rect(230 + i * 40, 60, 20, 20, 1, 1, 1, 1);
  eglSwapBuffers(edpy, esurf); /* waits for the frame */
  wl_display_dispatch_pending(dpy);
}
#else
static int window_open(void) { return window_up = 1; }
static void draw(int step) { usleep(16000); }
#endif

/* the video plane and the hole move together */
static int want[4], placed[4], win_late;
static void place_poll(void) {
  if (win_busy && now_ms() - win_sent > 300) win_late++, win_busy = 0;
  if (win_busy || !memcmp(want, placed, sizeof want)) return;
  long task = 0;
  memcpy(placed, want, sizeof want);
  win_sent = now_ms();
  win_task = -1; /* the answer may come before the call returns */
  win_busy = 1;
  int x = want[0], y = want[1], w = want[2], h = want[3];
  int r = acb.window(acb_id, x, y, w, h, x == 0 && y == 0 && w == 1920 && h == 1080, &task);
  win_task = task;
  if (r != 1) win_busy = 0, L("ACB display window = %d", r);
  hx = x, hy = y, hw = w, hh = h;
}
static void place(int x, int y, int w, int h, int quiet) {
  want[0] = x, want[1] = y, want[2] = w, want[3] = h;
  if (!quiet) L("place %d,%d %dx%d (so far %d ok, %d rejected, %d late, answers took %lld ms in all)", x, y, w, h,
                win_ok, win_bad, win_late, win_took);
  place_poll();
}

int main(int argc, char **argv) {
  t_start = now_ms();
  FILE *f = getenv("HWV_NOWINDOW_STDERR") ? NULL : freopen("/tmp/hwvideo.log", "w", stderr);
  (void)f;
  for (int s = 0, sig[] = {SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGFPE, SIGALRM}; s < 6; s++) signal(sig[s], on_fatal);
  signal(SIGPIPE, SIG_IGN);
  alarm(170);
  double speed = getenv("HWV_SPEED") ? atof(getenv("HWV_SPEED")) : 1; /* tests: run the programme faster */
  if (getenv("APPID")) app_id = getenv("APPID");
  L("hwvideo spike, app %s, uid %d", app_id, (int)getuid());
  char dir[600], clip[700];
  ssize_t n = readlink("/proc/self/exe", dir, sizeof dir - 1);
  dir[n > 0 ? n : 0] = 0;
  if (strrchr(dir, '/')) *strrchr(dir, '/') = 0;
  snprintf(clip, sizeof clip, "%s/clip.hwv", dir);
  if (getenv("HWV_CLIP")) snprintf(clip, sizeof clip, "%s", getenv("HWV_CLIP"));
  if (!window_open()) return 1;
  draw(0);
  pthread_t th, op;
  int feeding = 0, opening = 0;
  if (!load_clip(clip)) L("no usable clip %s", clip), failed = 1;
  else if (!libs() || pthread_create(&op, NULL, opener, NULL)) failed = 1;
  else opening = 1;

  /* the programme, in seconds after the player got ready */
  static const struct { int at; const char *what; } steps[] = {
      {0, "1 full screen"}, {15, "2 960x540 in the page"}, {27, "3 moving, as when scrolling"}, {39, "4 pause"},
      {44, "5 play on, then seek at +6 s"}, {60, "6 full screen, half transparent bar"}, {72, "end"}};
  long long t0 = 0, t_wait = now_ms(), t_fail = 0, t_pos = 0, moves = 0;
  int step = 0, sought = 0;
  while (running) {
    long long t = now_ms();
    if (failed) { /* red box for 5 s, then the end */
      if (!t_fail) t_fail = t, L("FAILED");
      if (t - t_fail > 5000 / speed) break;
      draw(step);
      continue;
    }
    if (opening && opened) {
      pthread_join(op, NULL);
      opening = 0;
      t_wait = t;
      if (opened < 0) failed = 1;
      else {
        place(0, 0, 1920, 1080, 0);
        feeding = !pthread_create(&th, NULL, feeder, NULL);
      }
    }
    if (!t0 && ready && !opening) t0 = t;
    if (!t0 && !opening && t - t_wait > 15000) L("player not ready after 15 s"), failed = 1;
    double s = t0 ? (t - t0) / 1000.0 * speed : -1;
    while (step < 7 && t0 && s >= steps[step].at) {
      L("STEP %s", steps[step].what);
      step++;
      if (step == 2) place(480, 200, 960, 540, 0);
      if (step == 4) {
        place(480, 200, 960, 540, 0);
        paused = 1;
        L("Pause = %d", smp.pause ? smp.pause(api) : -1);
        acb_state(PAUSED, "paused");
      }
      if (step == 5) {
        L("Play = %d", smp.play(api));
        acb_state(PLAYING, "playing");
        paused = 0;
      }
      if (step == 6) place(0, 0, 1920, 1080, 0);
    }
    if (step == 7) break;
    if (step == 3) { /* down and up again, 6 px per frame */
      int p = (int)(moves++ * 6 % 720);
      place(480, p < 360 ? 100 + p : 820 - p, 960, 540, moves % 60 != 1);
    }
    if (step == 5 && !sought && s >= 50) sought = 1, seek_to = 20000;
    if (t0 && t - t_pos >= 1000) {
      t_pos = t;
      L("position %.3f s, fed %d", position_ns / 1e9, fed_video);
    }
    if (t0) place_poll();
    draw(step);
  }
  L("places: %d ok, %d rejected, %d late, answers took %lld ms in all", win_ok, win_bad, win_late, win_took);

  stop_feeding = 1;
  if (opening) pthread_join(op, NULL);
  if (feeding) pthread_join(th, NULL);
  if (api && acb_id) {
    long long t = now_ms();
    if (ready && fed_video) L("pushEOS = %d", smp.eos(api));
    bool r = smp.unload(api);
    L("Unload = %d (%lld ms)", r, now_ms() - t);
    acb_state(UNLOADED, "unloaded");
    acb.destroy(acb_id);
    smp.dtor(api);
  }
  L("done, %s", failed ? "with errors" : "ok");
  _exit(failed ? 2 : 0); /* LG's libraries leave threads behind */
}
