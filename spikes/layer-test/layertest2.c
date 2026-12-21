/* Spike 2: reproduce the compositor hang seen with webfox popup layers.
 * Root window rendered with EGL/GLES (like Firefox's GPU WebRender) + full-window SHM layers in a surface group:
 *   phase 1  0-15 s   root only
 *   phase 2 15-35 s   + 1 layer
 *   phase 3 35-55 s   + 3 layers at once
 *   phase 4 55-95 s   attach/detach one layer every 0.5 s with a new wl_shell_surface each time (popups)
 * Log: /tmp/layertest2.log (phase changes, root swaps/s, how long each eglSwapBuffers blocked).
 * Links only against the TV's own libraries.
 */
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <errno.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <wayland-egl.h>
#include <wayland-webos-shell-client-protocol.h>
#include <wayland-webos-surface-group-client-protocol.h>

#define W 1920
#define H 1080
#define NLAYERS 3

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

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell;
static struct wl_webos_surface_group_compositor *group_compositor;
static struct wl_webos_surface_group *group;
static struct wl_surface *root;

struct layer {
  struct wl_surface *surface;
  struct wl_shell_surface *ss;
  struct wl_buffer *buffer;
  int attached;
};
static struct layer layers[NLAYERS];

static void ss_ping(void *d, struct wl_shell_surface *s, uint32_t serial) { wl_shell_surface_pong(s, serial); }
static void ss_configure(void *d, struct wl_shell_surface *s, uint32_t e, int32_t w, int32_t h) {
  logmsg("configure %s %dx%d", (const char *)d, w, h);
}
static void ss_popup_done(void *d, struct wl_shell_surface *s) {}
static const struct wl_shell_surface_listener ss_listener = {ss_ping, ss_configure, ss_popup_done};

