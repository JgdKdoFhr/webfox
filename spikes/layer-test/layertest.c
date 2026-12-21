/* Spike: how does LG's compositor (LSM) treat a surface-group layer?
 * Questions (see the webOS popup-layer plan):
 *   a) is a full-window ARGB layer with alpha 0 outside some rects BLENDED over the root (not black)?
 *   b) does the layer's input region pass clicks outside it through to the root?
 *   c) is the wl_shell set_transient offset (100,100) honoured (rects shifted) or ignored?
 *   d) does the root keep getting frame callbacks while a full-window layer is on top (moving bar keeps moving)?
 *   e) detach + new get_shell_surface + attach again (popup hide/show cycle) - accepted or protocol error?
 * Everything goes to /tmp/layertest.log. Runs ~120 s, then exits. Links only against the TV's own libraries.
 */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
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

static FILE *logf_;
static double t0;
static double now(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec + ts.tv_nsec / 1e9;
}
static void logmsg(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  fprintf(logf_, "[%6.2f] ", now() - t0);
  vfprintf(logf_, fmt, ap);
  fputc('\n', logf_);
  fflush(logf_);
  va_end(ap);
}

static struct wl_display *dpy;
static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell;
static struct wl_webos_surface_group_compositor *group_compositor;
static struct wl_surface *root, *layer;
static struct wl_shell_surface *root_ss, *layer_ss;
static struct wl_webos_shell_surface *root_wss;
static struct wl_webos_surface_group *group;
static uint32_t *root_px, *layer_px;
static struct wl_buffer *root_buf, *layer_buf;
static int frames, layer_attached;

/* ---- shm ---------------------------------------------------------------------------------------- */
static struct wl_buffer *make_buffer(uint32_t **px) {
  char path[] = "/tmp/xdg/layertest-XXXXXX";
  int fd = mkstemp(path);
  if (fd < 0) {
    strcpy(path, "/tmp/layertest-XXXXXX");
    fd = mkstemp(path);
  }
  unlink(path);
  if (fd < 0 || ftruncate(fd, W * H * 4) < 0) {
    logmsg("shm file failed: %s", strerror(errno));
    exit(1);
  }
  *px = mmap(NULL, W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, W * H * 4);
  struct wl_buffer *b = wl_shm_pool_create_buffer(pool, 0, W, H, W * 4, WL_SHM_FORMAT_ARGB8888);
  wl_shm_pool_destroy(pool);
  close(fd);
  return b;
}
static void fill(uint32_t *px, int x, int y, int w, int h, uint32_t argb) {
  for (int j = y; j < y + h; j++)
    for (int i = x; i < x + w; i++) px[j * W + i] = argb;
}

/* ---- root: animated bar driven by frame callbacks ---------------------------------------------- */
static void frame_done(void *d, struct wl_callback *cb, uint32_t t);
static const struct wl_callback_listener frame_listener = {frame_done};
static void draw_root(void) {
  static int pos;
  fill(root_px, 0, 0, W, H, 0xff102040);                         /* dark blue, opaque */
  for (int x = 0; x < W; x += 120) fill(root_px, x, 0, 2, H, 0xff304878);  /* grid */
  for (int y = 0; y < H; y += 120) fill(root_px, 0, y, W, 2, 0xff304878);
  fill(root_px, pos, 0, 60, H, 0xffffffff);                      /* moving white bar */
  pos = (pos + 12) % (W - 60);
  wl_surface_attach(root, root_buf, 0, 0);
  wl_surface_damage(root, 0, 0, W, H);
  struct wl_callback *cb = wl_surface_frame(root);
  wl_callback_add_listener(cb, &frame_listener, NULL);
  wl_surface_commit(root);
}
static void frame_done(void *d, struct wl_callback *cb, uint32_t t) {
  wl_callback_destroy(cb);
  frames++;
  draw_root();
}

/* ---- layer ------------------------------------------------------------------------------------- */
static void ss_ping(void *d, struct wl_shell_surface *s, uint32_t serial) { wl_shell_surface_pong(s, serial); }
static void ss_configure(void *d, struct wl_shell_surface *s, uint32_t edges, int32_t w, int32_t h) {
  logmsg("wl_shell configure for %s: %dx%d edges %u", (const char *)d, w, h, edges);
}
static void ss_popup_done(void *d, struct wl_shell_surface *s) { logmsg("popup_done for %s", (const char *)d); }
static const struct wl_shell_surface_listener ss_listener = {ss_ping, ss_configure, ss_popup_done};

