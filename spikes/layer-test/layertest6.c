/* Spike 6: LSM surface-group z-order list bug (luna-surfacemanager webossurfacegroup.cpp).
 * attach_anonymous adds an entry on every call; detach from the group OWNER is refused; destroying a surface
 * removes only one of its entries; the next attach_anonymous sorts the list and dereferences the stale ones.
 * Mode from /media/developer/temp/layertest.mode:
 *   F  fixed: layers attach/detach through a non-owner handle from get_surface_group (balanced entries)
 *   B  bug: layers attach/detach through the owner handle (as GDK did); expected to crash the compositor
 * Sequence: S shown+hidden 3x, S destroyed, then T shown (2 commits), hidden. Log: /tmp/layertest6.log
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
#include <wayland-webos-surface-group-client-protocol.h>

#define W 1920
#define H 1080
/* the TV's opcode for wl_webos_surface_group.destroy (the SDK header has 5 = focus_owner on the TV) */
#define TV_GROUP_DESTROY 7
static FILE *lf;
static double t0;
static double now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return ts.tv_sec + ts.tv_nsec / 1e9; }
static void logmsg(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); fprintf(lf, "[%6.2f] ", now() - t0); vfprintf(lf, fmt, ap); fputc('\n', lf); fflush(lf); va_end(ap);
}
static struct wl_compositor *compositor; static struct wl_shm *shm; static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell; static struct wl_webos_surface_group_compositor *gc;
static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_surface_group_compositor")) gc = wl_registry_bind(r, name, &wl_webos_surface_group_compositor_interface, 1);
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
static const struct wl_webos_shell_surface_listener ws_listener = {ws_state, ws_pos, ws_close, ws_exposed, ws_about, ws_addon};

