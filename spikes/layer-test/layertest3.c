/* Spike 3: replay GDK's toplevel teardown (webfox quit) with an EGL root and popup layers.
 * Mode from /media/developer/temp/layertest.mode (first char):
 *   Q  full replay: layer shown+hidden, then root hide like GDK (NULL attach+commit, group destroy, webOS shell
 *      surface destroy, wl_shell_surface destroy) while EGL keeps swapping on the root for 3 s
 *   G  like Q, but no EGL swaps after the hide
 *   N  like Q, but without wl_webos_surface_group_destroy
 *   L  like Q, but the layer is still attached when the group is destroyed
 *   D  like Q, plus Firefox-like buffer churn while the layer is shown (a new 1920x1080 SHM buffer every frame,
 *      the previous one destroyed) and explicit destruction of layer surface, buffers, EGL window and root surface
 * Log: /tmp/layertest2.log
 *
 * (spike 2 header follows)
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
  char mode = 'Q';
  FILE *mf = fopen("/media/developer/temp/layertest.mode", "r");
  if (mf) { int c = fgetc(mf); if (c == 'Q' || c == 'G' || c == 'N' || c == 'L' || c == 'D') mode = c; fclose(mf); }
  logf_ = fopen("/tmp/layertest2.log", "w");
  if (!logf_) logf_ = stderr;
  t0 = now();
  logmsg("mode %c", mode);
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
  logmsg("EGL root up");

  char gname[128];
  snprintf(gname, sizeof gname, "%s:layertest3", appid);
  group = wl_webos_surface_group_compositor_create_surface_group(group_compositor, root, gname);
  wl_webos_surface_group_allow_anonymous_layers(group, 1);
  layers[0].surface = wl_compositor_create_surface(compositor);
  layers[0].buffer = make_layer_buffer(0);

  /* t 0-4 root only, 4-7 layer (tooltip), 7 layer hidden (except L), 9 root hide, until 15 */
  int stage = 0, swapping = 1, churn = 0;
  while (now() - t0 < 15) {
    double t = now() - t0;
    if (stage == 0 && t > 4) { stage = 1; attach_layer(0); logmsg("layer shown"); }
    if (stage == 1 && mode == 'D' && layers[0].attached) {
      struct wl_buffer *old = layers[0].buffer;                   /* buffer churn like WindowSurfaceWaylandMB */
      layers[0].buffer = make_layer_buffer(0);
      wl_surface_attach(layers[0].surface, layers[0].buffer, 0, 0);
      wl_surface_damage(layers[0].surface, 300, 300, 350, 300);
      wl_surface_commit(layers[0].surface);
      wl_buffer_destroy(old);
      churn++;
    }
    if (stage == 2 && mode == 'D' && t > 8 && layers[0].surface) {
      logmsg("churned %d buffers; destroying layer surface + buffer", churn);
      wl_surface_destroy(layers[0].surface);
      wl_buffer_destroy(layers[0].buffer);
      layers[0].surface = NULL;
    }
    if (stage == 3 && mode == 'D' && t > 12 && esurf != EGL_NO_SURFACE) {
      eglMakeCurrent(edpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
      eglDestroySurface(edpy, esurf);
      esurf = EGL_NO_SURFACE;
      wl_egl_window_destroy(ew);
      wl_surface_destroy(root);
      swapping = 0;
      wl_display_roundtrip(dpy);
      logmsg("EGL window + root surface destroyed");
    }
    if (stage == 1 && t > 7) {
      stage = 2;
      if (mode != 'L') { detach_layer(0); logmsg("layer hidden"); }
    }
    if (stage == 2 && t > 9) {
      stage = 3;
      wl_surface_attach(root, NULL, 0, 0);                        /* GDK hide_surface, external toplevel */
      wl_surface_commit(root);
      if (mode != 'N') {
        /* the TV's compositor has destroy at opcode 7 (the NDK header says 5, which LSM runs as focus_owner) */
        wl_proxy_marshal((struct wl_proxy *)group, 7);
        wl_proxy_destroy((struct wl_proxy *)group);
        logmsg("group destroyed (opcode 7)");
      }
      wl_webos_shell_surface_destroy(ws);
      wl_shell_surface_destroy(rss);
      wl_display_flush(dpy);
      logmsg("root hidden");
      if (mode == 'G') swapping = 0;
    }
    if (stage == 3 && t > 12 && swapping && mode != 'D') { swapping = 0; logmsg("EGL swaps stopped"); }
    if (swapping) {
      glClearColor(0.05f + 0.2f * (float)(t - (int)t), 0.05f, 0.25f, 1.0f);
      glClear(GL_COLOR_BUFFER_BIT);
      double s0 = now();
      eglSwapBuffers(edpy, esurf);
      if (now() - s0 > 1.0) logmsg("eglSwapBuffers blocked %.1f s", now() - s0);
    } else {
      usleep(20000);
    }
    wl_display_dispatch_pending(dpy);
    wl_display_flush(dpy);
  }
  logmsg("exit");
  return 0;
}