static void attach_layer(const char *why) {
  layer_ss = wl_shell_get_shell_surface(shell, layer);
  wl_shell_surface_add_listener(layer_ss, &ss_listener, "layer");
  wl_shell_surface_set_transient(layer_ss, root, 100, 100, WL_SHELL_SURFACE_TRANSIENT_INACTIVE);
  wl_webos_surface_group_attach_anonymous(group, layer, WL_WEBOS_SURFACE_GROUP_Z_HINT_TOP);
  struct wl_region *r = wl_compositor_create_region(compositor);
  wl_region_add(r, 600, 300, 400, 300);                          /* input only on the red rect */
  wl_surface_set_input_region(layer, r);
  wl_region_destroy(r);
  wl_surface_attach(layer, layer_buf, 0, 0);
  wl_surface_damage(layer, 0, 0, W, H);
  wl_surface_commit(layer);
  layer_attached = 1;
  logmsg("layer attached (%s): red opaque rect @600,300 400x300 (input region), green 50%% @1100,300 300x300, "
         "transient offset 100,100", why);
}
static void detach_layer(void) {
  wl_surface_attach(layer, NULL, 0, 0);                          /* unmap first, then leave the group */
  wl_surface_commit(layer);
  wl_webos_surface_group_detach(group, layer);
  wl_shell_surface_destroy(layer_ss);
  layer_ss = NULL;
  layer_attached = 0;
  logmsg("layer detached");
}

/* ---- webOS shell -------------------------------------------------------------------------------- */
static void wss_state(void *d, struct wl_webos_shell_surface *s, uint32_t state) { logmsg("root webOS state %u", state); }
static void wss_pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) { logmsg("root position %d,%d", x, y); }
static void wss_close(void *d, struct wl_webos_shell_surface *s) { logmsg("close requested"); exit(0); }
static void wss_exposed(void *d, struct wl_webos_shell_surface *s, struct wl_array *rects) {}
static void wss_about(void *d, struct wl_webos_shell_surface *s, uint32_t state) {}
static void wss_addon(void *d, struct wl_webos_shell_surface *s, uint32_t status) {}
static const struct wl_webos_shell_surface_listener wss_listener = {wss_state, wss_pos, wss_close, wss_exposed, wss_about, wss_addon};

/* ---- pointer: which surface, which coordinates --------------------------------------------------- */
static const char *name_of(struct wl_surface *s) { return s == root ? "ROOT" : s == layer ? "LAYER" : "other"; }
static struct wl_surface *focus;
static double last_motion_log;
static void p_enter(void *d, struct wl_pointer *p, uint32_t serial, struct wl_surface *s, wl_fixed_t x, wl_fixed_t y) {
  focus = s;
  logmsg("pointer ENTER %s at %.0f,%.0f", name_of(s), wl_fixed_to_double(x), wl_fixed_to_double(y));
}
static void p_leave(void *d, struct wl_pointer *p, uint32_t serial, struct wl_surface *s) {
  logmsg("pointer LEAVE %s", name_of(s));
  focus = NULL;
}
static void p_motion(void *d, struct wl_pointer *p, uint32_t t, wl_fixed_t x, wl_fixed_t y) {
  if (now() - last_motion_log > 0.5) {
    last_motion_log = now();
    logmsg("pointer motion on %s at %.0f,%.0f", name_of(focus), wl_fixed_to_double(x), wl_fixed_to_double(y));
  }
}
static void p_button(void *d, struct wl_pointer *p, uint32_t serial, uint32_t t, uint32_t b, uint32_t st) {
  logmsg("pointer BUTTON %u %s on %s", b, st ? "press" : "release", name_of(focus));
}
static void p_axis(void *d, struct wl_pointer *p, uint32_t t, uint32_t a, wl_fixed_t v) {}
static const struct wl_pointer_listener p_listener = {p_enter, p_leave, p_motion, p_button, p_axis};
static void seat_caps(void *d, struct wl_seat *seat, uint32_t caps) {
  if (caps & WL_SEAT_CAPABILITY_POINTER) {
    struct wl_pointer *p = wl_seat_get_pointer(seat);
    wl_pointer_add_listener(p, &p_listener, NULL);
    logmsg("seat %p: pointer", (void *)seat);
  }
}
static void seat_name(void *d, struct wl_seat *s, const char *n) {}
static const struct wl_seat_listener seat_listener = {seat_caps, seat_name};

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_surface_group_compositor"))
    group_compositor = wl_registry_bind(r, name, &wl_webos_surface_group_compositor_interface, 1);
  else if (!strcmp(iface, "wl_seat")) {
    struct wl_seat *seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    wl_seat_add_listener(seat, &seat_listener, NULL);
  }
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

