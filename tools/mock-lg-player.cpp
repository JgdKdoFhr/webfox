/* Fake libplayerAPIs + libAcbAPI for tools/videoplayer-test.py: real C++ member functions, so the launcher's hand-made
 * calls are checked. Behaves like the player seen on webOS 4.10 (spikes/hwvideo): loads once it has samples, its clock
 * starts at 0 and again after a flush, and it runs out of picture at the last sample. Prints one line per call to
 * stderr ("mock ..."). MOCK=ok|noload|noready|refuse|error|busy|hang|
 * breaks selects the behaviour; breaks: an error in the middle of the first video (MOCK_MARK: a path to remember it).
 * SPDX-License-Identifier: MPL-2.0 */
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <pthread.h>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
typedef void (*cb_t)(int, long long, const char *);
static bool mode(const char *m) { const char *e = getenv("MOCK"); return !strcmp(e ? e : "ok", m); }
static cb_t cb;
static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static bool loaded, playing, stop_;
static long long vmax = -1, amax = -1, pos;
static int nv, na, calls;
#define M(...) (fprintf(stderr, "mock " __VA_ARGS__), fputc('\n', stderr))
static void die(const char *w) { M("VIOLATION %s", w); _exit(9); }
static void *run(void *) {
  if (mode("noready")) return nullptr;
  for (;;) { usleep(20000); pthread_mutex_lock(&mu); bool go = nv >= 3 || stop_; pthread_mutex_unlock(&mu); if (go) break; }
  usleep(200000);
  if (mode("error")) { cb(0x12, -5, "mock error"); return nullptr; }
  cb(0x4, 0, "{\"video\":{}}");
  loaded = true;
  cb(0x16, 0, "");
  for (int i = 1; !stop_; i++) {
    usleep(20000);
    pthread_mutex_lock(&mu);
    if (playing && pos + 20000000 <= vmax && pos + 20000000 <= amax) pos += 20000000;
    long long p = pos; bool tell = playing && i % 10 == 0 && vmax >= 0;
    pthread_mutex_unlock(&mu);
    if (tell) cb(0, p, nullptr);
    if (p > 1000000000LL && mode("breaks") && !mkdir(getenv("MOCK_MARK"), 0700)) { cb(0x12, -5, "mock breaks"); return nullptr; }
  }
  return nullptr;
}
class StarfishMediaAPIs {
  int magic; char pad[8000];
 public:
  StarfishMediaAPIs(const char *uid); ~StarfishMediaAPIs();
  const char *getMediaID(); bool notifyForeground(); bool Load(const char *, cb_t); std::string Feed(const char *);
  bool Play(); bool Pause(); bool flush(); bool pushEOS(); bool Unload(); bool setVolume(const char *);
  void ok() { if (magic != 0x5afe) die("this pointer"); }
};
StarfishMediaAPIs::StarfishMediaAPIs(const char *) { magic = 0x5afe; memset(pad, 1, sizeof pad); }
StarfishMediaAPIs::~StarfishMediaAPIs() { ok(); magic = 0; }
const char *StarfishMediaAPIs::getMediaID() { ok(); return "_mock"; }
bool StarfishMediaAPIs::notifyForeground() { ok(); return true; }
bool StarfishMediaAPIs::Load(const char *m, cb_t c) {
  ok(); cb = c;
  int depth = 0; for (const char *p = m; *p; p++) depth += (*p == '{' || *p == '[') - (*p == '}' || *p == ']');
  if (depth) die("load message brackets");
  const char *a = strstr(m, "channelMode"), *r = strstr(m, "sampleRate");
  M("load %.20s %.18s", a, r);
  if (mode("noload")) return false;
  static int tries; if (mode("busy") && !tries++) { c(0x12, 601, "Resource Allocation Error"); return false; }
  stop_ = false;
  pthread_t t; pthread_create(&t, nullptr, run, nullptr); return true;
}
std::string StarfishMediaAPIs::Feed(const char *j) {
  ok();
  void *p; unsigned n; long long pts; int es;
  if (sscanf(j, "{\"bufferAddr\":\"%p\",\"bufferSize\":%u,\"pts\":%lld,\"esData\":%d}", &p, &n, &pts, &es) != 4) die("feed json");
  const unsigned char *b = (const unsigned char *)p;
  if (es == 1 && !(b[0] == 0 && b[1] == 0 && (b[2] == 1 || (b[2] == 0 && b[3] == 1)))) die("no start code");
  if (es == 2 && n % 2) die("audio size");
  if (mode("refuse")) return "Error: refused, with a text long enough to live on the heap";
  if (++calls % 37 == 0) return "BufferFull";
  pthread_mutex_lock(&mu);
  long long &m = es == 1 ? vmax : amax;
  if (pts < m - 200000000LL) die("timestamps go back");
  if (pts > m + 3000000000LL) die("timestamps jump"); /* the picture would stand still */
  if (pts > m) m = pts;
  (es == 1 ? nv : na)++;
  pthread_mutex_unlock(&mu);
  return (nv & 1) ? "Ok" : "Ok, with a text that is long enough to live on the heap";
}
bool StarfishMediaAPIs::Play() { ok(); if (!loaded) die("play before loaded"); M("play"); return true; }
bool StarfishMediaAPIs::Pause() { ok(); if (!playing) die("pause while not playing"); M("pause"); return true; }
bool StarfishMediaAPIs::flush() {
  ok(); if (!loaded) die("flush before loaded");
  pthread_mutex_lock(&mu); long long old = pos; vmax = amax = -1; pos = 0; pthread_mutex_unlock(&mu);
  M("flush after %d video %d audio", nv, na);
  cb(0, old, nullptr); /* a late one from the old place */
  return true;
}
bool StarfishMediaAPIs::setVolume(const char *m) { ok(); int v = -1; sscanf(m, "{\"volume\":%d", &v); M("volume %d", v); return true; }
bool StarfishMediaAPIs::pushEOS() { ok(); if (!loaded) die("EOS before loaded"); M("eos"); return true; }
bool StarfishMediaAPIs::Unload() {
  ok(); stop_ = true;
  if (mode("hang")) { M("hangs"); pause(); }
  M("unload video %d up to %lld ms, audio %d up to %lld ms", nv, vmax / 1000000, na, amax / 1000000);
  return true;
}
extern "C" {
static void (*acb_cb)(long, long, long, long, long, const char *);
long AcbAPI_create(void) { return 7; }
bool AcbAPI_initialize(long i, int t, const char *a, void (*c)(long, long, long, long, long, const char *)) { acb_cb = c; return i == 7 && t == 10 && *a; }
bool AcbAPI_setMediaId(long i, const char *m) { return i == 7 && !strcmp(m, "_mock"); }
bool AcbAPI_setSinkType(long i, int s) { return i == 7 && s == 0; }
int AcbAPI_setState(long i, int a, int s, long *t) {
  if (i != 7 || a != 1 || !t) die("setState arguments");
  if (s >= 2 && !loaded) die("PLAYING/PAUSED before LOADED");
  pthread_mutex_lock(&mu); playing = s == 2; pthread_mutex_unlock(&mu); return 1;
}
static void *answer(void *t) { usleep(75000); acb_cb(7, (long)t, 0, 1, 2, "{}"); return nullptr; }
int AcbAPI_setDisplayWindow(long i, long x, long y, long w, long h, bool full, long *t) {
  static long task; pthread_t th;
  if (i != 7 || !t || x < 0 || y < 0 || x + w > 1920 || y + h > 1080) die("display window arguments");
  if (full != (w == 1920 && h == 1080)) die("fullscreen flag");
  M("place %ld,%ld %ldx%ld", x, y, w, h);
  *t = ++task; pthread_create(&th, nullptr, answer, (void *)task); return 1;
}
int AcbAPI_setCustomDisplayWindow(long i, long sx, long sy, long sw, long sh, long x, long y, long w, long h, bool full, long *t) {
  static long task = 1000; pthread_t th;
  if (i != 7 || !t || full || x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > 1920 || y + h > 1080) die("custom display window: place");
  if (sx < 0 || sy < 0 || sw <= 0 || sh <= 0 || sx + sw > 1920 || sy + sh > 1080) die("custom display window: part of the video");
  M("part %ld,%ld %ldx%ld at %ld,%ld %ldx%ld", sx, sy, sw, sh, x, y, w, h);
  *t = ++task; pthread_create(&th, nullptr, answer, (void *)task); return 1;
}
int AcbAPI_setMediaVideoData(long i, const char *p) { return i == 7 && p; }
void AcbAPI_destroy(long i) { if (i != 7) die("destroy"); }
}