static void ws_state(void *d, struct wl_webos_shell_surface *s, uint32_t st) { logmsg("root webOS state %u", st); }
static void ws_pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) {}
static void ws_close(void *d, struct wl_webos_shell_surface *s) { logmsg("close"); exit(0); }
static void ws_exposed(void *d, struct wl_webos_shell_surface *s, struct wl_array *r) {}
static void ws_about(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static void ws_addon(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static const struct wl_webos_shell_surface_listener ws_listener = {ws_state, ws_pos, ws_close, ws_exposed, ws_about, ws_addon};

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_surface_group_compositor"))
    group_compositor = wl_registry_bind(r, name, &wl_webos_surface_group_compositor_interface, 1);
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

static struct wl_buffer *make_layer_buffer(int idx) {
  char path[] = "/tmp/xdg/layertest2-XXXXXX";
  int fd = mkstemp(path);
  if (fd < 0) { strcpy(path, "/tmp/layertest2-XXXXXX"); fd = mkstemp(path); }
  unlink(path);
  if (fd < 0 || ftruncate(fd, W * H * 4) < 0) { logmsg("shm failed: %s", strerror(errno)); exit(1); }
  uint32_t *px = mmap(NULL, W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  memset(px, 0, W * H * 4);                                       /* transparent */
  static const uint32_t colors[NLAYERS] = {0xffe02020, 0xff20c020, 0xffe0c020};
  int x0 = 300 + idx * 450, y0 = 300 + idx * 60;                  /* one opaque "popup" per layer */
  for (int y = y0; y < y0 + 300; y++)
    for (int x = x0; x < x0 + 350; x++) px[y * W + x] = colors[idx];
  struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, W * H * 4);
  struct wl_buffer *b = wl_shm_pool_create_buffer(pool, 0, W, H, W * 4, WL_SHM_FORMAT_ARGB8888);
  wl_shm_pool_destroy(pool);
  close(fd);
  return b;
}

static void attach_layer(int i) {
  struct layer *l = &layers[i];
  if (l->attached) return;
  l->ss = wl_shell_get_shell_surface(shell, l->surface);
  wl_shell_surface_add_listener(l->ss, &ss_listener, "layer");
  wl_shell_surface_set_transient(l->ss, root, 0, 0, WL_SHELL_SURFACE_TRANSIENT_INACTIVE);
  wl_webos_surface_group_attach_anonymous(group, l->surface, WL_WEBOS_SURFACE_GROUP_Z_HINT_TOP);
  struct wl_region *r = wl_compositor_create_region(compositor);
  wl_region_add(r, 300 + i * 450, 300 + i * 60, 350, 300);
  wl_surface_set_input_region(l->surface, r);
  wl_region_destroy(r);
  wl_surface_attach(l->surface, l->buffer, 0, 0);
  wl_surface_damage(l->surface, 0, 0, W, H);
  wl_surface_commit(l->surface);
  l->attached = 1;
}
static void detach_layer(int i) {
  struct layer *l = &layers[i];
  if (!l->attached) return;
  wl_surface_attach(l->surface, NULL, 0, 0);                      /* same order as the GDK patch */
  wl_surface_commit(l->surface);
  wl_webos_surface_group_detach(group, l->surface);
  wl_shell_surface_destroy(l->ss);
  l->ss = NULL;
  l->attached = 0;
}

int main(void) {
  const char *appid = getenv("APPID") ? getenv("APPID") : "org.webfox.layertest";
  logf_ = fopen("/tmp/layertest2.log", "w");
  if (!logf_) logf_ = stderr;
  t0 = now();
  struct wl_display *dpy = wl_display_connect(NULL);
  if (!dpy) { logmsg("no display"); return 1; }
  struct wl_registry *reg = wl_display_get_registry(dpy);
  wl_registry_add_listener(reg, &reg_listener, NULL);
  wl_display_roundtrip(dpy);
  if (!compositor || !shm || !shell || !webos_shell || !group_compositor) { logmsg("missing globals"); return 1; }

  root = wl_compositor_create_surface(compositor);
  struct wl_shell_surface *rss = wl_shell_get_shell_surface(shell, root);
  wl_shell_surface_add_listener(rss, &ss_listener, "root");
  wl_shell_surface_set_toplevel(rss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(webos_shell, root);
  wl_webos_shell_surface_add_listener(ws, &ws_listener, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", appid);
  wl_webos_shell_surface_set_property(ws, "displayAffinity", "0");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);

  EGLDisplay edpy = eglGetDisplay((EGLNativeDisplayType)dpy);
  EGLint maj, min, n;
  if (!eglInitialize(edpy, &maj, &min)) { logmsg("eglInitialize failed"); return 1; }
  EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
                    EGL_ALPHA_SIZE, 8, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_NONE};
  EGLConfig cfg;
  if (!eglChooseConfig(edpy, attrs, &cfg, 1, &n) || n < 1) { logmsg("eglChooseConfig failed"); return 1; }
  EGLint cattrs[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
  EGLContext ctx = eglCreateContext(edpy, cfg, EGL_NO_CONTEXT, cattrs);
  struct wl_egl_window *ew = wl_egl_window_create(root, W, H);
  EGLSurface esurf = eglCreateWindowSurface(edpy, cfg, (EGLNativeWindowType)ew, NULL);
  if (!eglMakeCurrent(edpy, esurf, esurf, ctx)) { logmsg("eglMakeCurrent failed"); return 1; }
  logmsg("EGL root up: %s", glGetString(GL_RENDERER));

  char gname[128];
  snprintf(gname, sizeof gname, "%s:layertest2", appid);
  group = wl_webos_surface_group_compositor_create_surface_group(group_compositor, root, gname);
  wl_webos_surface_group_allow_anonymous_layers(group, 1);
  for (int i = 0; i < NLAYERS; i++) {
    layers[i].surface = wl_compositor_create_surface(compositor);
    layers[i].buffer = make_layer_buffer(i);
  }

  int phase = 1, frames = 0, last_frames = 0, toggles = 0;
  double last_report = now(), last_toggle = 0, worst_swap = 0;
  logmsg("phase 1: EGL root only");
  while (now() - t0 < 95) {
    double t = now() - t0;
    if (phase == 1 && t > 15) { phase = 2; attach_layer(0); logmsg("phase 2: + 1 layer"); }
    if (phase == 2 && t > 35) { phase = 3; attach_layer(1); attach_layer(2); logmsg("phase 3: 3 layers"); }
    if (phase == 3 && t > 55) {
      phase = 4;
      detach_layer(1); detach_layer(2);
      logmsg("phase 4: attach/detach layer 0 every 0.5 s");
    }
    if (phase == 4 && now() - last_toggle > 0.5) {
      last_toggle = now();
      if (layers[0].attached) detach_layer(0); else attach_layer(0);
      toggles++;
    }
    float k = (float)((t - (int)t));
    glClearColor(0.05f + 0.2f * k, 0.05f, 0.25f, 1.0f);           /* pulsing blue: the root is alive */
    glClear(GL_COLOR_BUFFER_BIT);
    double s0 = now();
    eglSwapBuffers(edpy, esurf);
    double sw = now() - s0;
    if (sw > worst_swap) worst_swap = sw;
    if (sw > 1.0) logmsg("eglSwapBuffers blocked %.1f s (phase %d)", sw, phase);
    wl_display_dispatch_pending(dpy);
    wl_display_flush(dpy);
    frames++;
    if (now() - last_report > 2) {
      logmsg("phase %d: root %.1f frames/s, worst swap %.0f ms, toggles %d", phase,
             (frames - last_frames) / (now() - last_report), worst_swap * 1000, toggles);
      last_frames = frames;
      last_report = now();
      worst_swap = 0;
    }
  }
  for (int i = 0; i < NLAYERS; i++) detach_layer(i);
  logmsg("done");
  return 0;
}
