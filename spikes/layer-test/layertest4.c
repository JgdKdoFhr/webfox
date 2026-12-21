/* Spike 4: which popup-layer setup keeps keyboard focus on the root?
 * EGL-free root (SHM, opaque blue) in a surface group; for each variant a layer is shown for 4 s, then hidden:
 *   V1 wl_shell_surface + set_transient(INACTIVE) + attach_anonymous     (current GDK patch)
 *   V2 attach_anonymous only, no shell surface
 *   V3 wl_shell_surface + set_transient(flags 0) + attach_anonymous
 *   V4 wl_shell_surface + set_toplevel + attach_anonymous
 *   V5 like V1, with an input region limited to the popup rect (like GDK)
 *   V6 like V1, but the first buffer is attached 150 ms after shell surface + group attach were committed (like
 *      Firefox: Gtk+ maps the window, the renderer commits later)
 *   V7 V5 + V6
 * Logged: wl_keyboard enter/leave (which surface), layer frame callbacks (= the layer is painted).
 * Log: /tmp/layertest4.log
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
static FILE *lf;
static double t0;
static double now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return ts.tv_sec + ts.tv_nsec / 1e9; }
static void logmsg(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); fprintf(lf, "[%6.2f] ", now() - t0); vfprintf(lf, fmt, ap); fputc('\n', lf); fflush(lf); va_end(ap);
}
static struct wl_compositor *compositor; static struct wl_shm *shm; static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell; static struct wl_webos_surface_group_compositor *gc;
static struct wl_surface *root, *layer;
static const char *name_of(struct wl_surface *s) { return s == root ? "ROOT" : s == layer ? "LAYER" : s ? "other" : "null"; }

static void kb_keymap(void *d, struct wl_keyboard *k, uint32_t f, int32_t fd, uint32_t sz) { close(fd); }
static void kb_enter(void *d, struct wl_keyboard *k, uint32_t serial, struct wl_surface *s, struct wl_array *keys) {
  logmsg("seat %ld keyboard ENTER %s", (long)(intptr_t)d, name_of(s));
}
static void kb_leave(void *d, struct wl_keyboard *k, uint32_t serial, struct wl_surface *s) {
  logmsg("seat %ld keyboard LEAVE %s", (long)(intptr_t)d, name_of(s));
}
static void kb_key(void *d, struct wl_keyboard *k, uint32_t serial, uint32_t time, uint32_t key, uint32_t state) {
  logmsg("seat %ld key %u %u", (long)(intptr_t)d, key, state);
}
static void kb_mods(void *d, struct wl_keyboard *k, uint32_t serial, uint32_t a, uint32_t b, uint32_t c, uint32_t g) {}
static const struct wl_keyboard_listener kb_listener = {kb_keymap, kb_enter, kb_leave, kb_key, kb_mods};
static int nseats;
static void seat_caps(void *d, struct wl_seat *seat, uint32_t caps) {
  if (caps & WL_SEAT_CAPABILITY_KEYBOARD) wl_keyboard_add_listener(wl_seat_get_keyboard(seat), &kb_listener, d);
}
static const struct wl_seat_listener seat_listener = {seat_caps};

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_surface_group_compositor")) gc = wl_registry_bind(r, name, &wl_webos_surface_group_compositor_interface, 1);
  else if (!strcmp(iface, "wl_seat")) {
    struct wl_seat *s = wl_registry_bind(r, name, &wl_seat_interface, 1);
    wl_seat_add_listener(s, &seat_listener, (void *)(intptr_t)nseats++);
  }
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};
static void ss_ping(void *d, struct wl_shell_surface *s, uint32_t serial) { wl_shell_surface_pong(s, serial); }
static void ss_conf(void *d, struct wl_shell_surface *s, uint32_t e, int32_t w, int32_t h) {}
static void ss_done(void *d, struct wl_shell_surface *s) {}
static const struct wl_shell_surface_listener ss_listener = {ss_ping, ss_conf, ss_done};
static void ws_state(void *d, struct wl_webos_shell_surface *s, uint32_t st) { logmsg("root state %u", st); }
static void ws_pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) {}
static void ws_close(void *d, struct wl_webos_shell_surface *s) { exit(0); }
static void ws_exposed(void *d, struct wl_webos_shell_surface *s, struct wl_array *r) {}
static void ws_about(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static void ws_addon(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static const struct wl_webos_shell_surface_listener ws_listener = {ws_state, ws_pos, ws_close, ws_exposed, ws_about, ws_addon};

static int frames;
static void frame_done(void *d, struct wl_callback *cb, uint32_t t);
static const struct wl_callback_listener frame_listener = {frame_done};
static int layer_shown;
static void frame_done(void *d, struct wl_callback *cb, uint32_t t) {
  wl_callback_destroy(cb);
  frames++;
  if (layer_shown) {                                   /* keep requesting while shown: counts paints */
    wl_callback_add_listener(wl_surface_frame(layer), &frame_listener, NULL);
    wl_surface_damage(layer, 300, 300, 10, 10);
    wl_surface_attach(layer, (struct wl_buffer *)d, 0, 0);
    wl_surface_commit(layer);
  }
}
static struct wl_buffer *buffer(uint32_t fill, uint32_t rect) {
  char path[] = "/tmp/xdg/lt4-XXXXXX"; int fd = mkstemp(path); unlink(path);
  if (fd < 0 || ftruncate(fd, W * H * 4) < 0) exit(1);
  uint32_t *px = mmap(NULL, W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  for (int i = 0; i < W * H; i++) px[i] = fill;
  if (rect) for (int y = 300; y < 600; y++) for (int x = 300; x < 650; x++) px[y * W + x] = rect;
  struct wl_shm_pool *p = wl_shm_create_pool(shm, fd, W * H * 4);
  struct wl_buffer *b = wl_shm_pool_create_buffer(p, 0, W, H, W * 4, WL_SHM_FORMAT_ARGB8888);
  wl_shm_pool_destroy(p); close(fd); return b;
}
static void run(struct wl_display *dpy, double secs) {
  double end = now() + secs;
  while (now() < end) { wl_display_dispatch_pending(dpy); wl_display_flush(dpy); wl_display_roundtrip(dpy); usleep(20000); }
}
int main(void) {
  lf = fopen("/tmp/layertest4.log", "w"); t0 = now();
  struct wl_display *dpy = wl_display_connect(NULL);
  struct wl_registry *reg = wl_display_get_registry(dpy);
  wl_registry_add_listener(reg, &reg_listener, NULL);
  wl_display_roundtrip(dpy); wl_display_roundtrip(dpy);
  logmsg("%d seats", nseats);
  root = wl_compositor_create_surface(compositor);
  struct wl_shell_surface *rss = wl_shell_get_shell_surface(shell, root);
  wl_shell_surface_add_listener(rss, &ss_listener, NULL);
  wl_shell_surface_set_toplevel(rss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(webos_shell, root);
  wl_webos_shell_surface_add_listener(ws, &ws_listener, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", getenv("APPID") ? getenv("APPID") : "org.webfox.layertest");
  wl_webos_shell_surface_set_property(ws, "displayAffinity", "0");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  wl_surface_attach(root, buffer(0xff102050, 0), 0, 0);
  wl_surface_damage(root, 0, 0, W, H);
  wl_surface_commit(root);
  struct wl_webos_surface_group *group = wl_webos_surface_group_compositor_create_surface_group(gc, root, "org.webfox.layertest:lt4");
  wl_webos_surface_group_allow_anonymous_layers(group, 1);
  layer = wl_compositor_create_surface(compositor);
  struct wl_buffer *lb = buffer(0x00000000, 0xffe02020);
  run(dpy, 4);
  for (int v = 1; v <= 7; v++) {
    struct wl_shell_surface *ss = NULL;
    logmsg("--- V%d show", v);
    if (v != 2) {
      ss = wl_shell_get_shell_surface(shell, layer);
      wl_shell_surface_add_listener(ss, &ss_listener, NULL);
      if (v == 1 || v >= 5) wl_shell_surface_set_transient(ss, root, 0, 0, WL_SHELL_SURFACE_TRANSIENT_INACTIVE);
      if (v == 3) wl_shell_surface_set_transient(ss, root, 0, 0, 0);
      if (v == 4) wl_shell_surface_set_toplevel(ss);
    }
    wl_webos_surface_group_attach_anonymous(group, layer, WL_WEBOS_SURFACE_GROUP_Z_HINT_TOP);
    struct wl_region *ir = wl_compositor_create_region(compositor);
    if (v == 5 || v == 7) wl_region_add(ir, 300, 300, 350, 300);
    else wl_region_add(ir, 0, 0, W, H);
    wl_surface_set_input_region(layer, ir);
    wl_region_destroy(ir);
    if (v == 6 || v == 7) {
      wl_surface_commit(layer);
      run(dpy, 0.15);
      logmsg("    first buffer now");
    }
    frames = 0; layer_shown = 1;
    wl_callback_add_listener(wl_surface_frame(layer), &frame_listener, lb);
    wl_surface_attach(layer, lb, 0, 0);
    wl_surface_damage(layer, 0, 0, W, H);
    wl_surface_commit(layer);
    run(dpy, 4);
    layer_shown = 0;
    logmsg("--- V%d hide (layer frame callbacks while shown: %d)", v, frames);
    wl_surface_attach(layer, NULL, 0, 0);
    wl_surface_commit(layer);
    wl_webos_surface_group_detach(group, layer);
    if (ss) wl_shell_surface_destroy(ss);
    run(dpy, 3);
  }
  logmsg("done");
  return 0;
}
