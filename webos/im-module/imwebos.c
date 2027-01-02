/* webfox: GTK 3 input method module for webOS's on-screen keyboard.
 *
 * webOS (LSM compositor) shows its virtual keyboard through LG's text_model protocol (an extended Wayland
 * text_input v1). This module binds text_model_factory on GDK's wl_display and, for the focused widget:
 *   focus in   -> text_model.activate + show_input_panel (+ content type from GtkInputPurpose/Hints), unless the
 *                 input-hints contain GTK_INPUT_HINT_INHIBIT_OSK: Firefox sets it when the focus came from script or
 *                 the keyboard, e.g. the remote's arrow keys (widget.gtk.on-screen-keyboard.user-request-only)
 *   OK (Enter) in a focused field without the keyboard, or a click into it -> open the keyboard (OK: on release)
 *   commit     -> GtkIMContext "commit";  preedit -> "preedit-changed"
 *   keysym     -> synthesized GDK key events (Enter, BackSpace, arrows ... reach the widget normally)
 *   focus out  -> deactivate + hide_input_panel
 * Physical keyboards still work: key presses are passed to a GtkIMContextSimple.
 *
 * Load with GTK_IM_MODULE=webos and GTK_IM_MODULE_FILE pointing to an immodules.cache that lists this .so.
 * Debug output: WEBFOX_IM_DEBUG=1 (goes to the GLib log, domain "webfox-im").
 *
 * SPDX-License-Identifier: MPL-2.0
 */
#define G_LOG_DOMAIN "webfox-im"
#include <gtk/gtk.h>
#include <gtk/gtkimmodule.h>
#include <gdk/gdkwayland.h>
#include <string.h>
#include "webos-request-order.h"   /* patches/gtk: the TV's own request numbers */
#include "text-client-protocol.h"
#undef wl_proxy_marshal_flags

#define DBG(...) do { if (debug) g_message (__VA_ARGS__); } while (0)
static gboolean debug;

/* ---- per-display protocol state ----------------------------------------------------------------- */
static struct text_model_factory *factory;
static struct wl_display *bound_display;

