/* Window spike (#54): the TV minimises a window when another window of the same app opens. Does set_state(FULLSCREEN)
 * bring the first one back when the second closes? Runs by itself, about 14 s. Log: /tmp/wintest.log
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
static int running = 1, state[2];
static void km(void *d, struct wl_keyboard *k, uint32_t f, int32_t fd, uint32_t s) { close(fd); }
static void ke(void *d, struct wl_keyboard *k, uint32_t s, struct wl_surface *w, struct wl_array *a) { L("keyboard enter, seat %d", (int)(intptr_t)d); }
static void kl(void *d, struct wl_keyboard *k, uint32_t s, struct wl_surface *w) { L("keyboard leave, seat %d", (int)(intptr_t)d); }
static void kk(void *d, struct wl_keyboard *k, uint32_t s, uint32_t t, uint32_t key, uint32_t st) {
  L("key %u %u", key, st);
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
static void st(void *d, struct wl_webos_shell_surface *s, uint32_t v) { state[(intptr_t)d] = v; L("window %c state %u", "AB"[(intptr_t)d], v); }
static void pos(void *d, struct wl_webos_shell_surface *s, int32_t x, int32_t y) {}
static void cls(void *d, struct wl_webos_shell_surface *s) { L("window close asked"); running = 0; }
static void expo(void *d, struct wl_webos_shell_surface *s, struct wl_array *a) { L("window %c exposed, %d values", "AB"[(intptr_t)d], (int)(a->size / 4)); }
static void about(void *d, struct wl_webos_shell_surface *s, uint32_t v) { L("state about to change %u", v); }
static void addon(void *d, struct wl_webos_shell_surface *s, uint32_t v) {}
static const struct wl_webos_shell_surface_listener wl = {st, pos, cls, expo, about, addon};
static struct wl_buffer *buf[2]; static struct wl_surface *surf[2];
static struct wl_shell_surface *ss[2]; static struct wl_webos_shell_surface *ws[2];
static struct wl_webos_surface_group *grp[2];
static void open_win(int n, const char *app) {
  surf[n] = wl_compositor_create_surface(comp);
  ss[n] = wl_shell_get_shell_surface(shell, surf[n]);
  wl_shell_surface_add_listener(ss[n], &sl, NULL); wl_shell_surface_set_toplevel(ss[n]);
  ws[n] = wl_webos_shell_get_shell_surface(wshell, surf[n]);
  wl_webos_shell_surface_add_listener(ws[n], &wl, (void *)(intptr_t)n);
  wl_webos_shell_surface_set_property(ws[n], "appId", app);
  wl_webos_shell_surface_set_property(ws[n], "displayAffinity", "0");
  wl_webos_shell_surface_set_state(ws[n], WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  char name[40]; snprintf(name, sizeof name, "org.fxwebos.backtest:w%d", n);
  grp[n] = wl_webos_surface_group_compositor_create_surface_group(gc, surf[n], name);
  wl_surface_attach(surf[n], buf[n], 0, 0); wl_surface_damage(surf[n], 0, 0, W, H); wl_surface_commit(surf[n]);
}
static void spin(struct wl_display *d, double s) {
  for (double e = now() + s; now() < e && running;) {
    wl_display_flush(d);
    struct pollfd pf = {wl_display_get_fd(d), POLLIN, 0};
    if (poll(&pf, 1, 50) > 0 && wl_display_dispatch(d) < 0) { L("connection lost %d", wl_display_get_error(d)); _exit(1); }
  }
}
int main(void) {
  t0 = now();
  if (!freopen("/tmp/wintest.log", "w", stderr)) return 1;
  alarm(40);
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
    for (int q = 0; q < W * H; q++) ((uint32_t *)(m + i * size))[q] = i ? 0xffb8651b : 0xff1f7a3d;
  }
  L("open A"); open_win(0, app); spin(d, 4);
  L("open B"); open_win(1, app); spin(d, 4);
  L("A state %d; ask A to the front, then close B", state[0]);
  wl_webos_shell_surface_set_state(ws[0], WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  wl_webos_surface_group_destroy(grp[1]); wl_webos_shell_surface_destroy(ws[1]);
  wl_shell_surface_destroy(ss[1]); wl_surface_destroy(surf[1]);
  spin(d, 5);
  L("done, A state %d: %s", state[0], state[0] == 3 ? "BACK IN FRONT" : "NOT in front");
  return 0;
}
