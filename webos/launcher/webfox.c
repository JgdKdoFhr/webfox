/* webfox launcher for webOS: the IPK's "main". Sets up the environment for GTK/Wayland in the app jail,
 * picks a writable profile directory and execs Firefox. Log: /tmp/webfox.log (previous run: /tmp/webfox.log.1)
 *
 * App layout:  bin/webfox (this)   firefox/ (Firefox dist)   lib/ (bundled GTK stack)   share/ (schemas, ...)
 *
 * SPDX-License-Identifier: MPL-2.0
 */
#define _GNU_SOURCE
#include <errno.h>
#include <stdarg.h>
#include <fcntl.h>
#include <libgen.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "screensaver.h"
#include "videoplayer.h"

/* exists while a video plays; /tmp is RAM on the TV */
#define VIDEO_FLAG "/tmp/webfox.video"

static void logmsg(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void logmsg(const char *fmt, ...) {
  va_list ap;
  time_t t = time(NULL);
  char ts[32];
  strftime(ts, sizeof ts, "%H:%M:%S", localtime(&t));
  fprintf(stderr, "[webfox %s] ", ts);
  va_start(ap, fmt);
  vfprintf(stderr, fmt, ap);
  va_end(ap);
  fputc('\n', stderr);
}

static int mkdirs(const char *path) {
  char tmp[PATH_MAX];
  snprintf(tmp, sizeof tmp, "%s", path);
  for (char *p = tmp + 1; *p; p++) {
    if (*p == '/') {
      *p = 0;
      mkdir(tmp, 0700);
      *p = '/';
    }
  }
  return mkdir(tmp, 0700) == 0 || errno == EEXIST ? 0 : -1;
}

static int writable_dir(const char *path) {
  char probe[PATH_MAX];
  int fd;
  if (mkdirs(path) != 0) return 0;
  snprintf(probe, sizeof probe, "%s/.write-test", path);
  fd = open(probe, O_CREAT | O_WRONLY | O_TRUNC, 0600);
  if (fd < 0) return 0;
  close(fd);
  unlink(probe);
  return 1;
}

/* set by tools/package-webos.sh */
#ifndef WEBFOX_VERSION
#define WEBFOX_VERSION "dev"
#endif
#ifndef WEBFOX_COMMIT
#define WEBFOX_COMMIT "unknown"
#endif
#ifndef FIREFOX_ESR_VERSION
#define FIREFOX_ESR_VERSION "unknown"
#endif

int main(int argc, char **argv) {
  char exe[PATH_MAX], base[PATH_MAX], p[PATH_MAX], home[PATH_MAX] = "";
  const char *appid = getenv("APPID") ? getenv("APPID") : "io.github.jgdkdofhr.webfox";
  ssize_t n;

  /* keep the previous run's log: after a crash the app is usually started again right away */
  rename("/tmp/webfox.log", "/tmp/webfox.log.1");
  int fd = open("/tmp/webfox.log", O_CREAT | O_WRONLY | O_TRUNC, 0644);
  if (fd >= 0) {
    dup2(fd, 1);
    dup2(fd, 2);
    close(fd);
  }
  setvbuf(stderr, NULL, _IOLBF, 0);

  n = readlink("/proc/self/exe", exe, sizeof exe - 1);
  if (n <= 0) {
    logmsg("readlink /proc/self/exe failed");
    return 1;
  }
  exe[n] = 0;
  snprintf(base, sizeof base, "%s", dirname(dirname(exe)));
  logmsg("webfox %s (%s), Firefox ESR %s", WEBFOX_VERSION, WEBFOX_COMMIT, FIREFOX_ESR_VERSION);
  logmsg("start appid=%s base=%s uid=%d gid=%d HOME=%s", appid, base, (int)getuid(), (int)getgid(),
         getenv("HOME") ? getenv("HOME") : "(unset)");

  /* profile + caches: first writable candidate (persistent ones first, /tmp is lost on reboot) */
  {
    char cands[4][PATH_MAX];
    snprintf(cands[0], PATH_MAX, "/media/developer/apps/usr/palm/applications/%s/.data", appid);
    snprintf(cands[1], PATH_MAX, "/media/developer/temp/%s", appid);
    snprintf(cands[2], PATH_MAX, "%s/.webfox", getenv("HOME") ? getenv("HOME") : "/nonexistent");
    snprintf(cands[3], PATH_MAX, "/tmp/%s", appid);
    for (int i = 0; i < 4; i++) {
      int ok = writable_dir(cands[i]);
      logmsg("data dir candidate %s: %s", cands[i], ok ? "writable" : "no");
      if (ok) {
        snprintf(home, sizeof home, "%s", cands[i]);
        break;
      }
    }
    if (!*home) {
      logmsg("no writable data dir");
      return 1;
    }
  }
  setenv("HOME", home, 1);
  snprintf(p, sizeof p, "%s/cache", home);
  mkdirs(p);
  setenv("XDG_CACHE_HOME", p, 1);
  snprintf(p, sizeof p, "%s/config", home);
  mkdirs(p);
  setenv("XDG_CONFIG_HOME", p, 1);
  /* /tmp is tmpfs (RAM) on the TV: Firefox's temporary files (the media cache of progressive video, memory reports)
   * go to the data directory on flash instead */
  snprintf(p, sizeof p, "%s/tmp", home);
  mkdirs(p);
  setenv("TMPDIR", p, 1);

  if (!getenv("XDG_RUNTIME_DIR")) setenv("XDG_RUNTIME_DIR", "/tmp/xdg", 1);
  /* No window decorations: Firefox's client-side titlebar re-creates the toplevel GdkWindow (new wl_surface) after
   * the direct-surface mode has taken over the first one -> the TV shows the new, empty surface (black screen). */
  setenv("MOZ_GTK_TITLEBAR_DECORATION", "none", 0);
  /* webOS doesn't set it (clients use the default socket); Firefox requires it */
  if (!getenv("WAYLAND_DISPLAY")) setenv("WAYLAND_DISPLAY", "wayland-0", 1);
  setenv("GDK_BACKEND", "wayland", 1);
  setenv("MOZ_ENABLE_WAYLAND", "1", 1);
  setenv("GSETTINGS_BACKEND", "memory", 1);
  snprintf(p, sizeof p, "%s/share/glib-2.0/schemas", base);
  setenv("GSETTINGS_SCHEMA_DIR", p, 1);
  snprintf(p, sizeof p, "%s/share", base);
  setenv("XDG_DATA_DIRS", p, 1);
  /* <app>/etc/gtk-3.0/settings.ini selects webfox's minimal GTK theme (<app>/share/themes/webfox): GTK parses its
   * whole theme twice at every start, and Adwaita is about 200 KB of CSS (#37). settings.ini rather than GTK_THEME,
   * which would pin one colour variant and break Firefox's light/dark theme switch. */
  snprintf(p, sizeof p, "%s/etc", base);
  setenv("XDG_CONFIG_DIRS", p, 1);
  setenv("NO_AT_BRIDGE", "1", 1);
  /* mozjemalloc: each "f" halves the per-arena cache of freed pages (default 1 MiB), so freed memory goes back to
   * the system sooner. Content processes inherit it; the debug env file can override it. */
  setenv("MALLOC_OPTIONS", "ff", 0);
  /* no automatic safe mode after "crashed" startups (see the profile marker above) */
  setenv("MOZ_DISABLE_AUTO_SAFE_MODE", "1", 0);

  /* on-screen keyboard: GTK IM module "webos" (webos/im-module), registered via a cache file */
  {
    char cache[PATH_MAX];
    snprintf(cache, sizeof cache, "%s/immodules.cache", home);
    FILE *f = fopen(cache, "w");
    if (f) {
      fprintf(f, "\"%s/lib/gtk-3.0/3.0.0/immodules/libim-webos.so\"\n"
                 "\"webos\" \"webOS on-screen keyboard\" \"webfox\" \"\" \"*\"\n\n", base);
      fclose(f);
      setenv("GTK_IM_MODULE_FILE", cache, 1);
      setenv("GTK_IM_MODULE", "webos", 1);
    }
  }

  /* first bring-up: the jail has no user namespaces; sandboxing is revisited later */
  setenv("MOZ_DISABLE_CONTENT_SANDBOX", "1", 0);
  setenv("MOZ_DISABLE_GMP_SANDBOX", "1", 0);
  setenv("MOZ_DISABLE_RDD_SANDBOX", "1", 0);
  setenv("MOZ_DISABLE_SOCKET_PROCESS_SANDBOX", "1", 0);
  setenv("MOZ_DISABLE_UTILITY_SANDBOX", "1", 0);
  setenv("MOZ_CRASHREPORTER_DISABLE", "1", 1);
  if (!getenv("MOZ_LOG")) setenv("MOZ_LOG", "Widget:3,WidgetWayland:3", 1);

  /* development hook: extra KEY=VALUE lines (logging, experiments) from the developer-mode temp dir */
  {
    FILE *f = fopen("/media/developer/temp/webfox-debug.env", "r");
    char line[1024];
    while (f && fgets(line, sizeof line, f)) {
      char *eq = strchr(line, '=');
      line[strcspn(line, "\r\n")] = 0;
      if (line[0] == '#' || !eq) continue;
      *eq = 0;
      setenv(line, eq + 1, 1);
      logmsg("debug env: %s=%s", line, eq + 1);
    }
    if (f) fclose(f);
  }

  char profile[PATH_MAX], fx[PATH_MAX];
  snprintf(profile, sizeof profile, "%s/profile", home);
  mkdirs(profile);
  /* webOS runs at most one instance of an app (a relaunch reaches the running one), so a profile lock that exists
   * now is stale - left by an instance the system killed (e.g. on reinstall). Firefox would otherwise wait in its
   * "already running" dialog. */
  {
    char lock[PATH_MAX];
    snprintf(lock, sizeof lock, "%s/lock", profile);
    if (unlink(lock) == 0) logmsg("removed stale profile lock");
    /* the same applies to Firefox's startup-crash marker: TV apps are often closed hard, and Firefox would treat that
     * as a crashed startup (startup cache wiped, safe-mode prompt after a few). webfox issue #34 */
    snprintf(lock, sizeof lock, "%s/.startup-incomplete", profile);
    unlink(lock);
  }
  /* Firefox keeps running cached copies of our chrome code (firefox/webfox) until its caches are purged, and it only
   * purges them by itself when its own build changes: purge once after an update changed that code (#43) */
  {
    char stamp_new[64] = "", stamp_old[64] = "", path[PATH_MAX];
    FILE *f;
    snprintf(path, sizeof path, "%s/firefox/webfox/chrome.stamp", base);
    if ((f = fopen(path, "r"))) {
      if (!fgets(stamp_new, sizeof stamp_new, f)) stamp_new[0] = 0;
      fclose(f);
    }
    snprintf(path, sizeof path, "%s/.webfox-chrome-stamp", profile);
    if ((f = fopen(path, "r"))) {
      if (!fgets(stamp_old, sizeof stamp_old, f)) stamp_old[0] = 0;
      fclose(f);
    }
    if (stamp_new[0] && strcmp(stamp_new, stamp_old) != 0) {
      setenv("MOZ_PURGE_CACHES", "1", 1);
      if ((f = fopen(path, "w"))) {
        fputs(stamp_new, f);
        fclose(f);
      }
      logmsg("chrome code changed: purging startup caches once");
    }
  }
  snprintf(fx, sizeof fx, "%s/firefox/firefox", base);

  char *args[64];
  int a = 0;
  args[a++] = fx;
  args[a++] = "--no-remote";
  args[a++] = "--profile";
  args[a++] = profile;
  /* luna passes the launch parameters as JSON in argv[1]; real URLs are taken as-is */
  for (int i = 1; i < argc && a < 62; i++)
    if (strncmp(argv[i], "http", 4) == 0 || strncmp(argv[i], "about:", 6) == 0 || argv[i][0] == '-')
      args[a++] = argv[i];
  args[a] = NULL;

  for (int i = 0; i < a; i++) logmsg("argv[%d] = %s", i, args[i]);
  setenv("WEBFOX_VIDEO_FLAG", VIDEO_FLAG, 1);
  pid_t saver = screensaver_start(appid, VIDEO_FLAG);
  /* hardware video (#47): Firefox uses it only with media.webos.hwvideo.enabled */
  snprintf(p, sizeof p, "%s/video.sock", home);
  pid_t player = videoplayer_start(appid, p);
  if (player > 0) setenv("WEBFOX_VIDEO_SOCKET", p, 1);
  /* run Firefox as a child so that its end (exit code / signal) shows up in the log */
  pid_t pid = fork();
  if (pid == 0) {
    execv(fx, args);
    logmsg("execv %s failed: %s", fx, strerror(errno));
    _exit(127);
  }
  if (pid < 0) {
    logmsg("fork failed: %s", strerror(errno));
    return 1;
  }
  int status;
  while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {
  }
  if (saver > 0) kill(saver, SIGKILL);
  if (player > 0) kill(player, SIGKILL);
  unlink(VIDEO_FLAG);
  if (WIFEXITED(status))
    logmsg("firefox exited with code %d", WEXITSTATUS(status));
  else if (WIFSIGNALED(status))
    logmsg("firefox killed by signal %d (%s)%s", WTERMSIG(status), strsignal(WTERMSIG(status)),
           WCOREDUMP(status) ? ", core dumped" : "");
  return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