static void
registry_global (void *data, struct wl_registry *r, uint32_t name, const char *iface, uint32_t version)
{
  if (strcmp (iface, "text_model_factory") == 0)
    factory = wl_registry_bind (r, name, &text_model_factory_interface, 1);
}
static void registry_remove (void *data, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener registry_listener = { registry_global, registry_remove };

static struct text_model_factory *
get_factory (void)
{
  GdkDisplay *display = gdk_display_get_default ();
  struct wl_display *wl;

  if (!display || !GDK_IS_WAYLAND_DISPLAY (display))
    return NULL;
  wl = gdk_wayland_display_get_wl_display (display);
  if (wl != bound_display)
    {
      /* Look the global up on a private queue: a roundtrip on GDK's default queue would dispatch GDK's events
       * from inside GTK's focus handling (re-entrancy). The factory is then moved back to the default queue so
       * that text_model events are dispatched by GDK's normal event loop. */
      struct wl_event_queue *queue = wl_display_create_queue (wl);
      struct wl_display *wrapper = wl_proxy_create_wrapper (wl);
      struct wl_registry *registry;

      wl_proxy_set_queue ((struct wl_proxy *) wrapper, queue);
      registry = wl_display_get_registry (wrapper);
      factory = NULL;
      bound_display = wl;
      wl_registry_add_listener (registry, &registry_listener, NULL);
      wl_display_roundtrip_queue (wl, queue);
      if (factory)
        wl_proxy_set_queue ((struct wl_proxy *) factory, NULL);
      wl_registry_destroy (registry);
      wl_proxy_wrapper_destroy (wrapper);
      wl_event_queue_destroy (queue);
      DBG ("text_model_factory %s", factory ? "found" : "NOT offered by the compositor");
    }
  return factory;
}

/* ---- context ------------------------------------------------------------------------------------- */
typedef struct {
  GtkIMContext parent;
  GtkIMContext *simple;          /* physical keyboard fallback */
  GdkWindow *client_window;
  struct text_model *model;
  uint32_t serial;
  gboolean active;               /* text_model activated */
  gboolean focused;              /* between focus_in and focus_out */
  gboolean panel_shown;          /* LG's keyboard is up (input_panel_state) */
  gboolean typed;                /* text came from a physical keyboard since focus_in: Enter stays Enter */
  gboolean open_on_release;      /* Enter is down and opens the keyboard when it is released */
  gchar *preedit;
  GdkRectangle cursor;
} GtkIMContextWebos;

typedef struct { GtkIMContextClass parent_class; } GtkIMContextWebosClass;

static GType type_webos;
static GObjectClass *parent_class;
#define IM_WEBOS(o) ((GtkIMContextWebos *) (o))

static void
set_preedit (GtkIMContextWebos *c, const gchar *text)
{
  gboolean had = c->preedit && *c->preedit, has = text && *text;

  if (g_strcmp0 (c->preedit ? c->preedit : "", text ? text : "") == 0)
    return;
  g_free (c->preedit);
  c->preedit = g_strdup (text ? text : "");
  if (!had && has)
    g_signal_emit_by_name (c, "preedit-start");
  g_signal_emit_by_name (c, "preedit-changed");
  if (had && !has)
    g_signal_emit_by_name (c, "preedit-end");
}

/* deliver a key the on-screen keyboard sent as keysym (Enter, BackSpace, arrows, ...) as a real GDK key event */
static void
inject_key (GtkIMContextWebos *c, uint32_t sym, uint32_t time, gboolean press)
{
  GdkDisplay *display = gdk_display_get_default ();
  GdkSeat *seat = gdk_display_get_default_seat (display);
  GdkKeymapKey *keys = NULL;
  gint n_keys = 0;
  GdkEvent *ev;

  if (!c->client_window)
    return;
  ev = gdk_event_new (press ? GDK_KEY_PRESS : GDK_KEY_RELEASE);
  ev->key.window = g_object_ref (gdk_window_get_toplevel (c->client_window));
  ev->key.send_event = TRUE;
  ev->key.time = time;
  ev->key.keyval = sym;
  if (gdk_keymap_get_entries_for_keyval (gdk_keymap_get_for_display (display), sym, &keys, &n_keys) && n_keys > 0)
    ev->key.hardware_keycode = keys[0].keycode;
  g_free (keys);
  ev->key.string = g_strdup ("");
  if (seat && gdk_seat_get_keyboard (seat))
    gdk_event_set_device (ev, gdk_seat_get_keyboard (seat));
  gdk_display_put_event (display, ev);
  gdk_event_free (ev);
}

static void
tm_commit_string (void *data, struct text_model *m, uint32_t serial, const char *text)
{
  GtkIMContextWebos *c = data;

  DBG ("commit '%s'", text);
  set_preedit (c, NULL);
  g_signal_emit_by_name (c, "commit", text);
}

static void
tm_preedit_string (void *data, struct text_model *m, uint32_t serial, const char *text, const char *commit)
{
  DBG ("preedit '%s'", text);
  set_preedit (data, text);
}

static void
tm_delete_surrounding_text (void *data, struct text_model *m, uint32_t serial, int32_t index, uint32_t length)
{
  gboolean ok;

  DBG ("delete surrounding %d %u", index, length);
  g_signal_emit_by_name (data, "delete-surrounding", index, (gint) length, &ok);
}

static void tm_cursor_position (void *d, struct text_model *m, uint32_t s, int32_t i, int32_t a) {}
static void tm_preedit_styling (void *d, struct text_model *m, uint32_t s, uint32_t i, uint32_t l, uint32_t st) {}
static void tm_preedit_cursor (void *d, struct text_model *m, uint32_t s, int32_t i) {}
static void tm_modifiers_map (void *d, struct text_model *m, struct wl_array *map) {}

static void
tm_keysym (void *data, struct text_model *m, uint32_t serial, uint32_t time, uint32_t sym, uint32_t state,
           uint32_t modifiers)
{
  DBG ("keysym 0x%x %s", sym, state ? "press" : "release");
  if (sym > 0x110ffff)   /* LG-private codes (e.g. 0x1200201 when the keyboard opens) are not real keys */
    return;
  inject_key (data, sym, time, state != 0);
}

static void tm_enter (void *d, struct text_model *m, struct wl_surface *s) { DBG ("enter"); }
static void tm_leave (void *d, struct text_model *m) { DBG ("leave"); }
static void
tm_input_panel_state (void *d, struct text_model *m, uint32_t state)
{
  IM_WEBOS (d)->panel_shown = state != 0;
  DBG ("panel %s", state ? "shown" : "hidden");
}
static void tm_input_panel_rect (void *d, struct text_model *m, int32_t x, int32_t y, uint32_t w, uint32_t h)
{
  DBG ("panel rect %d,%d %ux%u", x, y, w, h);
}

static const struct text_model_listener text_model_listener = {
  tm_commit_string, tm_preedit_string, tm_delete_surrounding_text, tm_cursor_position, tm_preedit_styling,
  tm_preedit_cursor, tm_modifiers_map, tm_keysym, tm_enter, tm_leave, tm_input_panel_state, tm_input_panel_rect,
};

static uint32_t
content_purpose (GtkInputPurpose p)
{
  switch (p)
    {
    case GTK_INPUT_PURPOSE_ALPHA:    return TEXT_MODEL_CONTENT_PURPOSE_ALPHA;
    case GTK_INPUT_PURPOSE_DIGITS:   return TEXT_MODEL_CONTENT_PURPOSE_DIGITS;
    case GTK_INPUT_PURPOSE_NUMBER:   return TEXT_MODEL_CONTENT_PURPOSE_NUMBER;
    case GTK_INPUT_PURPOSE_PHONE:    return TEXT_MODEL_CONTENT_PURPOSE_PHONE;
    case GTK_INPUT_PURPOSE_URL:      return TEXT_MODEL_CONTENT_PURPOSE_URL;
    case GTK_INPUT_PURPOSE_EMAIL:    return TEXT_MODEL_CONTENT_PURPOSE_EMAIL;
    case GTK_INPUT_PURPOSE_NAME:     return TEXT_MODEL_CONTENT_PURPOSE_NAME;
    case GTK_INPUT_PURPOSE_PASSWORD:
    case GTK_INPUT_PURPOSE_PIN:      return TEXT_MODEL_CONTENT_PURPOSE_PASSWORD;
    default:                         return TEXT_MODEL_CONTENT_PURPOSE_NORMAL;
    }
}

static uint32_t
content_hint (GtkInputHints h, GtkInputPurpose p)
{
  uint32_t r = 0;

  if (h & GTK_INPUT_HINT_WORD_COMPLETION) r |= TEXT_MODEL_CONTENT_HINT_AUTO_COMPLETION;
  if (h & GTK_INPUT_HINT_SPELLCHECK)      r |= TEXT_MODEL_CONTENT_HINT_AUTO_CORRECTION;
  if (h & GTK_INPUT_HINT_LOWERCASE)       r |= TEXT_MODEL_CONTENT_HINT_LOWERCASE;
  if (h & GTK_INPUT_HINT_UPPERCASE_CHARS) r |= TEXT_MODEL_CONTENT_HINT_UPPERCASE;
  if (h & GTK_INPUT_HINT_UPPERCASE_WORDS) r |= TEXT_MODEL_CONTENT_HINT_TITLECASE;
  if (h & GTK_INPUT_HINT_UPPERCASE_SENTENCES) r |= TEXT_MODEL_CONTENT_HINT_AUTO_CAPITALIZATION;
  if (p == GTK_INPUT_PURPOSE_PASSWORD || p == GTK_INPUT_PURPOSE_PIN)
    r |= TEXT_MODEL_CONTENT_HINT_PASSWORD;
  return r;
}

static void
activate (GtkIMContextWebos *c)
{
  GdkDisplay *display = gdk_display_get_default ();
  GdkSeat *seat = gdk_display_get_default_seat (display);
  struct text_model_factory *f = get_factory ();
  struct wl_surface *surface;
  GtkInputPurpose purpose = GTK_INPUT_PURPOSE_FREE_FORM;
  GtkInputHints hints = GTK_INPUT_HINT_NONE;

  if (c->active || !f || !seat || !c->client_window)   /* GTK may call focus_in repeatedly */
    return;
  surface = gdk_wayland_window_get_wl_surface (gdk_window_get_toplevel (c->client_window));
  if (!surface)
    return;
  if (!c->model)
    {
      c->model = text_model_factory_create_text_model (f);
      text_model_add_listener (c->model, &text_model_listener, c);
    }
  g_object_get (c, "input-purpose", &purpose, "input-hints", &hints, NULL);
  text_model_set_content_type (c->model, content_hint (hints, purpose), content_purpose (purpose));
  text_model_activate (c->model, ++c->serial, gdk_wayland_seat_get_wl_seat (seat), surface);
  text_model_show_input_panel (c->model);
  c->panel_shown = TRUE;
  if (c->cursor.width || c->cursor.height)
    text_model_set_cursor_rectangle (c->model, c->cursor.x, c->cursor.y, c->cursor.width, c->cursor.height);
  text_model_commit (c->model);
  c->active = TRUE;
  DBG ("activate (purpose %d, hints 0x%x)", purpose, hints);
}

static void
deactivate (GtkIMContextWebos *c)
{
  GdkSeat *seat = gdk_display_get_default_seat (gdk_display_get_default ());

  if (!c->model || !c->active)
    return;
  text_model_hide_input_panel (c->model);
  if (seat)
    text_model_deactivate (c->model, gdk_wayland_seat_get_wl_seat (seat));
  /* LG's compositor destroys the text_model when it is deactivated (the protocol has no destructor request);
   * reusing it on the next focus is a protocol error ("invalid object") that ends the connection. Drop our
   * proxy too (client-side only) and create a new text_model on the next activation. */
  text_model_destroy (c->model);
  c->model = NULL;
  c->active = FALSE;
  c->panel_shown = FALSE;
  set_preedit (c, NULL);
  DBG ("deactivate");
}

static gboolean
osk_inhibited (GtkIMContextWebos *c)
{
  GtkInputHints hints = GTK_INPUT_HINT_NONE;

  g_object_get (c, "input-hints", &hints, NULL);
  return (hints & GTK_INPUT_HINT_INHIBIT_OSK) != 0;
}

/* the user asked for the keyboard: a click into the field, or OK */
static void
show_keyboard (GtkIMContextWebos *c)
{
  if (!c->active)
    {
      activate (c);
      return;
    }
  if (c->model)
    {
      text_model_show_input_panel (c->model);
      text_model_commit (c->model);
      c->panel_shown = TRUE;
      DBG ("show keyboard");
    }
}

/* Firefox sets the hints again when the user clicks into the focused field (and before every focus_in) */
static void
hints_changed (GObject *obj, GParamSpec *pspec, gpointer data)
{
  GtkIMContextWebos *c = IM_WEBOS (obj);

  if (c->focused && !osk_inhibited (c))
    show_keyboard (c);
}

/* ---- GtkIMContext vfuncs ------------------------------------------------------------------------- */
static void
im_set_client_window (GtkIMContext *ctx, GdkWindow *window)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);

  if (c->client_window == window)
    return;
  deactivate (c);
  g_set_object (&c->client_window, window);
  gtk_im_context_set_client_window (c->simple, window);
}

