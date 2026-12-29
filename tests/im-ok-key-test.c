/* Host test for webos/im-module: OK on the remote must open LG's keyboard on key RELEASE.
 *
 * Once the keyboard is up, the TV sends key events to it instead of the app. Opening it on the press loses the
 * release, and GDK then repeats Enter forever (seen on a TV: endless page loads, address bar unusable).
 * The module is compiled in with a fake compositor: from text_model.activate on, no key release gets through.
 * Run: tools/im-test.sh
 *
 * SPDX-License-Identifier: MPL-2.0
 */
#include <gtk/gtk.h>
#include <gtk/gtkimmodule.h>
#include <gdk/gdkwayland.h>

static int opened, passed_press, passed_release;
static gboolean fake_filter (GdkEventKey *e)
{
  if (e->type == GDK_KEY_PRESS) passed_press++; else passed_release++;
  return FALSE;
}
#define FAKE(n) ((void *) (gintptr) (n))
#undef GDK_IS_WAYLAND_DISPLAY
#define GDK_IS_WAYLAND_DISPLAY(d) TRUE
#define gdk_display_get_default() ((GdkDisplay *) FAKE (16))
#define gdk_display_get_default_seat(d) ((GdkSeat *) FAKE (32))
#define gdk_wayland_display_get_wl_display(d) ((struct wl_display *) FAKE (48))
#define gdk_wayland_seat_get_wl_seat(s) ((struct wl_seat *) FAKE (64))
#define gdk_wayland_window_get_wl_surface(w) ((struct wl_surface *) FAKE (80))
#define gdk_window_get_toplevel(w) (w)
#define gtk_im_context_filter_keypress(c, e) fake_filter (e)
#include "text-client-protocol.h"
#define text_model_factory_create_text_model(f) ((struct text_model *) FAKE (96))
#define text_model_add_listener(m, l, d) ((void) (l))
#define text_model_set_content_type(m, h, p) ((void) (h), (void) (p))
#define text_model_activate(m, n, s, w) ((void) (n), (void) (w), opened++)
#define text_model_show_input_panel(m) ((void) 0)
#define text_model_hide_input_panel(m) ((void) 0)
#define text_model_set_cursor_rectangle(m, x, y, w, h) ((void) 0)
#define text_model_commit(m) ((void) 0)
#define text_model_deactivate(m, s) ((void) 0)
#define text_model_destroy(m) ((void) 0)
#undef G_LOG_DOMAIN
#include "../webos/im-module/imwebos.c"

static int failures;
static void check (const char *what, gboolean ok)
{
  printf ("%s %s\n", ok ? "ok  " : "FAIL", what);
  failures += !ok;
}

static gboolean key (GtkIMContextWebos *c, gboolean press, guint sym, gboolean from_lg)
{
  GdkEventKey e = { .type = press ? GDK_KEY_PRESS : GDK_KEY_RELEASE, .keyval = sym, .send_event = from_lg };
  return im_filter_keypress (GTK_IM_CONTEXT (c), &e);
}

static GtkIMContextWebos *field (void)   /* a text field focused by the arrow keys: no keyboard yet */
{
  GtkIMContextWebos *c = g_object_new (type_webos, "input-hints", GTK_INPUT_HINT_INHIBIT_OSK, NULL);
  c->client_window = FAKE (112);
  opened = passed_press = passed_release = 0;
  im_focus_in (GTK_IM_CONTEXT (c));
  return c;
}

typedef struct { GTypeModule parent; } TestModule;
typedef struct { GTypeModuleClass parent_class; } TestModuleClass;
static gboolean tm_load (GTypeModule *m) { return TRUE; }
static void tm_unload (GTypeModule *m) {}
G_DEFINE_TYPE (TestModule, test_module, G_TYPE_TYPE_MODULE)
static void test_module_class_init (TestModuleClass *k)
{ G_TYPE_MODULE_CLASS (k)->load = tm_load; G_TYPE_MODULE_CLASS (k)->unload = tm_unload; }
static void test_module_init (TestModule *m) {}

int main (void)
{
  GTypeModule *m = g_object_new (test_module_get_type (), NULL);
  GtkIMContextWebos *c;

  g_type_module_use (m);
  im_module_init (m);
  bound_display = FAKE (48);
  factory = FAKE (128);

  c = field ();
  check ("focus alone does not open the keyboard", opened == 0);
  check ("OK press is swallowed", key (c, TRUE, GDK_KEY_Return, FALSE));
  check ("keyboard still closed while OK is down (GDK would miss the release)", opened == 0);
  key (c, TRUE, GDK_KEY_Return, FALSE);
  check ("holding OK: repeats are swallowed, keyboard closed", opened == 0 && passed_press == 0);
  check ("OK release is swallowed", key (c, FALSE, GDK_KEY_Return, FALSE));
  check ("the release opens the keyboard, once", opened == 1);
  check ("no Enter reached the page", passed_press == 0 && passed_release == 0);

  key (c, TRUE, GDK_KEY_Return, TRUE);
  key (c, FALSE, GDK_KEY_Return, TRUE);
  check ("Enter from LG's keyboard goes to the page", passed_press == 1 && passed_release == 1);

  c = field ();
  key (c, FALSE, GDK_KEY_Return, FALSE);
  check ("a release without its press (OK followed a link here) opens nothing", opened == 0 && passed_release == 1);

  c = field ();
  key (c, TRUE, GDK_KEY_Return, FALSE);
  im_focus_out (GTK_IM_CONTEXT (c));
  im_focus_in (GTK_IM_CONTEXT (c));
  key (c, FALSE, GDK_KEY_Return, FALSE);
  check ("focus moved while OK was down: opens nothing", opened == 0);

  c = field ();
  c->typed = TRUE;
  key (c, TRUE, GDK_KEY_Return, FALSE);
  key (c, FALSE, GDK_KEY_Return, FALSE);
  check ("physical keyboard: Enter after typing stays Enter", opened == 0 && passed_press == 1);

  c = field ();
  g_object_set (c, "input-hints", GTK_INPUT_HINT_NONE, NULL);
  check ("a click still opens it at once", opened == 1);

  printf ("%s\n", failures ? "FAILED" : "all passed");
  return failures != 0;
}
