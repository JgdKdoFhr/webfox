/* Spike 5: does the compositor's CMA (GPU/contiguous memory) use depend on wl_buffer object churn?
 * SHM root 1920x1080, two buffers from one pool, a new frame every 50 ms (full damage), 25 s.
 * Mode from /media/developer/temp/layertest.mode:
 *   R  reuse the same two wl_buffer objects (classic double buffering)
 *   N  like Firefox's WaylandBuffer transactions: a new wl_buffer for every attach, the previous one destroyed
 *      once released
 * CmaFree (from /proc/meminfo) is logged every second. Log: /tmp/layertest5.log
 */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <wayland-webos-shell-client-protocol.h>

#define W 1920
#define H 1080
static FILE *lf;
static double t0;
static double now(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec + ts.tv_nsec / 1e9;
}
static void logmsg(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  fprintf(lf, "[%6.2f] ", now() - t0);
  vfprintf(lf, fmt, ap);
  fputc('\n', lf);
  fflush(lf);
  va_end(ap);
}
static long cma_free_kb(void) {
  FILE *f = fopen("/proc/meminfo", "r");
  char line[128];
  long v = -1;
  while (f && fgets(line, sizeof line, f))
    if (sscanf(line, "CmaFree: %ld", &v) == 1) break;
  if (f) fclose(f);
  return v;
}

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell;
static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};
static void ss_ping(void *d, struct wl_shell_surface *s, uint32_t serial) { wl_shell_surface_pong(s, serial); }
static void ss_conf(void *d, struct wl_shell_surface *s, uint32_t e, int32_t w, int32_t h) {}
static void ss_done(void *d, struct wl_shell_surface *s) {}
static const struct wl_shell_surface_listener ss_listener = {ss_ping, ss_conf, ss_done};
static void ws_state(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static void ws_pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) {}
static void ws_close(void *d, struct wl_webos_shell_surface *s) { exit(0); }
static void ws_exposed(void *d, struct wl_webos_shell_surface *s, struct wl_array *r) {}
static void ws_about(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static void ws_addon(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static const struct wl_webos_shell_surface_listener ws_listener = {ws_state, ws_pos, ws_close, ws_exposed, ws_about,
                                                                   ws_addon};

static struct wl_shm_pool *pool;
struct slot {
  struct wl_buffer *buf;
  int busy;
  int idx;
};
static struct slot slots[2];
static char mode = 'R';
static int created, destroyed;

static void buf_release(void *d, struct wl_buffer *b) {
  struct slot *s = d;
  s->busy = 0;
  if (mode == 'N') { /* Firefox: the transaction is deleted, the next attach creates a new wl_buffer */
    wl_buffer_destroy(b);
    s->buf = NULL;
    destroyed++;
  }
}
static const struct wl_buffer_listener buf_listener = {buf_release};
static struct wl_buffer *new_buffer(int idx) {
  struct wl_buffer *b = wl_shm_pool_create_buffer(pool, idx * W * H * 4, W, H, W * 4, WL_SHM_FORMAT_ARGB8888);
  wl_buffer_add_listener(b, &buf_listener, &slots[idx]);
  created++;
  return b;
}

int main(void) {
  lf = fopen("/tmp/layertest5.log", "w");
  t0 = now();
  FILE *mf = fopen("/media/developer/temp/layertest.mode", "r");
  if (mf) {
    int c = fgetc(mf);
    if (c == 'R' || c == 'N') mode = c;
    fclose(mf);
  }
  logmsg("mode %c, CmaFree %ld MB", mode, cma_free_kb() / 1024);
  struct wl_display *dpy = wl_display_connect(NULL);
  if (!dpy) return 1;
  struct wl_registry *reg = wl_display_get_registry(dpy);
  wl_registry_add_listener(reg, &reg_listener, NULL);
  wl_display_roundtrip(dpy);
  struct wl_surface *root = wl_compositor_create_surface(compositor);
  struct wl_shell_surface *rss = wl_shell_get_shell_surface(shell, root);
  wl_shell_surface_add_listener(rss, &ss_listener, NULL);
  wl_shell_surface_set_toplevel(rss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(webos_shell, root);
  wl_webos_shell_surface_add_listener(ws, &ws_listener, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", getenv("APPID") ? getenv("APPID") : "org.webfox.layertest");
  wl_webos_shell_surface_set_property(ws, "displayAffinity", "0");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);

  char path[] = "/tmp/xdg/lt5-XXXXXX";
  int fd = mkstemp(path);
  unlink(path);
  if (fd < 0 || ftruncate(fd, 2 * W * H * 4) < 0) return 1;
  uint32_t *px = mmap(NULL, 2 * W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  pool = wl_shm_create_pool(shm, fd, 2 * W * H * 4);
  for (int i = 0; i < 2; i++) {
    slots[i].idx = i;
    slots[i].buf = new_buffer(i);
  }

  int frame = 0;
  double last_log = 0, last_frame = 0;
  long min_cma = 1L << 30;
  while (now() - t0 < 25) {
    if (now() - last_frame >= 0.05) {
      struct slot *s = &slots[frame & 1];
      if (!s->busy) {
        last_frame = now();
        uint32_t c = 0xff000000 | ((frame * 4) & 0xff) << 8 | 0x40; /* changing colour */
        for (int i = 0; i < W * H; i += 64) px[s->idx * W * H + i] = c;
        if (!s->buf) s->buf = new_buffer(s->idx);
        wl_surface_attach(root, s->buf, 0, 0);
        wl_surface_damage(root, 0, 0, W, H);
        wl_surface_commit(root);
        s->busy = 1;
        frame++;
      }
    }
    if (now() - last_log >= 1) {
      last_log = now();
      long c = cma_free_kb() / 1024;
      if (c < min_cma) min_cma = c;
      logmsg("frames %d, wl_buffers created %d destroyed %d, CmaFree %ld MB", frame, created, destroyed, c);
    }
    wl_display_flush(dpy);
    wl_display_roundtrip(dpy);
    usleep(5000);
  }
  logmsg("done: min CmaFree %ld MB", min_cma);
  return 0;
}