static void
im_focus_in (GtkIMContext *ctx)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);

  gtk_im_context_focus_in (c->simple);
  if (!c->focused)
    c->typed = FALSE;
  c->focused = TRUE;
  if (osk_inhibited (c))
    DBG ("focus without keyboard (OK or a click opens it)");
  else
    activate (c);
}

static void
im_focus_out (GtkIMContext *ctx)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);

  gtk_im_context_focus_out (c->simple);
  c->focused = FALSE;
  c->typed = FALSE;
  c->open_on_release = FALSE;
  deactivate (c);
}

static void
im_reset (GtkIMContext *ctx)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);

  gtk_im_context_reset (c->simple);
  if (c->model && c->active)
    text_model_reset (c->model, ++c->serial);
  set_preedit (c, NULL);
}

static gboolean
im_filter_keypress (GtkIMContext *ctx, GdkEventKey *event)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);
  gboolean enter = event->keyval == GDK_KEY_Return || event->keyval == GDK_KEY_KP_Enter ||
                   event->keyval == GDK_KEY_ISO_Enter;

  /* OK on the remote in a focused field without the keyboard opens it, instead of Enter. Not for Enter from LG's
   * keyboard itself (send_event, see inject_key), with modifiers, or after typing on a physical keyboard.
   * Open it on the release, never on the press: once the keyboard is up, the TV sends the keys to it, the release
   * would not reach GDK, and GDK would repeat Enter forever (endless page loads, address bar unusable). */
  if (enter && c->focused && !c->typed && !event->send_event &&
      !(event->state & (GDK_CONTROL_MASK | GDK_MOD1_MASK | GDK_SHIFT_MASK)))
    {
      if (event->type == GDK_KEY_PRESS && (!c->active || !c->panel_shown))
        {
          c->open_on_release = TRUE;
          return TRUE;
        }
      if (event->type == GDK_KEY_RELEASE && c->open_on_release)
        {
          c->open_on_release = FALSE;
          show_keyboard (c);
          return TRUE;
        }
    }
  return gtk_im_context_filter_keypress (c->simple, event);
}

