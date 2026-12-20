/* Milestone 2 spike: open a fullscreen window on webOS (unrooted, dev mode) via
 * wl_shell + wl_webos_shell, render with EGL/GLES2, log every step to /tmp/fxhello.log. */
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>
#include <wayland-egl.h>
#include <wayland-webos-shell-client-protocol.h>

static FILE *logf_;
static void logmsg(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt);
  vfprintf(logf_, fmt, ap); fputc('\n', logf_); fflush(logf_);
  va_end(ap);
}

static struct wl_compositor *compositor;
static struct wl_shell *shell;
static struct wl_webos_shell *webos_shell;
static int running = 1, width = 1920, height = 1080;

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
  logmsg("global: %s v%u", iface, ver);
  if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 1);
  else if (!strcmp(iface, "wl_shell")) shell = wl_registry_bind(r, name, &wl_shell_interface, 1);
  else if (!strcmp(iface, "wl_webos_shell")) webos_shell = wl_registry_bind(r, name, &wl_webos_shell_interface, 1);
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

static void ss_ping(void *d, struct wl_shell_surface *s, uint32_t serial) { wl_shell_surface_pong(s, serial); }
static void ss_configure(void *d, struct wl_shell_surface *s, uint32_t edges, int32_t w, int32_t h) {
  logmsg("shell configure %dx%d", w, h);
}
static void ss_popup_done(void *d, struct wl_shell_surface *s) {}
static const struct wl_shell_surface_listener ss_listener = {ss_ping, ss_configure, ss_popup_done};

static void ws_state(void *d, struct wl_webos_shell_surface *s, uint32_t st) { logmsg("webos state_changed %u", st); }
static void ws_pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) { logmsg("webos position %d,%d", x, y); }
static void ws_close(void *d, struct wl_webos_shell_surface *s) { logmsg("webos close"); running = 0; }
static void ws_exposed(void *d, struct wl_webos_shell_surface *s, struct wl_array *r) { logmsg("webos exposed"); }
static void ws_about(void *d, struct wl_webos_shell_surface *s, uint32_t st) { logmsg("webos state_about_to_change %u", st); }
static void ws_addon(void *d, struct wl_webos_shell_surface *s, uint32_t st) {}
static const struct wl_webos_shell_surface_listener ws_listener = {ws_state, ws_pos, ws_close, ws_exposed, ws_about, ws_addon};

int main(int argc, char **argv) {
  logf_ = fopen("/tmp/fxhello.log", "w");
  if (!logf_) logf_ = stderr;
  const char *appid = getenv("APPID") ? getenv("APPID") : "org.fxwebos.hello";
  logmsg("start, APPID=%s WAYLAND_DISPLAY=%s XDG_RUNTIME_DIR=%s argv1=%s", appid,
         getenv("WAYLAND_DISPLAY") ? getenv("WAYLAND_DISPLAY") : "(unset)",
         getenv("XDG_RUNTIME_DIR") ? getenv("XDG_RUNTIME_DIR") : "(unset)", argc > 1 ? argv[1] : "-");

  struct wl_display *dpy = wl_display_connect(NULL);
  if (!dpy) { logmsg("wl_display_connect failed"); return 1; }
  struct wl_registry *reg = wl_display_get_registry(dpy);
  wl_registry_add_listener(reg, &reg_listener, NULL);
  wl_display_roundtrip(dpy);
  if (!compositor || !shell || !webos_shell) { logmsg("missing globals c=%p s=%p ws=%p", compositor, shell, webos_shell); return 1; }

  struct wl_surface *surf = wl_compositor_create_surface(compositor);
  struct wl_shell_surface *ss = wl_shell_get_shell_surface(shell, surf);
  wl_shell_surface_add_listener(ss, &ss_listener, NULL);
  wl_shell_surface_set_toplevel(ss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(webos_shell, surf);
  wl_webos_shell_surface_add_listener(ws, &ws_listener, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", appid);
  wl_webos_shell_surface_set_property(ws, "displayAffinity", "0");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);

  EGLDisplay edpy = eglGetDisplay((EGLNativeDisplayType)dpy);
  EGLint maj, min;
  if (!eglInitialize(edpy, &maj, &min)) { logmsg("eglInitialize failed 0x%x", eglGetError()); return 1; }
  logmsg("EGL %d.%d vendor=%s", maj, min, eglQueryString(edpy, EGL_VENDOR));
  EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
                    EGL_ALPHA_SIZE, 8, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_NONE};
  EGLConfig cfg; EGLint n;
  if (!eglChooseConfig(edpy, attrs, &cfg, 1, &n) || n < 1) { logmsg("eglChooseConfig failed"); return 1; }
  EGLint cattrs[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
  EGLContext ctx = eglCreateContext(edpy, cfg, EGL_NO_CONTEXT, cattrs);
  struct wl_egl_window *ew = wl_egl_window_create(surf, width, height);
  EGLSurface esurf = eglCreateWindowSurface(edpy, cfg, (EGLNativeWindowType)ew, NULL);
  if (!eglMakeCurrent(edpy, esurf, esurf, ctx)) { logmsg("eglMakeCurrent failed 0x%x", eglGetError()); return 1; }
  logmsg("GL renderer=%s version=%s", glGetString(GL_RENDERER), glGetString(GL_VERSION));

  struct timespec t0, t; clock_gettime(CLOCK_MONOTONIC, &t0);
  int frames = 0;
  while (running) {
    clock_gettime(CLOCK_MONOTONIC, &t);
    double s = (t.tv_sec - t0.tv_sec) + (t.tv_nsec - t0.tv_nsec) / 1e9;
    if (s > 8.0) break;
    /* dark space-blue to purple fade, so a running window is easy to spot */
    float k = (float)(s / 8.0);
    glClearColor(0.05f + 0.25f * k, 0.05f, 0.20f + 0.10f * k, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    eglSwapBuffers(edpy, esurf);
    wl_display_dispatch_pending(dpy);
    frames++;
  }
  logmsg("done: %d frames in ~8 s", frames);
  eglMakeCurrent(edpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
  eglDestroySurface(edpy, esurf); wl_egl_window_destroy(ew);
  eglDestroyContext(edpy, ctx); eglTerminate(edpy);
  wl_display_disconnect(dpy);
  return 0;
}