int main(void) {
  const char *appid = getenv("APPID") ? getenv("APPID") : "org.webfox.layertest";
  logf_ = fopen("/tmp/layertest.log", "w");
  if (!logf_) logf_ = stderr;
  t0 = now();
  dpy = wl_display_connect(NULL);
  if (!dpy) {
    logmsg("no wayland display");
    return 1;
  }
  struct wl_registry *reg = wl_display_get_registry(dpy);
  wl_registry_add_listener(reg, &reg_listener, NULL);
  wl_display_roundtrip(dpy);
  wl_display_roundtrip(dpy);
  logmsg("appid=%s compositor=%p shm=%p shell=%p webos_shell=%p group_compositor=%p", appid, (void *)compositor,
         (void *)shm, (void *)shell, (void *)webos_shell, (void *)group_compositor);
  if (!compositor || !shm || !shell || !webos_shell || !group_compositor) return 1;

  root = wl_compositor_create_surface(compositor);
  root_ss = wl_shell_get_shell_surface(shell, root);
  wl_shell_surface_add_listener(root_ss, &ss_listener, "root");
  wl_shell_surface_set_toplevel(root_ss);
  root_wss = wl_webos_shell_get_shell_surface(webos_shell, root);
  wl_webos_shell_surface_add_listener(root_wss, &wss_listener, NULL);
  wl_webos_shell_surface_set_property(root_wss, "appId", appid);
  wl_webos_shell_surface_set_property(root_wss, "displayAffinity", "0");
  wl_webos_shell_surface_set_state(root_wss, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);

  root_buf = make_buffer(&root_px);
  layer_buf = make_buffer(&layer_px);
  memset(layer_px, 0, W * H * 4);                                /* fully transparent */
  fill(layer_px, 600, 300, 400, 300, 0xffe02020);                /* opaque red */
  fill(layer_px, 1100, 300, 300, 300, 0x80008000);               /* 50% green, premultiplied */
  draw_root();

  char gname[128];
  snprintf(gname, sizeof gname, "%s:layertest", appid);
  group = wl_webos_surface_group_compositor_create_surface_group(group_compositor, root, gname);
  wl_webos_surface_group_allow_anonymous_layers(group, 1);
  layer = wl_compositor_create_surface(compositor);
  logmsg("root surface up, group '%s' created", gname);

  int stage = 0, last_frames = 0;
  double last_report = now();
  while (now() - t0 < 120) {
    /* poll with a timeout: the stages must advance even if the root stops getting frame callbacks */
    wl_display_dispatch_pending(dpy);
    wl_display_flush(dpy);
    struct pollfd pfd = {wl_display_get_fd(dpy), POLLIN, 0};
    if (poll(&pfd, 1, 100) > 0 && wl_display_dispatch(dpy) < 0) {
      logmsg("DISPATCH ERROR: %s (protocol error %d)", strerror(errno), wl_display_get_error(dpy));
      return 1;
    }
    double t = now() - t0;
    if (stage == 0 && t > 3) { attach_layer("first"); stage = 1; }
    if (stage == 1 && t > 60) { detach_layer(); stage = 2; }
    if (stage == 2 && t > 63) { attach_layer("re-attach with a new wl_shell_surface"); stage = 3; }
    if (now() - last_report > 2) {
      logmsg("root frames/s: %.1f (layer %s)", (frames - last_frames) / (now() - last_report),
             layer_attached ? "attached" : "not attached");
      last_frames = frames;
      last_report = now();
    }
  }
  logmsg("done");
  return 0;
}