static void
im_get_preedit_string (GtkIMContext *ctx, gchar **str, PangoAttrList **attrs, gint *cursor_pos)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);

  if (c->preedit && *c->preedit)
    {
      if (str) *str = g_strdup (c->preedit);
      if (attrs)
        {
          *attrs = pango_attr_list_new ();
          pango_attr_list_insert (*attrs, pango_attr_underline_new (PANGO_UNDERLINE_SINGLE));
        }
      if (cursor_pos) *cursor_pos = g_utf8_strlen (c->preedit, -1);
      return;
    }
  gtk_im_context_get_preedit_string (c->simple, str, attrs, cursor_pos);
}

static void
im_set_cursor_location (GtkIMContext *ctx, GdkRectangle *area)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);

  c->cursor = *area;
  if (c->model && c->active)
    {
      text_model_set_cursor_rectangle (c->model, area->x, area->y, area->width, area->height);
      text_model_commit (c->model);
    }
}

static void
im_set_surrounding (GtkIMContext *ctx, const gchar *text, gint len, gint cursor_index)
{
  GtkIMContextWebos *c = IM_WEBOS (ctx);
  gchar *t;

  if (!c->model || !c->active)
    return;
  if (!text)
    text = "", len = 0;
  t = g_strndup (text, len >= 0 ? (gsize) len : strlen (text));
  text_model_set_surrounding_text (c->model, t, cursor_index, cursor_index);
  text_model_commit (c->model);
  g_free (t);
}

