/* No screen saver while a video plays (#50).
 *
 * webOS asks registered apps before it starts its screen saver: luna://com.webos.service.tvpower,
 * registerScreenSaverRequest (a subscription). Each question has a timestamp; the answer "ack": false keeps the screen
 * saver off this time, true lets it start. webfox says no only while the flag file exists, so still pages are
 * protected from burn-in as before. Kodi and RetroArch use the same calls; they work without root.
 *
 * LG's libhelpers calls back on a thread of its own, so this cannot live in Firefox's JavaScript. It has its own
 * process: trouble in LG's library ends this process and not webfox. Forked from the launcher rather than a second
 * program, because webOS may know an app's programs by their path.
 *
 * SPDX-License-Identifier: MPL-2.0
 */
#define _GNU_SOURCE
#include "screensaver.h"

#include <dlfcn.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>

#define REGISTER "luna://com.webos.service.tvpower/power/registerScreenSaverRequest"
#define RESPOND "luna://com.webos.service.tvpower/power/responseScreenSaverRequest"

/* libhelpers.so.2 has no public header; layout as in SDL-webOS (SDL_webos_helpers_sym.h) */
typedef struct HContext {
  int (*callback)(void *sh, void *reply, struct HContext *ctx);
  void *userdata;
  void *unknown;
  int multiple; /* 1: subscription */
  int pub;      /* 1: public bus */
  unsigned long ret_token;
} HContext;

static int (*luna_call)(const char *uri, const char *payload, HContext *ctx);
static const char *(*luna_message)(void *reply);
static const char *client, *flag_file;

#define LOG(...) (fprintf(stderr, "[webfox-screensaver] " __VA_ARGS__), fputc('\n', stderr))

/* copies the JSON value of "timestamp" as it is (a string with its quotes, or a number); 0 if there is none */
static int timestamp_of(const char *msg, char *out, size_t size) {
  const char *p = strstr(msg, "\"timestamp\"");
  size_t n;
  if (!p) return 0;
  p += strlen("\"timestamp\"");
  p += strspn(p, " \t\r\n");
  if (*p++ != ':') return 0;
  p += strspn(p, " \t\r\n");
  if (*p == '"') {
    n = strcspn(p + 1, "\"\\");
    if (p[1 + n] != '"') return 0;
    n += 2;
  } else {
    n = strspn(p, "0123456789.");
  }
  if (n == 0 || n >= size) return 0;
  memcpy(out, p, n);
  out[n] = 0;
  return 1;
}

static int on_message(void *sh, void *reply, HContext *ctx) {
  static HContext answer; /* one-shot calls; libhelpers may write to it after the call returns */
  static int first = 1;
  const char *msg = luna_message(reply);
  char ts[64], payload[512];
  int video, ret;
  (void)sh;
  (void)ctx;
  if (!msg) return 1;
  if (first) LOG("registered: %.200s", msg);
  first = 0;
  if (!timestamp_of(msg, ts, sizeof ts)) return 1;
  video = access(flag_file, F_OK) == 0;
  snprintf(payload, sizeof payload, "{\"clientName\":\"%s\",\"ack\":%s,\"timestamp\":%s}", client,
           video ? "false" : "true", ts);
  memset(&answer, 0, sizeof answer);
  answer.pub = 1;
  ret = luna_call(RESPOND, payload, &answer);
  LOG("the TV asks (%.120s): %s%s", msg, video ? "no, a video plays" : "yes", ret ? ", answer failed" : "");
  return 1;
}

static void run(void) {
  static HContext subscription;
  char payload[256];
  int ret;
  void *lib = dlopen("libhelpers.so.2", RTLD_NOW);
  if (!lib) {
    LOG("not available: %s", dlerror());
    return;
  }
  *(void **)&luna_call = dlsym(lib, "HLunaServiceCall");
  *(void **)&luna_message = dlsym(lib, "HLunaServiceMessage");
  if (!luna_call || !luna_message) {
    LOG("not available: libhelpers.so.2 without HLunaServiceCall/HLunaServiceMessage");
    return;
  }
  snprintf(payload, sizeof payload, "{\"subscribe\":true,\"clientName\":\"%s\"}", client);
  subscription.callback = on_message;
  subscription.multiple = 1;
  subscription.pub = 1;
  if ((ret = luna_call(REGISTER, payload, &subscription)) != 0) {
    LOG("registration failed: %d", ret);
    return;
  }
  for (;;) pause();
}

pid_t screensaver_start(const char *appid, const char *flag) {
  pid_t parent = getpid(), pid;
  unlink(flag); /* left over from a crash */
  if (appid[strspn(appid, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_")]) return -1;
  pid = fork();
  if (pid != 0) return pid;
  prctl(PR_SET_PDEATHSIG, SIGKILL);
  prctl(PR_SET_NAME, "webfox-saver");
  if (getppid() != parent) _exit(0);
  client = appid;
  flag_file = flag;
  run();
  _exit(1);
}
