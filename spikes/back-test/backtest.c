/* Back key spike (#48): when does LG's system UI hand Back to an app? One window, four stages of 12 s; press Back in
 * each. White squares = stage, the bar at the bottom turns white when Back arrives. Log: /tmp/backtest.log
 *   1 green   window property _WEBOS_ACCESS_POLICY_KEYS_BACK (as SDL apps do)
 *   2 blue    + the window owns a surface group (as webfox does for its popups)
 *   3 orange  + set_key_mask with Back
 *   4 purple  + the property sent again
 * SPDX-License-Identifier: MPL-2.0 */
#define _GNU_SOURCE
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
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static double t0;
static void L(const char *f, ...) {
  va_list a; va_start(a, f);
  fprintf(stderr, "[%6.2f] ", now() - t0); vfprintf(stderr, f, a); fputc('\n', stderr); fflush(stderr);
  va_end(a);
}
static struct wl_compositor *comp; static struct wl_shell *shell; static struct wl_shm *shm;
static struct wl_webos_shell *wshell; static struct wl_webos_surface_group_compositor *gc;
static struct wl_surface *surf; static int stage, running = 1, got[8], dirty = 1;
static void km(void *d, struct wl_keyboard *k, uint32_t f, int32_t fd, uint32_t s) { close(fd); }
static void ke(void *d, struct wl_keyboard *k, uint32_t s, struct wl_surface *w, struct wl_array *a) { L("keyboard enter, seat %d", (int)(intptr_t)d); }
static void kl(void *d, struct wl_keyboard *k, uint32_t s, struct wl_surface *w) { L("keyboard leave, seat %d", (int)(intptr_t)d); }
static void kk(void *d, struct wl_keyboard *k, uint32_t s, uint32_t t, uint32_t key, uint32_t st) {
  L("stage %d key %u %s", stage, key, st ? "down" : "up");
  if (key == 412) got[stage]++, dirty = 1;
}
static void kmod(void *d, struct wl_keyboard *k, uint32_t s, uint32_t a, uint32_t b, uint32_t c, uint32_t g) {}
static const struct wl_keyboard_listener kbl = {km, ke, kl, kk, kmod};
static void caps(void *d, struct wl_seat *s, uint32_t c) {
  if (c & WL_SEAT_CAPABILITY_KEYBOARD) wl_keyboard_add_listener(wl_seat_get_keyboard(s), &kbl, d);
}
static const struct wl_seat_listener seatl = {caps};
static void add(void *d, struct wl_registry *r, uint32_t n, const char *i, uint32_t v) {
  static int seats;
  if (!strcmp(i, "wl_compositor")) comp = wl_registry_bind(r, n, &wl_compositor_interface, 1);
  else if (!strcmp(i, "wl_shell")) shell = wl_registry_bind(r, n, &wl_shell_interface, 1);
  else if (!strcmp(i, "wl_shm")) shm = wl_registry_bind(r, n, &wl_shm_interface, 1);
  else if (!strcmp(i, "wl_webos_shell")) wshell = wl_registry_bind(r, n, &wl_webos_shell_interface, 1);
  else if (!strcmp(i, "wl_webos_surface_group_compositor")) gc = wl_registry_bind(r, n, &wl_webos_surface_group_compositor_interface, 1);
  else if (!strcmp(i, "wl_seat")) wl_seat_add_listener(wl_registry_bind(r, n, &wl_seat_interface, 1), &seatl, (void *)(intptr_t)seats++);
}
static void del(void *d, struct wl_registry *r, uint32_t n) {}
static const struct wl_registry_listener rl = {add, del};
static void ping(void *d, struct wl_shell_surface *s, uint32_t n) { wl_shell_surface_pong(s, n); }
static void conf(void *d, struct wl_shell_surface *s, uint32_t e, int32_t w, int32_t h) {}
static void pd(void *d, struct wl_shell_surface *s) {}
static const struct wl_shell_surface_listener sl = {ping, conf, pd};
static void st(void *d, struct wl_webos_shell_surface *s, uint32_t v) { L("window state %u", v); }
static void pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) {}
static void cls(void *d, struct wl_webos_shell_surface *s) { L("window close asked"); running = 0; }
static void expo(void *d, struct wl_webos_shell_surface *s, struct wl_array *a) { L("exposed, %d values", (int)(a->size / 4)); }
static void about(void *d, struct wl_webos_shell_surface *s, uint32_t v) { L("state about to change %u", v); }
static void addon(void *d, struct wl_webos_shell_surface *s, uint32_t v) {}
static const struct wl_webos_shell_surface_listener wl = {st, pos, cls, expo, about, addon};
static struct wl_buffer *buf[2]; static uint32_t *px[2];
static void draw(void) {
  static const uint32_t col[] = {0xff000000, 0xff1f7a3d, 0xff1f4e9a, 0xffb8651b, 0xff6b2f9a};
  static int n; n ^= 1;
  for (int i = 0; i < W * H; i++) px[n][i] = i / W > 900 ? (got[stage] ? 0xffffffff : 0xff202020) : col[stage];
  for (int k = 0; k < stage; k++) for (int y = 200; y < 300; y++) for (int x = 0; x < 100; x++) px[n][y * W + 200 + k * 150 + x] = 0xffffffff;
  wl_surface_attach(surf, buf[n], 0, 0); wl_surface_damage(surf, 0, 0, W, H); wl_surface_commit(surf); dirty = 0;
}
int main(void) {
  t0 = now();
  if (!freopen("/tmp/backtest.log", "w", stderr)) return 1;
  alarm(75);
  const char *app = getenv("APPID") ? getenv("APPID") : "org.fxwebos.backtest";
  struct wl_display *d = wl_display_connect(NULL);
  if (!d) return L("no display"), 1;
  wl_registry_add_listener(wl_display_get_registry(d), &rl, NULL);
  wl_display_roundtrip(d); wl_display_roundtrip(d);
  if (!comp || !shell || !shm || !wshell || !gc) return L("missing globals"), 1;
  char name[] = "/tmp/backtest-XXXXXX"; int fd = mkstemp(name), size = W * H * 4; unlink(name);
  if (fd < 0 || ftruncate(fd, 2 * size)) return L("shm"), 1;
  char *m = mmap(NULL, 2 * size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (m == MAP_FAILED) return L("mmap"), 1;
  struct wl_shm_pool *p = wl_shm_create_pool(shm, fd, 2 * size);
  for (int i = 0; i < 2; i++) {
    buf[i] = wl_shm_pool_create_buffer(p, i * size, W, H, W * 4, WL_SHM_FORMAT_ARGB8888);
    px[i] = (uint32_t *)(m + i * size);
  }
  surf = wl_compositor_create_surface(comp);
  struct wl_shell_surface *ss = wl_shell_get_shell_surface(shell, surf);
  wl_shell_surface_add_listener(ss, &sl, NULL); wl_shell_surface_set_toplevel(ss);
  struct wl_webos_shell_surface *ws = wl_webos_shell_get_shell_surface(wshell, surf);
  wl_webos_shell_surface_add_listener(ws, &wl, NULL);
  wl_webos_shell_surface_set_property(ws, "appId", app);
  wl_webos_shell_surface_set_property(ws, "displayAffinity", "0");
  wl_webos_shell_surface_set_property(ws, "_WEBOS_ACCESS_POLICY_KEYS_BACK", "true");
  wl_webos_shell_surface_set_state(ws, WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  double start = now();
  while (running) {
    int s = 1 + (int)((now() - start) / 12);
    if (s > 4) break;
    if (s != stage) {
      stage = s; dirty = 1; L("STAGE %d", s);
      if (s == 2) {
        struct wl_webos_surface_group *g = wl_webos_surface_group_compositor_create_surface_group(gc, surf, "org.fxwebos.backtest:1");
        wl_webos_surface_group_allow_anonymous_layers(g, 1);
        wl_webos_surface_group_compositor_get_surface_group(gc, "org.fxwebos.backtest:1");
      }
      if (s == 3) wl_webos_shell_surface_set_key_mask(ws, 0xFFFFFFF8u | 2);
      if (s == 4) wl_webos_shell_surface_set_property(ws, "_WEBOS_ACCESS_POLICY_KEYS_BACK", "true");
    }
    if (dirty) draw();
    wl_display_flush(d);
    struct pollfd pf = {wl_display_get_fd(d), POLLIN, 0};
    if (poll(&pf, 1, 100) > 0 && wl_display_dispatch(d) < 0) { L("connection lost, error %d", wl_display_get_error(d)); break; }
  }
  L("done: Back events per stage: %d %d %d %d", got[1], got[2], got[3], got[4]);
  return 0;
}