static struct wl_display *dpy;
static struct wl_surface *root;
static struct wl_webos_surface_group *handle;   /* owner (B) or non-owner (F) */
static struct wl_buffer *layer_buf, *layer_buf2;
static struct wl_shell_surface *show(struct wl_surface *s, int commits) {
  struct wl_shell_surface *ss = wl_shell_get_shell_surface(shell, s);
  wl_shell_surface_add_listener(ss, &ss_listener, NULL);
  wl_shell_surface_set_transient(ss, root, 0, 0, WL_SHELL_SURFACE_TRANSIENT_INACTIVE);
  wl_webos_surface_group_attach_anonymous(handle, s, WL_WEBOS_SURFACE_GROUP_Z_HINT_TOP);
  for (int i = 0; i < commits; i++) {
    wl_surface_attach(s, i & 1 ? layer_buf2 : layer_buf, 0, 0);
    wl_surface_damage(s, 0, 0, W, H);
    wl_surface_commit(s);
    wl_display_roundtrip(dpy);
    usleep(20000);
  }
  return ss;
}
static void hide(struct wl_surface *s, struct wl_shell_surface *ss) {
  wl_surface_attach(s, NULL, 0, 0);
  wl_surface_commit(s);
  wl_webos_surface_group_detach(handle, s);
  wl_shell_surface_destroy(ss);
  wl_display_roundtrip(dpy);
}
static struct wl_buffer *buffer(uint32_t fill, uint32_t rect, int x0) {
  char path[] = "/tmp/xdg/lt6-XXXXXX"; int fd = mkstemp(path); unlink(path);
  if (fd < 0 || ftruncate(fd, W * H * 4) < 0) exit(1);
  uint32_t *px = mmap(NULL, W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  for (int i = 0; i < W * H; i++) px[i] = fill;
  if (rect) for (int y = 300; y < 600; y++) for (int x = x0; x < x0 + 350; x++) px[y * W + x] = rect;
  struct wl_shm_pool *p = wl_shm_create_pool(shm, fd, W * H * 4);
  struct wl_buffer *b = wl_shm_pool_create_buffer(p, 0, W, H, W * 4, WL_SHM_FORMAT_ARGB8888);
  wl_shm_pool_destroy(p); close(fd); return b;
}
int main(void) {
  char mode = 'F';
  FILE *mf = fopen("/media/developer/temp/layertest.mode", "r");
  if (mf) { int c = fgetc(mf); if (c == 'F' || c == 'B') mode = c; fclose(mf); }
  lf = fopen("/tmp/layertest6.log", "w"); t0 = now();
  logmsg("mode %c", mode);
  dpy = wl_display_connect(NULL);
  struct wl_registry *reg = wl_display_get_registry(dpy);
  wl_registry_add_listener(reg, &reg_listener, NULL);
  wl_display_roundtrip(dpy);
  const char *appid = getenv("APPID") ? getenv("APPID") : "org.webfox.layertest";
  root = wl_compositor_create_surface(compositor);
  struct wl_shell_surface *rss = wl_shell_get_shell_surface(shell, root);
  wl_shell_surface_add_listener(rss, &ss_listener, NULL);
  wl_shell_surface_set_toplevel(rss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(webos_shell, root);
  wl_webos_shell_surface_add_listener(ws, &ws_listener, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", appid);
  wl_webos_shell_surface_set_property(ws, "displayAffinity", "0");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  wl_surface_attach(root, buffer(0xff102050, 0, 0), 0, 0);
  wl_surface_damage(root, 0, 0, W, H);
  wl_surface_commit(root);
  char name[96]; snprintf(name, sizeof name, "%s:lt6:%d", appid, (int)getpid());
  struct wl_webos_surface_group *owner = wl_webos_surface_group_compositor_create_surface_group(gc, root, name);
  wl_webos_surface_group_allow_anonymous_layers(owner, 1);
  handle = owner;
  if (mode == 'F') handle = wl_webos_surface_group_compositor_get_surface_group(gc, name);
  layer_buf = buffer(0x00000000, 0xffe02020, 300);
  layer_buf2 = buffer(0x00000000, 0xffe0c020, 300);
  struct wl_buffer *tbuf = buffer(0x00000000, 0xff20c020, 900);
  wl_display_roundtrip(dpy);
  sleep(2);

  for (int round = 1; round <= 3; round++) {
    struct wl_surface *S = wl_compositor_create_surface(compositor);
    for (int i = 0; i < 3; i++) {                     /* the same popup shown and hidden 3 times */
      struct wl_shell_surface *ss = show(S, 2);
      usleep(400000);
      hide(S, ss);
      usleep(200000);
    }
    logmsg("round %d: S shown/hidden 3x, destroying S", round);
    wl_surface_destroy(S);
    wl_display_roundtrip(dpy);
    usleep(300000);
    struct wl_surface *T = wl_compositor_create_surface(compositor);
    logmsg("round %d: showing T", round);
    struct wl_shell_surface *tss = wl_shell_get_shell_surface(shell, T);
    wl_shell_surface_add_listener(tss, &ss_listener, NULL);
    wl_shell_surface_set_transient(tss, root, 0, 0, WL_SHELL_SURFACE_TRANSIENT_INACTIVE);
    wl_webos_surface_group_attach_anonymous(handle, T, WL_WEBOS_SURFACE_GROUP_Z_HINT_TOP);
    wl_surface_attach(T, tbuf, 0, 0);
    wl_surface_damage(T, 0, 0, W, H);
    wl_surface_commit(T);
    int rc = wl_display_roundtrip(dpy);
    logmsg("round %d: T shown, roundtrip rc=%d", round, rc);
    if (rc < 0) { logmsg("connection lost"); return 1; }
    usleep(800000);
    hide(T, tss);
    wl_surface_destroy(T);
    wl_display_roundtrip(dpy);
    usleep(300000);
  }
  if (mode == 'F') wl_proxy_marshal((struct wl_proxy *)handle, TV_GROUP_DESTROY);
  logmsg("done");
  return 0;
}