/* forward the fallback context's signals as our own */
static void
simple_commit (GtkIMContext *s, const gchar *str, gpointer c)
{
  IM_WEBOS (c)->typed = TRUE;
  g_signal_emit_by_name (c, "commit", str);
}
static void simple_preedit_changed (GtkIMContext *s, gpointer c) { g_signal_emit_by_name (c, "preedit-changed"); }
static void simple_preedit_start (GtkIMContext *s, gpointer c) { g_signal_emit_by_name (c, "preedit-start"); }
static void simple_preedit_end (GtkIMContext *s, gpointer c) { g_signal_emit_by_name (c, "preedit-end"); }

static void
im_init (GtkIMContextWebos *c)
{
  c->simple = gtk_im_context_simple_new ();
  g_signal_connect (c->simple, "commit", G_CALLBACK (simple_commit), c);
  g_signal_connect (c->simple, "preedit-changed", G_CALLBACK (simple_preedit_changed), c);
  g_signal_connect (c->simple, "preedit-start", G_CALLBACK (simple_preedit_start), c);
  g_signal_connect (c->simple, "preedit-end", G_CALLBACK (simple_preedit_end), c);
  g_signal_connect (c, "notify::input-hints", G_CALLBACK (hints_changed), NULL);
}

static void
im_finalize (GObject *obj)
{
  GtkIMContextWebos *c = IM_WEBOS (obj);

  deactivate (c);
  if (c->model)
    text_model_destroy (c->model);
  g_clear_object (&c->simple);
  g_clear_object (&c->client_window);
  g_free (c->preedit);
  parent_class->finalize (obj);
}

static void
im_class_init (GtkIMContextWebosClass *klass)
{
  GtkIMContextClass *im = GTK_IM_CONTEXT_CLASS (klass);

  parent_class = g_type_class_peek_parent (klass);
  G_OBJECT_CLASS (klass)->finalize = im_finalize;
  im->set_client_window = im_set_client_window;
  im->focus_in = im_focus_in;
  im->focus_out = im_focus_out;
  im->reset = im_reset;
  im->filter_keypress = im_filter_keypress;
  im->get_preedit_string = im_get_preedit_string;
  im->set_cursor_location = im_set_cursor_location;
  im->set_surrounding = im_set_surrounding;
}

/* ---- module entry points ------------------------------------------------------------------------- */
static const GtkIMContextInfo info = {
  "webos", "webOS on-screen keyboard", "webfox", "", "*",
};
static const GtkIMContextInfo *info_list[] = { &info };

G_MODULE_EXPORT void
im_module_init (GTypeModule *module)
{
  const GTypeInfo type_info = {
    sizeof (GtkIMContextWebosClass), NULL, NULL, (GClassInitFunc) im_class_init, NULL, NULL,
    sizeof (GtkIMContextWebos), 0, (GInstanceInitFunc) im_init, NULL,
  };

  debug = g_getenv ("WEBFOX_IM_DEBUG") != NULL;
  type_webos = g_type_module_register_type (module, GTK_TYPE_IM_CONTEXT, "GtkIMContextWebos", &type_info, 0);
}

G_MODULE_EXPORT void im_module_exit (void) {}

G_MODULE_EXPORT void
im_module_list (const GtkIMContextInfo ***contexts, int *n_contexts)
{
  *contexts = info_list;
  *n_contexts = G_N_ELEMENTS (info_list);
}

G_MODULE_EXPORT GtkIMContext *
im_module_create (const gchar *context_id)
{
  return strcmp (context_id, "webos") == 0 ? g_object_new (type_webos, NULL) : NULL;
}
