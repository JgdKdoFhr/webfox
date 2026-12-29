/* Fake libplayerAPIs + libAcbAPI for test.sh: real C++ member functions, so hwvideo.c's hand-made calls are checked
 * against the ARM ABI. MOCK=ok|noload|noready|refuse|error|busy selects the behaviour. SPDX-License-Identifier: MPL-2.0 */
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <pthread.h>
#include <string>
#include <unistd.h>
typedef void (*cb_t)(int, long long, const char *);
static bool mode(const char *m) { const char *e = getenv("MOCK"); return !strcmp(e ? e : "ok", m); }
static cb_t cb;
static volatile bool loaded, playing, stop_;
static long long vmax = -1, amax = -1;
static int nv, na, full;
static void die(const char *w) { fprintf(stderr, "MOCK VIOLATION: %s\n", w); _exit(9); }
static void *run(void *) {
  usleep(300000);
  if (mode("noready")) return nullptr;
  if (mode("error")) { cb(0x12, -5, "mock error"); return nullptr; }
  cb(0x4, 0, "{\"video\":{}}");
  loaded = true;
  cb(0x16, 0, "");
  for (int i = 0; !stop_; i++) { usleep(200000); if (playing) { cb(0x31, 6, nullptr); cb(0, i * 200000000LL, nullptr); } }
  return nullptr;
}
class StarfishMediaAPIs {
  int magic; char pad[8000];
 public:
  StarfishMediaAPIs(const char *uid); ~StarfishMediaAPIs();
  const char *getMediaID(); bool notifyForeground(); bool Load(const char *, cb_t); std::string Feed(const char *);
  bool Play(); bool Pause(); bool flush(); bool pushEOS(); bool Unload();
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
  if (es == 2 && n != 6400) die("audio size");
  if (mode("refuse")) return "Error: refused, with a text long enough to live on the heap";
  if (++full % 97 == 0) return "BufferFull";
  long long &m = es == 1 ? vmax : amax;
  if (pts < m - 200000000LL && pts != 20000000000LL && !(pts < 21100000000LL && pts >= 20000000000LL)) die("timestamps go back");
  if (pts > m || pts == 20000000000LL) m = pts;
  (es == 1 ? nv : na)++;
  return (nv & 1) ? "Ok" : "Ok, with a text that is long enough to live on the heap";
}
bool StarfishMediaAPIs::Play() { ok(); return true; }
bool StarfishMediaAPIs::Pause() { ok(); if (!playing) die("pause while not playing"); return true; }
bool StarfishMediaAPIs::flush() { ok(); vmax = amax = -1; /* the real clock restarts at 0 */ return true; }
bool StarfishMediaAPIs::pushEOS() { ok(); if (!loaded) die("EOS before loaded"); return true; }
bool StarfishMediaAPIs::Unload() {
  ok(); stop_ = true;
  fprintf(stderr, "mock: video %d up to %lld ms, audio %d up to %lld ms\n", nv, vmax / 1000000, na, amax / 1000000);
  return true;
}
extern "C" {
long AcbAPI_create(void) { return 7; }
bool AcbAPI_initialize(long i, int t, const char *a, void (*)(long, long, long, long, long, const char *)) { return i == 7 && t == 10 && *a; }
bool AcbAPI_setMediaId(long i, const char *m) { return i == 7 && !strcmp(m, "_mock"); }
bool AcbAPI_setSinkType(long i, int s) { return i == 7 && s == 0; }
int AcbAPI_setState(long i, int a, int s, long *t) {
  if (i != 7 || a != 1 || !t) die("setState arguments");
  if (s >= 2 && !loaded) die("PLAYING/PAUSED before LOADED");
  playing = s == 2; return 1;
}
int AcbAPI_setDisplayWindow(long i, long x, long y, long w, long h, bool full, long *t) {
  if (i != 7 || !t || x < 0 || y < 0 || x + w > 1920 || y + h > 1080) die("display window arguments");
  if (full != (w == 1920 && h == 1080)) die("fullscreen flag");
  *t = 1; return 1;
}
int AcbAPI_setMediaVideoData(long i, const char *p) { return i == 7 && p; }
void AcbAPI_destroy(long i) { if (i != 7) die("destroy"); }
}
