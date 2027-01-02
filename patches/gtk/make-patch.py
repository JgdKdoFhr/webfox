#!/usr/bin/env python3
"""Generate patches/gtk/0001-gdk-wayland-webos-shell.patch from a pristine GTK 3.24 tree.

webOS's compositor (LSM) offers wl_shell + wl_webos_shell but no xdg_shell / zxdg_shell_v6, which GTK 3.24
requires. This adds a third GDK shell variant, GDK_WAYLAND_SHELL_VARIANT_WEBOS:
  * toplevels: wl_shell_surface (set_toplevel) + wl_webos_shell_surface (appId, displayAffinity, fullscreen)
  * the xdg configure handshake is simulated: initial configure at output size, then webOS state_changed /
    wl_shell configure events are fed through gdk_wayland_window_handle_configure()
  * popups: wl_shell_surface set_transient relative to the parent (no grab; positioned below the anchor rect)
  * everything else xdg-specific (title, maximize, move/resize drags, window menu, ...) is a no-op on a TV
  * input: GDK postpones wl_seat until wl_data_device_manager exists, which webOS lacks -> on webOS the seats are
    created without it (no clipboard / DnD, all data-device uses guarded)
  * size: GtkWindow computes its natural size when shown, after the simulated initial configure -> the fullscreen
    configure is re-sent from an idle callback after show
  * external surfaces: an application (webfox) can take over a toplevel's wl_surface and render to it directly
  * keymaps (startup time): the default keymap is compiled once per process and shared by all seats, and a
    compositor keymap identical to one that already failed is not parsed again
  * toplevels: closing the one in front brings back the one before it (LSM would leave the application)
  * request numbers: looked up by name in the TV's own library, LG's order differs between webOS versions
  * remote keys: toplevels claim the Back key from LG's system UI, and Back (an LG keycode) arrives as XF86Back

usage: make-patch.py <pristine gtk-3.24.x dir> <webos-shell.xml> <output.patch>
"""
import difflib
import os
import shutil
import sys
import tempfile

src, xml, out = sys.argv[1:4]
work = tempfile.mkdtemp()
mod = os.path.join(work, "b")
shutil.copytree(src, mod, symlinks=True)


def edit(rel, old, new, count=1):
    p = os.path.join(mod, rel)
    s = open(p).read()
    if s.count(old) < count:
        sys.exit(f"{rel}: anchor not found ({count}x): {old[:80]!r}")
    open(p, "w").write(s.replace(old, new, count))


# ---------------------------------------------------------------- protocol
shutil.copy(xml, os.path.join(mod, "gdk/wayland/protocol/webos-shell.xml"))
# LG's surface groups (vendored next to webos-shell.xml): popups join the app window's group, otherwise the
# webOS window manager treats each popup surface as a new app window and minimizes the browser
shutil.copy(os.path.join(os.path.dirname(xml), "webos-surface-group.xml"),
            os.path.join(mod, "gdk/wayland/protocol/webos-surface-group.xml"))
# the order of LG's requests differs between webOS versions (#105): included around the two client headers
shutil.copy(os.path.join(os.path.dirname(xml), "webos-request-order.h"),
            os.path.join(mod, "gdk/wayland/webos-request-order.h"))
edit("gdk/wayland/meson.build", "dependencies: [ gdk_deps, gdk_wayland_deps, ])",
     "dependencies: [ gdk_deps, gdk_wayland_deps, cc.find_library('dl', required: false), ])")
edit("gdk/wayland/meson.build", "  ['cursor-shape-v1', 'private', ],\n",
     "  ['cursor-shape-v1', 'private', ],\n  ['webos-shell', 'private', ],\n  ['webos-surface-group', 'private', ],\n")

# ---------------------------------------------------------------- display
edit("gdk/wayland/gdkdisplay-wayland.h",
     "  GDK_WAYLAND_SHELL_VARIANT_ZXDG_SHELL_V6,\n",
     "  GDK_WAYLAND_SHELL_VARIANT_ZXDG_SHELL_V6,\n  GDK_WAYLAND_SHELL_VARIANT_WEBOS,\n")
edit("gdk/wayland/gdkdisplay-wayland.h",
     "  uint32_t zxdg_shell_v6_id;\n",
     "  uint32_t zxdg_shell_v6_id;\n"
     "  uint32_t wl_shell_id;          /* webOS: legacy wl_shell + wl_webos_shell */\n"
     "  uint32_t webos_shell_id;\n"
     "  struct wl_shell *wl_shell;\n"
     "  struct wl_webos_shell *webos_shell;\n"
     "  struct wl_webos_surface_group_compositor *webos_surface_group_compositor;\n")
edit("gdk/wayland/gdkdisplay-wayland.h",
     "#include <gdk/wayland/xdg-shell-unstable-v6-client-protocol.h>\n",
     "#include <gdk/wayland/xdg-shell-unstable-v6-client-protocol.h>\n"
     '#include "webos-request-order.h"\n'
     "#include <gdk/wayland/webos-shell-client-protocol.h>\n"
     "#include <gdk/wayland/webos-surface-group-client-protocol.h>\n"
     "#undef wl_proxy_marshal_flags\n")
edit("gdk/wayland/gdkdisplay-wayland.c",
     '  else if (strcmp (interface, "zxdg_shell_v6") == 0)\n',
     '  else if (strcmp (interface, "wl_shell") == 0)\n'
     '    {\n'
     '      display_wayland->wl_shell_id = id;\n'
     '    }\n'
     '  else if (strcmp (interface, "wl_webos_shell") == 0)\n'
     '    {\n'
     '      display_wayland->webos_shell_id = id;\n'
     '    }\n'
     '  else if (strcmp (interface, "wl_webos_surface_group_compositor") == 0)\n'
     '    {\n'
     '      display_wayland->webos_surface_group_compositor =\n'
     '        wl_registry_bind (display_wayland->wl_registry, id,\n'
     '                          &wl_webos_surface_group_compositor_interface, 1);\n'
     '    }\n'
     '  else if (strcmp (interface, "zxdg_shell_v6") == 0)\n')
edit("gdk/wayland/gdkdisplay-wayland.c",
     "  else\n    {\n      g_warning (\"The Wayland compositor does not provide any supported shell interface, \"",
     "  else if (display_wayland->wl_shell_id && display_wayland->webos_shell_id)\n"
     "    {\n"
     "      /* webOS TV compositor: no xdg_shell, only wl_shell + LG's wl_webos_shell */\n"
     "      display_wayland->shell_variant = GDK_WAYLAND_SHELL_VARIANT_WEBOS;\n"
     "      display_wayland->wl_shell =\n"
     "        wl_registry_bind (display_wayland->wl_registry, display_wayland->wl_shell_id,\n"
     "                          &wl_shell_interface, 1);\n"
     "      display_wayland->webos_shell =\n"
     "        wl_registry_bind (display_wayland->wl_registry, display_wayland->webos_shell_id,\n"
     "                          &wl_webos_shell_interface, 1);\n"
     "    }\n"
     "  else\n    {\n      g_warning (\"The Wayland compositor does not provide any supported shell interface, \"")

# seats: on webOS there is no wl_data_device_manager, so seat creation (postponed until it exists) would never
# happen -> run the postponed seat closures right after choosing the webOS shell
edit("gdk/wayland/gdkdisplay-wayland.c",
     "      display_wayland->webos_shell =\n"
     "        wl_registry_bind (display_wayland->wl_registry, display_wayland->webos_shell_id,\n"
     "                          &wl_webos_shell_interface, 1);\n"
     "    }\n",
     "      display_wayland->webos_shell =\n"
     "        wl_registry_bind (display_wayland->wl_registry, display_wayland->webos_shell_id,\n"
     "                          &wl_webos_shell_interface, 1);\n\n"
     "      /* no wl_data_device_manager on webOS: create the postponed seats without it (no clipboard / DnD) */\n"
     "      if (!display_wayland->data_device_manager)\n"
     "        {\n"
     "          GList *iter = display_wayland->on_has_globals_closures;\n\n"
     "          while (iter != NULL)\n"
     "            {\n"
     "              GList *next = iter->next;\n"
     "              OnHasGlobalsClosure *closure = iter->data;\n\n"
     "              if (closure->handler == seat_added_closure_run)\n"
     "                {\n"
     "                  closure->handler (display_wayland, closure);\n"
     "                  g_free (closure);\n"
     "                  display_wayland->on_has_globals_closures =\n"
     "                    g_list_delete_link (display_wayland->on_has_globals_closures, iter);\n"
     "                }\n"
     "              iter = next;\n"
     "            }\n"
     "          wl_display_roundtrip (display_wayland->wl_display);\n"
     "        }\n"
     "    }\n")
D = "gdk/wayland/gdkdevice-wayland.c"
edit(D, "  seat->data_device =\n    wl_data_device_manager_get_data_device (display_wayland->data_device_manager,\n"
        "                                            seat->wl_seat);\n"
        "  seat->drop_context = _gdk_wayland_drop_context_new (display,\n"
        "                                                      seat->data_device);\n"
        "  wl_data_device_add_listener (seat->data_device,\n"
        "                               &data_device_listener, seat);\n",
     "  if (display_wayland->data_device_manager)   /* absent on webOS */\n"
     "    {\n"
     "      seat->data_device =\n        wl_data_device_manager_get_data_device (display_wayland->data_device_manager,\n"
     "                                                seat->wl_seat);\n"
     "      seat->drop_context = _gdk_wayland_drop_context_new (display,\n"
     "                                                          seat->data_device);\n"
     "      wl_data_device_add_listener (seat->data_device,\n"
     "                                   &data_device_listener, seat);\n"
     "    }\n")
edit(D, "  display_wayland = GDK_WAYLAND_DISPLAY (wayland_seat->display);\n\n"
        "  wl_data_device_set_selection (wayland_seat->data_device, source,\n",
     "  display_wayland = GDK_WAYLAND_DISPLAY (wayland_seat->display);\n\n"
     "  if (!wayland_seat->data_device)   /* no clipboard on webOS */\n"
     "    return;\n\n"
     "  wl_data_device_set_selection (wayland_seat->data_device, source,\n")
edit(D, "  if (seat->master_pointer)\n    gdk_drag_context_set_device (seat->drop_context, seat->master_pointer);\n"
        "  else if (seat->touch_master)\n",
     "  if (!seat->drop_context)   /* no data device (webOS) */\n    return;\n\n"
     "  if (seat->master_pointer)\n    gdk_drag_context_set_device (seat->drop_context, seat->master_pointer);\n"
     "  else if (seat->touch_master)\n")
edit("gdk/wayland/gdkselection-wayland.c",
     "  else\n    {\n      source = wl_data_device_manager_create_data_source (display_wayland->data_device_manager);\n",
     "  else if (display_wayland->data_device_manager)   /* absent on webOS */\n"
     "    {\n      source = wl_data_device_manager_create_data_source (display_wayland->data_device_manager);\n")
edit("gdk/wayland/gdkdnd-wayland.c",
     "  GdkWaylandDragContext *context_wayland;\n  GdkDragContext *context;\n  GList *l;\n\n"
     "  context_wayland = g_object_new (GDK_TYPE_WAYLAND_DRAG_CONTEXT, NULL);\n",
     "  GdkWaylandDragContext *context_wayland;\n  GdkDragContext *context;\n  GList *l;\n\n"
     "  if (!GDK_WAYLAND_DISPLAY (gdk_window_get_display (window))->data_device_manager)\n"
     "    return NULL;   /* no drag and drop without wl_data_device_manager (webOS) */\n\n"
     "  context_wayland = g_object_new (GDK_TYPE_WAYLAND_DRAG_CONTEXT, NULL);\n")

# ---------------------------------------------------------------- window
W = "gdk/wayland/gdkwindow-wayland.c"
edit(W, "    struct zxdg_popup_v6 *zxdg_popup_v6;\n",
     "    struct zxdg_popup_v6 *zxdg_popup_v6;\n\n"
     "    /* webOS: legacy wl_shell surface + LG's webOS shell surface */\n"
     "    struct wl_shell_surface *wl_shell_surface;\n"
     "    struct wl_webos_shell_surface *webos_shell_surface;\n"
     "    gboolean webos_popup;\n"
     "    guint32 webos_state;                                  /* toplevel: last state LSM reported, 0 = none yet */\n"
     "    guint webos_shown;                                    /* toplevel: counts up with every show */\n"
     "    struct wl_webos_surface_group *webos_group;           /* toplevel: group owned by this window */\n"
     "    struct wl_webos_surface_group *webos_group_client;    /* toplevel: non-owner handle of that group */\n"
     "    struct wl_webos_surface_group *webos_group_attached;  /* popup: the handle it is attached with */\n"
     "    GdkWindow *webos_group_owner;                         /* popup: the toplevel owning that group */\n")
edit(W, "  return (impl->display_server.xdg_surface ||\n          impl->display_server.zxdg_surface_v6);",
     "  return (impl->display_server.xdg_surface ||\n          impl->display_server.zxdg_surface_v6 ||\n"
     "          impl->display_server.wl_shell_surface);")
edit(W, "  return (impl->display_server.xdg_toplevel ||\n          impl->display_server.zxdg_toplevel_v6);",
     "  return (impl->display_server.xdg_toplevel ||\n          impl->display_server.zxdg_toplevel_v6 ||\n"
     "          (impl->display_server.wl_shell_surface && !impl->display_server.webos_popup));")
edit(W, "  return (impl->display_server.xdg_popup ||\n          impl->display_server.zxdg_popup_v6);",
     "  return (impl->display_server.xdg_popup ||\n          impl->display_server.zxdg_popup_v6 ||\n"
     "          (impl->display_server.wl_shell_surface && impl->display_server.webos_popup));")
# popups have no ack in wl_shell: return after the initial-configure bookkeeping
edit(W, "  else if (impl->display_server.zxdg_popup_v6)\n    {\n      zxdg_surface_v6_ack_configure (impl->display_server.zxdg_surface_v6,\n                                     serial);\n      return;\n    }\n",
     "  else if (impl->display_server.zxdg_popup_v6)\n    {\n      zxdg_surface_v6_ack_configure (impl->display_server.zxdg_surface_v6,\n                                     serial);\n      return;\n    }\n"
     "  else if (impl->display_server.webos_popup)\n    {\n      return;\n    }\n")

# webOS resources + simulated configure, inserted before gdk_wayland_window_create_xdg_toplevel
WEBOS_FUNCS = r'''
/* ---- webOS (LG TV) shell: wl_shell + wl_webos_shell ------------------------------------------------- */

/* The app window is fullscreen (not maximized: a maximized, decorated GtkWindow reserves a client-side titlebar).
 * Applications should not switch to a fullscreen UI for it (webfox: browser.fullscreen.autohide=false). */
#define WEBOS_GDK_WINDOW_STATE GDK_WINDOW_STATE_FULLSCREEN

/* the most recent app window with a surface group: fallback for popups whose parent chain has none */
static GdkWindow *webos_last_owner;

/* when a popup layer was last mapped */
static gint64 webos_popup_mapped_time;

/* LSM takes keyboard focus from the app window when a popup layer appears, and while the app window is busy
 * (Firefox) it only gives it back when the popup is gone - applications close popups on focus-out. Called on
 * wl_keyboard.leave of the focused window: if a popup was mapped just before, ask LSM to give the focus back to the
 * group owner. A focus change long after that (app switch) is left alone. */
gboolean
_gdk_wayland_window_webos_reclaim_focus (GdkWindow *window)
{
  GdkWindowImplWayland *impl;

  if (!window || GDK_WINDOW_DESTROYED (window) || !GDK_IS_WINDOW_IMPL_WAYLAND (window->impl))
    return FALSE;
  impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);
  if (!impl->display_server.webos_group || !webos_popup_mapped_time ||
      g_get_monotonic_time () - webos_popup_mapped_time > G_USEC_PER_SEC)
    return FALSE;
  webos_popup_mapped_time = 0;
  g_debug ("webos: keyboard focus left %p after a popup was mapped, reclaiming it", window);
  wl_webos_surface_group_focus_owner (impl->display_server.webos_group);
  return TRUE;
}

static void
webos_get_output_size (GdkWindow *window, int *width, int *height)
{
  GdkDisplay *display = gdk_window_get_display (window);
  GdkMonitor *monitor = gdk_display_get_n_monitors (display) > 0 ? gdk_display_get_monitor (display, 0) : NULL;
  GdkRectangle geometry = { 0, 0, 1920, 1080 };

  if (monitor)
    gdk_monitor_get_geometry (monitor, &geometry);
  *width = geometry.width > 0 ? geometry.width : 1920;
  *height = geometry.height > 0 ? geometry.height : 1080;
}

/* wl_shell has no configure handshake: feed size + state through the xdg path */
static void
webos_simulate_configure (GdkWindow *window, int width, int height, GdkWindowState state)
{
  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);

  g_debug ("webos: configure %p %dx%d state 0x%x", window, width, height, state);
  impl->pending.state |= state;
  impl->pending.width = width;
  impl->pending.height = height;
  gdk_wayland_window_handle_configure (window, 0);
}

/* The webOS compositor gives the app window keyboard focus without wl_keyboard.enter (remote input arrives via the
 * pointer, text via LG's text_model), so GDK never emits focus-in - and GTK/Firefox then ignore text input
 * ("caller isn't focused window"). Synthesize the focus change from the window's webOS state instead. */
static void
webos_set_focus (GdkWindow *window, gboolean in)
{
  GdkDisplay *display = gdk_window_get_display (window);
  GdkSeat *seat = gdk_display_get_default_seat (display);
  gboolean focused = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), "webos-focused"));
  GdkEvent *event;

  if (focused == in || !seat || !gdk_seat_get_keyboard (seat))
    return;
  g_object_set_data (G_OBJECT (window), "webos-focused", GINT_TO_POINTER (in));
  g_debug ("webos: focus %s %p", in ? "in" : "out", window);

  event = gdk_event_new (GDK_FOCUS_CHANGE);
  event->focus_change.window = g_object_ref (window);
  event->focus_change.send_event = FALSE;
  event->focus_change.in = in;
  gdk_event_set_device (event, gdk_seat_get_keyboard (seat));
  gdk_event_set_seat (event, seat);
  _gdk_wayland_display_deliver_event (display, event);
}

/* GtkWindow computes its natural size when it is shown - after the simulated initial configure. Re-send the
 * fullscreen configure once GTK's own resize (GTK_PRIORITY_RESIZE = HIGH_IDLE + 10) has run. */
static gboolean
webos_resend_configure_idle (gpointer data)
{
  GdkWindow *window = GDK_WINDOW (data);

  if (!GDK_WINDOW_DESTROYED (window) && is_realized_toplevel (window))
    {
      int width, height;

      webos_get_output_size (window, &width, &height);
      webos_simulate_configure (window, width, height,
                                WEBOS_GDK_WINDOW_STATE | GDK_WINDOW_STATE_FOCUSED);
      webos_set_focus (window, TRUE);
    }
  g_object_unref (window);
  return G_SOURCE_REMOVE;
}

static void
webos_wl_shell_surface_ping (void *data, struct wl_shell_surface *shell_surface, uint32_t serial)
{
  wl_shell_surface_pong (shell_surface, serial);
}

static void
webos_wl_shell_surface_configure (void *data, struct wl_shell_surface *shell_surface,
                                  uint32_t edges, int32_t width, int32_t height)
{
  GdkWindow *window = GDK_WINDOW (data);

  if (width > 0 && height > 0)
    webos_simulate_configure (window, width, height, WEBOS_GDK_WINDOW_STATE | GDK_WINDOW_STATE_FOCUSED);
}

static void
webos_wl_shell_surface_popup_done (void *data, struct wl_shell_surface *shell_surface)
{
}

static const struct wl_shell_surface_listener webos_wl_shell_surface_listener = {
  webos_wl_shell_surface_ping,
  webos_wl_shell_surface_configure,
  webos_wl_shell_surface_popup_done,
};

static void
webos_state_changed (void *data, struct wl_webos_shell_surface *s, uint32_t state)
{
  GdkWindow *window = GDK_WINDOW (data);
  GdkWindowState gstate = GDK_WINDOW_STATE_FOCUSED;
  int width, height;

  GDK_WINDOW_IMPL_WAYLAND (window->impl)->display_server.webos_state = state;
  switch (state)
    {
    case WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN:
      gstate |= WEBOS_GDK_WINDOW_STATE;
      break;
    case WL_WEBOS_SHELL_SURFACE_STATE_MAXIMIZED:
      gstate |= GDK_WINDOW_STATE_MAXIMIZED;
      break;
    case WL_WEBOS_SHELL_SURFACE_STATE_MINIMIZED:
      gstate = GDK_WINDOW_STATE_ICONIFIED;
      break;
    default:
      break;
    }
  webos_get_output_size (window, &width, &height);
  webos_simulate_configure (window, width, height, gstate);
  webos_set_focus (window, state != WL_WEBOS_SHELL_SURFACE_STATE_MINIMIZED);
}

static void
webos_position_changed (void *data, struct wl_webos_shell_surface *s, int32_t x, int32_t y)
{
}

static void
webos_close (void *data, struct wl_webos_shell_surface *s)
{
  gdk_wayland_window_handle_close (GDK_WINDOW (data));
}

static void
webos_exposed (void *data, struct wl_webos_shell_surface *s, struct wl_array *rectangles)
{
}

static void
webos_state_about_to_change (void *data, struct wl_webos_shell_surface *s, uint32_t state)
{
}

static void
webos_addon_status_changed (void *data, struct wl_webos_shell_surface *s, uint32_t status)
{
}

static const struct wl_webos_shell_surface_listener webos_shell_surface_listener = {
  webos_state_changed,
  webos_position_changed,
  webos_close,
  webos_exposed,
  webos_state_about_to_change,
  webos_addon_status_changed,
};

/* LSM shows one fullscreen window per application: a second toplevel (Firefox's About, Library, Page Info) minimizes
 * the first, and when it closes LSM leaves the application instead of going back (webfox #54). So before the window in
 * front is unmapped, ask for the one shown before it. */
static void
webos_raise_previous (GdkWindow *window)
{
  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);
  GdkWindow *previous = NULL;
  guint shown = 0;
  GList *toplevels, *l;

  if (!impl->display_server.webos_shell_surface ||
      impl->display_server.webos_state == WL_WEBOS_SHELL_SURFACE_STATE_MINIMIZED)
    return;
  toplevels = gdk_screen_get_toplevel_windows (gdk_window_get_screen (window));
  for (l = toplevels; l; l = l->next)
    {
      GdkWindow *w = l->data;
      GdkWindowImplWayland *w_impl;

      if (w == window || GDK_WINDOW_DESTROYED (w) || !GDK_IS_WINDOW_IMPL_WAYLAND (w->impl))
        continue;
      w_impl = GDK_WINDOW_IMPL_WAYLAND (w->impl);
      if (w_impl->display_server.webos_shell_surface && w_impl->display_server.webos_shown > shown)
        {
          previous = w;
          shown = w_impl->display_server.webos_shown;
        }
    }
  g_list_free (toplevels);
  if (!previous)
    return;
  g_debug ("webos: %p closes, back to %p", window, previous);
  wl_webos_shell_surface_set_state (GDK_WINDOW_IMPL_WAYLAND (previous->impl)->display_server.webos_shell_surface,
                                    WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  webos_last_owner = previous;
}

static void
create_webos_toplevel_resources (GdkWindow *window)
{
  static guint shown_counter;
  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);
  GdkWaylandDisplay *display_wayland = GDK_WAYLAND_DISPLAY (gdk_window_get_display (window));
  const char *app_id = g_getenv ("APPID");   /* set by webOS's application manager */

  if (app_id == NULL)
    app_id = g_get_prgname ();
  impl->display_server.webos_state = 0;
  impl->display_server.webos_shown = ++shown_counter;

  impl->display_server.wl_shell_surface =
    wl_shell_get_shell_surface (display_wayland->wl_shell, impl->display_server.wl_surface);
  wl_shell_surface_add_listener (impl->display_server.wl_shell_surface,
                                 &webos_wl_shell_surface_listener, window);
  wl_shell_surface_set_toplevel (impl->display_server.wl_shell_surface);

  impl->display_server.webos_shell_surface =
    wl_webos_shell_get_shell_surface (display_wayland->webos_shell, impl->display_server.wl_surface);
  wl_webos_shell_surface_add_listener (impl->display_server.webos_shell_surface,
                                       &webos_shell_surface_listener, window);
  if (app_id)
    wl_webos_shell_surface_set_property (impl->display_server.webos_shell_surface, "appId", app_id);
  wl_webos_shell_surface_set_property (impl->display_server.webos_shell_surface, "displayAffinity", "0");
  /* the application handles the remote's Back key (webfox #48/#54). Without this, LG's system UI keeps Back and
   * may close the app (KeyFilters/systemUi.js reads this property of the active surface, or of its group's root);
   * popups follow their group root, so every toplevel claims it */
  wl_webos_shell_surface_set_property (impl->display_server.webos_shell_surface,
                                       "_WEBOS_ACCESS_POLICY_KEYS_BACK", "true");
  /* ... and on webOS 4.10 the property alone is not enough: Back comes only with the key mask (spikes/back-test).
   * The default mask has every key but Home, Back and Exit */
  wl_webos_shell_surface_set_key_mask (impl->display_server.webos_shell_surface,
                                       WL_WEBOS_SHELL_SURFACE_WEBOS_KEY_DEFAULT | WL_WEBOS_SHELL_SURFACE_WEBOS_KEY_BACK);
  wl_webos_shell_surface_set_state (impl->display_server.webos_shell_surface,
                                    WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);

  /* surface group rooted at this window: popups attach to it as anonymous layers */
  if (display_wayland->webos_surface_group_compositor && !impl->display_server.webos_group)
    {
      static guint group_counter;
      gchar *name = g_strdup_printf ("%s:%d:%u", app_id ? app_id : "gtk", (int) getpid (), ++group_counter);

      impl->display_server.webos_group =
        wl_webos_surface_group_compositor_create_surface_group (display_wayland->webos_surface_group_compositor,
                                                                impl->display_server.wl_surface, name);
      wl_webos_surface_group_allow_anonymous_layers (impl->display_server.webos_group, 1);
      /* Popups attach and detach through a second, non-owner handle: LSM refuses detach from the group owner
       * ("Detaching of root ... not allowed") but adds a z-order entry on every attach_anonymous, and when a
       * surface attached several times is destroyed it removes only one entry; the others dangle and the next
       * attach (which sorts the list) crashes the compositor (luna-surfacemanager webossurfacegroup.cpp). */
      impl->display_server.webos_group_client =
        wl_webos_surface_group_compositor_get_surface_group (display_wayland->webos_surface_group_compositor, name);
      webos_last_owner = window;
      g_debug ("webos: surface group %s", name);
      g_free (name);
    }
  g_idle_add_full (G_PRIORITY_DEFAULT_IDLE, webos_resend_configure_idle, g_object_ref (window), NULL);
}

static void
webos_popup_shell_surface_configure (void *data, struct wl_shell_surface *shell_surface,
                                     uint32_t edges, int32_t width, int32_t height)
{
  g_debug ("webos: popup %p: ignoring wl_shell configure %dx%d", data, width, height);
}

static const struct wl_shell_surface_listener webos_popup_shell_surface_listener = {
  webos_wl_shell_surface_ping,
  webos_popup_shell_surface_configure,
  webos_wl_shell_surface_popup_done,
};

/* the app window owning the surface group a popup belongs to (an open parent popup belongs to the same one) */
static GdkWindow *
webos_find_group_owner (GdkWindow *window)
{
  while (window)
    {
      GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);

      if (impl->display_server.webos_group_client)
        return window;
      if (impl->display_server.webos_group_owner)
        return impl->display_server.webos_group_owner;
      window = impl->transient_for;
    }
  return webos_last_owner;
}

static void
create_webos_popup_resources (GdkWindow *window, GdkWindow *parent)
{
  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);
  GdkWindowImplWayland *parent_impl = GDK_WINDOW_IMPL_WAYLAND (parent->impl);
  GdkWaylandDisplay *display_wayland = GDK_WAYLAND_DISPLAY (gdk_window_get_display (window));
  struct wl_webos_surface_group *group = NULL;
  GdkWindow *owner = webos_find_group_owner (parent);
  struct wl_surface *transient_parent = parent_impl->display_server.wl_surface;

  if (owner)
    {
      group = GDK_WINDOW_IMPL_WAYLAND (owner->impl)->display_server.webos_group_client;
      /* always the app window, also for popups of popups: nested transients are untested on LSM */
      transient_parent = GDK_WINDOW_IMPL_WAYLAND (owner->impl)->display_server.wl_surface;
    }
  impl->display_server.webos_popup = TRUE;
  impl->display_server.wl_shell_surface =
    wl_shell_get_shell_surface (display_wayland->wl_shell, impl->display_server.wl_surface);
  wl_shell_surface_add_listener (impl->display_server.wl_shell_surface,
                                 &webos_popup_shell_surface_listener, window);
  /* LG's compositor ignores the transient offset and stretches a popup in a surface group to the size of the
   * group's root (the app window): popups are layers covering the window and the application draws the popup
   * at the layer offset (object data "webos-layer-x/-y", see webos_layer_adjust () in gdkdevice-wayland.c) */
  wl_shell_surface_set_transient (impl->display_server.wl_shell_surface, transient_parent, 0, 0,
                                  WL_SHELL_SURFACE_TRANSIENT_INACTIVE);

  /* attached at most once at a time (hide detaches it again), see webos_group_client */
  if (group && !impl->display_server.webos_group_attached)
    {
      wl_webos_surface_group_attach_anonymous (group, impl->display_server.wl_surface,
                                               WL_WEBOS_SURFACE_GROUP_Z_HINT_TOP);
      impl->display_server.webos_group_attached = group;
      impl->display_server.webos_group_owner = owner;
      webos_popup_mapped_time = g_get_monotonic_time ();
    }
  else
    g_warning ("webos: popup %p has no surface group - the compositor will treat it as a separate window", window);

  /* root coordinates (x_root/y_root of events, used e.g. to close menus) are relative to the app window */
  if (g_object_get_data (G_OBJECT (window), "webos-layer"))
    {
      window->x = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), "webos-layer-x"));
      window->y = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), "webos-layer-y"));
    }
  g_debug ("webos: popup %p mapped at %d,%d %dx%d, group %p", window, window->x, window->y,
           window->width, window->height, group);
  impl->input_region_dirty = TRUE;
  gdk_wayland_window_sync_input_region (window);

  /* no configure will come: mark as configured so GDK starts drawing */
  gdk_wayland_window_handle_configure (window, 0);
}

'''
edit(W, "static void\ngdk_wayland_window_create_xdg_toplevel (GdkWindow *window)\n",
     WEBOS_FUNCS + "static void\ngdk_wayland_window_create_xdg_toplevel (GdkWindow *window)\n")
# toplevel creation
edit(W, "    case GDK_WAYLAND_SHELL_VARIANT_ZXDG_SHELL_V6:\n      create_zxdg_toplevel_v6_resources (window);\n      break;\n    }\n",
     "    case GDK_WAYLAND_SHELL_VARIANT_ZXDG_SHELL_V6:\n      create_zxdg_toplevel_v6_resources (window);\n      break;\n"
     "    case GDK_WAYLAND_SHELL_VARIANT_WEBOS:\n      create_webos_toplevel_resources (window);\n      break;\n    }\n")
edit(W, "  if (impl->hint == GDK_WINDOW_TYPE_HINT_DIALOG)\n    _gdk_wayland_screen_add_orphan_dialog (window);\n\n  wl_surface_commit (impl->display_server.wl_surface);\n}\n",
     "  if (impl->hint == GDK_WINDOW_TYPE_HINT_DIALOG)\n    _gdk_wayland_screen_add_orphan_dialog (window);\n\n  wl_surface_commit (impl->display_server.wl_surface);\n\n"
     "  if (display_wayland->shell_variant == GDK_WAYLAND_SHELL_VARIANT_WEBOS)\n"
     "    {\n"
     "      /* wl_shell sends no initial configure: start fullscreen at output size right away */\n"
     "      int width, height;\n\n"
     "      webos_get_output_size (window, &width, &height);\n"
     "      webos_simulate_configure (window, width, height,\n"
     "                                WEBOS_GDK_WINDOW_STATE | GDK_WINDOW_STATE_FOCUSED);\n"
     "    }\n}\n")

p = os.path.join(mod, W)
s = open(p).read()
# popup creation: insert a webOS branch before the xdg positioner is built (create_dynamic_positioner() only knows
# the xdg variants and asserts otherwise - every move_to_rect popup, e.g. Firefox's panels, would abort)
anchor = "gdk_wayland_window_create_xdg_popup (GdkWindow      *window,"
if anchor not in s:
    sys.exit("popup function anchor not found")
start = s.index(anchor)
sw = s.index("  if ((display->current_popups &&\n", start)
s = s[:sw] + ("  /* webOS popups are not tracked in current_popups: Firefox keeps several open at once (menu,\n"
              "   * tooltip, panel), the 'top most parent' rule of xdg popups would reject them */\n"
              "  if (display->shell_variant == GDK_WAYLAND_SHELL_VARIANT_WEBOS)\n"
              "    {\n"
              "      gdk_window_freeze_updates (window);\n"
              "      create_webos_popup_resources (window, parent);\n"
              "      return;\n"
              "    }\n\n") + s[sw:]
open(p, "w").write(s)

# destroy (hide): release the webOS role objects like the xdg ones, keeping freeze/thaw balanced
edit(W, "      if (impl->display_server.zxdg_surface_v6)\n        {\n          zxdg_surface_v6_destroy",
     "      if (impl->display_server.wl_shell_surface)\n"
     "        {\n"
     "          webos_raise_previous (window);\n"
     "          if (is_external_surface (window))\n"
     "            {\n"
     "              /* unmap before leaving the group: a detached surface is a standalone window */\n"
     "              wl_surface_attach (impl->display_server.wl_surface, NULL, 0, 0);\n"
     "              wl_surface_commit (impl->display_server.wl_surface);\n"
     "            }\n"
     "          g_object_set_data (G_OBJECT (window), \"webos-layer\", NULL);\n"
     "          impl->input_region_dirty = TRUE;\n"
     "          if (impl->display_server.webos_group_attached)\n"
     "            {\n"
     "              wl_webos_surface_group_detach (impl->display_server.webos_group_attached,\n"
     "                                             impl->display_server.wl_surface);\n"
     "              impl->display_server.webos_group_attached = NULL;\n"
     "              impl->display_server.webos_group_owner = NULL;\n"
     "            }\n"
     "          if (impl->display_server.webos_group)\n"
     "            {\n"
     "              /* popups still in the group (e.g. a noautohide panel) leave it first: their group pointer would\n"
     "               * dangle once the group is destroyed */\n"
     "              GList *toplevels = gdk_screen_get_toplevel_windows (gdk_window_get_screen (window)), *l;\n\n"
     "              for (l = toplevels; l; l = l->next)\n"
     "                {\n"
     "                  GdkWindow *w = l->data;\n"
     "                  GdkWindowImplWayland *w_impl;\n\n"
     "                  if (w == window || !GDK_IS_WINDOW_IMPL_WAYLAND (w->impl))\n"
     "                    continue;\n"
     "                  w_impl = GDK_WINDOW_IMPL_WAYLAND (w->impl);\n"
     "                  if (w_impl->display_server.webos_group_owner == window)\n"
     "                    {\n"
     "                      if (w_impl->display_server.webos_group_attached)\n"
     "                        wl_webos_surface_group_detach (w_impl->display_server.webos_group_attached,\n"
     "                                                       w_impl->display_server.wl_surface);\n"
     "                      w_impl->display_server.webos_group_attached = NULL;\n"
     "                      w_impl->display_server.webos_group_owner = NULL;\n"
     "                    }\n"
     "                }\n"
     "              g_list_free (toplevels);\n"
     "              if (webos_last_owner == window)\n"
     "                webos_last_owner = NULL;\n"
     "              /* the non-owner handle first, then the group */\n"
     "              if (impl->display_server.webos_group_client)\n"
     "                wl_webos_surface_group_destroy (impl->display_server.webos_group_client);\n"
     "              impl->display_server.webos_group_client = NULL;\n"
     "              wl_webos_surface_group_destroy (impl->display_server.webos_group);\n"
     "              impl->display_server.webos_group = NULL;\n"
     "            }\n"
     "          if (impl->display_server.webos_shell_surface)\n"
     "            {\n"
     "              wl_webos_shell_surface_destroy (impl->display_server.webos_shell_surface);\n"
     "              impl->display_server.webos_shell_surface = NULL;\n"
     "            }\n"
     "          wl_shell_surface_destroy (impl->display_server.wl_shell_surface);\n"
     "          impl->display_server.wl_shell_surface = NULL;\n"
     "          impl->display_server.webos_popup = FALSE;\n"
     "          if (!impl->initial_configure_received)\n"
     "            gdk_window_thaw_updates (window);\n"
     "          else\n"
     "            impl->initial_configure_received = FALSE;\n"
     "        }\n"
     "      if (impl->display_server.zxdg_surface_v6)\n        {\n          zxdg_surface_v6_destroy")

# external surfaces (webfox on webOS): without wl_subcompositor Firefox renders directly to the toplevel's
# wl_surface. A window flagged with the object data "gdk-wayland-external-surface" gets no SHM buffers from GDK
# (like the EGL case: 1x1 image surface), keeps its wl_surface across hide/show (only the buffer is detached) and
# on destroy leaves the wl_surface to the application, which destroys it.
edit(W, "static void\ngdk_wayland_window_ensure_cairo_surface (GdkWindow *window)\n{\n"
        "  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);\n\n"
        "  /* If we are drawing using OpenGL then we only need a logical 1x1 surface. */\n"
        "  if (impl->display_server.egl_window)\n",
     "static gboolean\nis_external_surface (GdkWindow *window)\n{\n"
     "  return g_object_get_data (G_OBJECT (window), \"gdk-wayland-external-surface\") != NULL;\n}\n\n"
     "static void\ngdk_wayland_window_ensure_cairo_surface (GdkWindow *window)\n{\n"
     "  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);\n\n"
     "  /* If we are drawing using OpenGL (or the application draws to the surface itself) then we only need a\n"
     "   * logical 1x1 surface. */\n"
     "  if (impl->display_server.egl_window || is_external_surface (window))\n")
edit(W, "      wl_surface_destroy (impl->display_server.wl_surface);\n"
        "      impl->display_server.wl_surface = NULL;\n"
        "      g_clear_pointer (&impl->surface_callback, wl_callback_destroy);\n",
     "      if (is_external_surface (window))\n"
     "        {\n"
     "          /* owned by the application: keep it for the next show, only unmap it */\n"
     "          wl_surface_attach (impl->display_server.wl_surface, NULL, 0, 0);\n"
     "          wl_surface_commit (impl->display_server.wl_surface);\n"
     "        }\n"
     "      else\n"
     "        {\n"
     "          wl_surface_destroy (impl->display_server.wl_surface);\n"
     "          impl->display_server.wl_surface = NULL;\n"
     "        }\n"
     "      g_clear_pointer (&impl->surface_callback, wl_callback_destroy);\n")
edit(W, "  g_return_if_fail (!foreign_destroy);\n\n  gdk_wayland_window_hide_surface (window);\n}\n",
     "  g_return_if_fail (!foreign_destroy);\n\n  gdk_wayland_window_hide_surface (window);\n\n"
     "  /* the application destroys an external wl_surface itself */\n"
     "  if (is_external_surface (window))\n"
     "    GDK_WINDOW_IMPL_WAYLAND (window->impl)->display_server.wl_surface = NULL;\n}\n")

# no wl_subcompositor (webOS): GDK maps transient temp windows (tooltips) as subsurfaces and dereferences the missing
# subcompositor -> map them as (webOS) popups instead
edit(W, "should_map_as_subsurface (GdkWindow *window)\n{\n  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);\n\n",
     "should_map_as_subsurface (GdkWindow *window)\n{\n  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);\n\n"
     "  if (!GDK_WAYLAND_DISPLAY (gdk_window_get_display (window))->subcompositor)\n"
     "    return FALSE;\n\n")
edit(W, "  /* Ideally, popup would be temp windows with a parent and grab */\n  if (GDK_WINDOW_TYPE (window) == GDK_WINDOW_TEMP)\n    {\n",
     "  /* Ideally, popup would be temp windows with a parent and grab */\n  if (GDK_WINDOW_TYPE (window) == GDK_WINDOW_TEMP)\n    {\n"
     "      /* without subsurfaces (webOS), a temp window with a parent (tooltip) can only be a popup */\n"
     "      if (impl->transient_for &&\n"
     "          !GDK_WAYLAND_DISPLAY (gdk_window_get_display (window))->subcompositor)\n"
     "        return TRUE;\n\n")

edit("gdk/wayland/gdkprivate-wayland.h", "GdkWindow * gdk_wayland_device_get_focus (GdkDevice *device);\n",
     "GdkWindow * gdk_wayland_device_get_focus (GdkDevice *device);\n"
     "void _gdk_wayland_webos_layer_moved (GdkWindow *window);\n"
     "gboolean _gdk_wayland_window_webos_reclaim_focus (GdkWindow *window);\n")

# webOS: LSM moves keyboard focus away from the app window for ~70 ms whenever a surface-group layer (a popup) is
# mapped, then gives it back (spikes/layer-test/layertest4.c, every layer setup). Reporting that blip makes
# applications treat it as deactivation and close the popup (Firefox rolls up menus on focus-out), so on webOS a
# wl_keyboard.leave is reported only if no enter for the same window follows within a grace period.
D = "gdk/wayland/gdkdevice-wayland.c"
edit(D, "static void\nkeyboard_handle_enter (void",
     "#define WEBOS_LEAVE_GRACE_MS 250\n\n"
     "static void keyboard_handle_leave (void *data, struct wl_keyboard *keyboard, uint32_t serial,\n"
     "                                   struct wl_surface *surface);\n\n"
     "static gboolean\n"
     "webos_deferred_leave (gpointer data)\n"
     "{\n"
     "  GdkWaylandSeat *seat = data;\n"
     "  uint32_t serial = GPOINTER_TO_UINT (g_object_get_data (G_OBJECT (seat), \"webos-leave-serial\"));\n\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-source\", NULL);\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-now\", GINT_TO_POINTER (1));\n"
     "  keyboard_handle_leave (seat, NULL, serial, NULL);\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-now\", NULL);\n"
     "  return G_SOURCE_REMOVE;\n"
     "}\n\n"
     "/* TRUE if the leave is deferred */\n"
     "static gboolean\n"
     "webos_defer_leave (GdkWaylandSeat *seat, uint32_t serial)\n"
     "{\n"
     "  if (!GDK_WAYLAND_DISPLAY (seat->display)->webos_shell ||\n"
     "      g_object_get_data (G_OBJECT (seat), \"webos-leave-now\"))\n"
     "    return FALSE;\n\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-serial\", GUINT_TO_POINTER (serial));\n"
     "  if (!g_object_get_data (G_OBJECT (seat), \"webos-leave-source\"))\n"
     "    {\n"
     "      guint id = g_timeout_add_full (G_PRIORITY_DEFAULT, WEBOS_LEAVE_GRACE_MS, webos_deferred_leave,\n"
     "                                     g_object_ref (seat), g_object_unref);\n"
     "      g_object_set_data (G_OBJECT (seat), \"webos-leave-source\", GUINT_TO_POINTER (id));\n"
     "      _gdk_wayland_window_webos_reclaim_focus (seat->keyboard_focus);\n"
     "    }\n"
     "  return TRUE;\n"
     "}\n\n"
     "/* TRUE if this enter only ends a deferred leave of the same window: nothing to report */\n"
     "static gboolean\n"
     "webos_cancel_leave (GdkWaylandSeat *seat, GdkWindow *window)\n"
     "{\n"
     "  guint id = GPOINTER_TO_UINT (g_object_get_data (G_OBJECT (seat), \"webos-leave-source\"));\n\n"
     "  if (!id)\n"
     "    return FALSE;\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-source\", NULL);\n"
     "  g_source_remove (id);\n"
     "  if (window == seat->keyboard_focus)\n"
     "    return TRUE;\n"
     "  /* focus moved to another window: report the leave first */\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-now\", GINT_TO_POINTER (1));\n"
     "  keyboard_handle_leave (seat, NULL, GPOINTER_TO_UINT (g_object_get_data (G_OBJECT (seat), \"webos-leave-serial\")),\n"
     "                         NULL);\n"
     "  g_object_set_data (G_OBJECT (seat), \"webos-leave-now\", NULL);\n"
     "  return FALSE;\n"
     "}\n\n"
     "static void\nkeyboard_handle_enter (void")
edit(D, "  if (!GDK_IS_WINDOW (wl_surface_get_user_data (surface)))\n    return;\n\n"
        "  _gdk_wayland_display_update_serial (display, serial);\n\n"
        "  seat->keyboard_focus = wl_surface_get_user_data (surface);\n",
     "  if (!GDK_IS_WINDOW (wl_surface_get_user_data (surface)))\n    return;\n\n"
     "  _gdk_wayland_display_update_serial (display, serial);\n\n"
     "  if (webos_cancel_leave (seat, wl_surface_get_user_data (surface)))\n"
     "    return;\n\n"
     "  seat->keyboard_focus = wl_surface_get_user_data (surface);\n")
edit(D, "  if (!seat->keyboard_focus)\n    return;\n\n"
        "  /* gdk_window_is_destroyed() might already return TRUE for\n",
     "  if (!seat->keyboard_focus)\n    return;\n\n"
     "  if (webos_defer_leave (seat, serial))\n"
     "    return;\n\n"
     "  /* gdk_window_is_destroyed() might already return TRUE for\n")

# webOS popup layers: LG's compositor stretches every surface-group layer to the size of the group's root (the main
# window). A popup's wl_surface therefore covers the whole main window and the application draws the popup content at
# the layer offset (object data "webos-layer-x/-y", root size "webos-layer-w/-h", set by create_webos_popup_resources).
# GDK translates pointer coordinates back into popup coordinates and limits the input region to the popup rect.
D = "gdk/wayland/gdkdevice-wayland.c"
edit(D, "static void\npointer_handle_enter (void",
     "/* webOS popup layers (see gdkwindow-wayland.c): surface coordinates are relative to the full-window layer */\n"
     "static void\n"
     "webos_layer_adjust (GdkWindow *window, double *x, double *y)\n"
     "{\n"
     "  if (window && g_object_get_data (G_OBJECT (window), \"webos-layer\"))\n"
     "    {\n"
     "      int lx = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-x\"));\n"
     "      int ly = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-y\"));\n\n"
     "      *x -= lx;\n"
     "      *y -= ly;\n"
     "      /* the offset the stored pointer position is relative to, see _gdk_wayland_webos_layer_moved () */\n"
     "      g_object_set_data (G_OBJECT (window), \"webos-layer-ax\", GINT_TO_POINTER (lx));\n"
     "      g_object_set_data (G_OBJECT (window), \"webos-layer-ay\", GINT_TO_POINTER (ly));\n"
     "    }\n"
     "}\n\n"
     "/* A popup layer moved: the surface stays at 0,0, so the compositor sends no motion. Move the stored pointer\n"
     " * position of seats over the popup by the change of offset (button events use it). */\n"
     "void\n"
     "_gdk_wayland_webos_layer_moved (GdkWindow *window)\n"
     "{\n"
     "  int lx = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-x\"));\n"
     "  int ly = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-y\"));\n"
     "  int ax = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-ax\"));\n"
     "  int ay = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-ay\"));\n"
     "  GList *seats, *l;\n\n"
     "  if (lx == ax && ly == ay)\n"
     "    return;\n"
     "  seats = gdk_display_list_seats (gdk_window_get_display (window));\n"
     "  for (l = seats; l; l = l->next)\n"
     "    {\n"
     "      GdkWaylandSeat *seat = GDK_WAYLAND_SEAT (l->data);\n\n"
     "      if (seat->pointer_info.focus == window)\n"
     "        {\n"
     "          seat->pointer_info.surface_x += ax - lx;\n"
     "          seat->pointer_info.surface_y += ay - ly;\n"
     "        }\n"
     "    }\n"
     "  g_list_free (seats);\n"
     "  g_object_set_data (G_OBJECT (window), \"webos-layer-ax\", GINT_TO_POINTER (lx));\n"
     "  g_object_set_data (G_OBJECT (window), \"webos-layer-ay\", GINT_TO_POINTER (ly));\n"
     "}\n\n"
     "static void\npointer_handle_enter (void")
edit(D, "  seat->pointer_info.surface_x = wl_fixed_to_double (sx);\n  seat->pointer_info.surface_y = wl_fixed_to_double (sy);\n"
        "  seat->pointer_info.enter_serial = serial;\n",
     "  seat->pointer_info.surface_x = wl_fixed_to_double (sx);\n  seat->pointer_info.surface_y = wl_fixed_to_double (sy);\n"
     "  webos_layer_adjust (seat->pointer_info.focus, &seat->pointer_info.surface_x, &seat->pointer_info.surface_y);\n"
     "  seat->pointer_info.enter_serial = serial;\n")
edit(D, "  seat->pointer_info.time = time;\n  seat->pointer_info.surface_x = wl_fixed_to_double (sx);\n"
        "  seat->pointer_info.surface_y = wl_fixed_to_double (sy);\n",
     "  seat->pointer_info.time = time;\n  seat->pointer_info.surface_x = wl_fixed_to_double (sx);\n"
     "  seat->pointer_info.surface_y = wl_fixed_to_double (sy);\n"
     "  webos_layer_adjust (seat->pointer_info.focus, &seat->pointer_info.surface_x, &seat->pointer_info.surface_y);\n")
# input region of a layer popup: the popup rect at the layer offset (an unset region would be the whole window)
edit(W, "  if (impl->input_region != NULL)\n    wl_region = wl_region_from_cairo_region (GDK_WAYLAND_DISPLAY (gdk_window_get_display (window)),\n"
        "                                             impl->input_region);\n",
     "  if (g_object_get_data (G_OBJECT (window), \"webos-layer\"))\n"
     "    {\n"
     "      int lx = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-x\"));\n"
     "      int ly = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-y\"));\n"
     "      cairo_rectangle_int_t r = { 0, 0, window->width, window->height };\n"
     "      cairo_region_t *region = impl->input_region ? cairo_region_copy (impl->input_region)\n"
     "                                                  : cairo_region_create_rectangle (&r);\n\n"
     "      cairo_region_intersect_rectangle (region, &r);\n"
     "      cairo_region_translate (region, lx, ly);\n"
     "      wl_region = wl_region_from_cairo_region (GDK_WAYLAND_DISPLAY (gdk_window_get_display (window)), region);\n"
     "      cairo_region_destroy (region);\n"
     "    }\n"
     "  else if (impl->input_region != NULL)\n    wl_region = wl_region_from_cairo_region (GDK_WAYLAND_DISPLAY (gdk_window_get_display (window)),\n"
     "                                             impl->input_region);\n")

# webOS popup layers: window->x/y stays the layer offset (Firefox moves popups with gtk_window_move in
# parent-relative coordinates after setting the absolute offset) and the input region follows it
edit(W, "          window->x = x;\n          window->y = y;\n          impl->position_method = POSITION_METHOD_MOVE_RESIZE;\n",
     "          window->x = x;\n          window->y = y;\n          impl->position_method = POSITION_METHOD_MOVE_RESIZE;\n\n"
     "          if (g_object_get_data (G_OBJECT (window), \"webos-layer\"))\n"
     "            {\n"
     "              window->x = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-x\"));\n"
     "              window->y = GPOINTER_TO_INT (g_object_get_data (G_OBJECT (window), \"webos-layer-y\"));\n"
     "              impl->input_region_dirty = TRUE;\n"
     "              if (impl->display_server.webos_popup)\n"
     "                gdk_wayland_window_sync_input_region (window);\n"
     "              _gdk_wayland_webos_layer_moved (window);\n"
     "            }\n")
edit(W, "  if (!impl->opaque_region_dirty)\n    return;\n\n  if (impl->opaque_region != NULL)\n",
     "  if (!impl->opaque_region_dirty)\n    return;\n\n"
     "  if (g_object_get_data (G_OBJECT (window), \"webos-layer\"))\n"
     "    {\n"
     "      /* a popup-sized opaque region would cover the transparent layer at the window origin */\n"
     "      wl_surface_set_opaque_region (impl->display_server.wl_surface, NULL);\n"
     "      impl->opaque_region_dirty = FALSE;\n"
     "      return;\n"
     "    }\n\n"
     "  if (impl->opaque_region != NULL)\n")

# ---------------------------------------------------------------- keymaps (startup time, webfox #40)
# Every GdkWaylandSeat (the TV has three keyboards) compiled the same default evdev/pc105/us keymap from the XKB
# files, and every seat then re-parsed the identical compositor keymap, which xkbcommon >= 1.x rejects on the TV
# (a keycode above 0xfff). Compile the default keymap once per process and share it (xkb keymaps are immutable and
# reference counted; every GdkWaylandKeymap keeps its own xkb_state), and skip a compositor keymap identical to
# the last one that failed. Key mapping is unchanged.
K = "gdk/wayland/gdkkeys-wayland.c"
edit(K, """  GdkWaylandKeymap *keymap;
  struct xkb_context *context;
  struct xkb_rule_names names;

  keymap = g_object_new (_gdk_wayland_keymap_get_type(), NULL);

  context = xkb_context_new (0);
  if (G_UNLIKELY (!context))
    g_error ("Failed to create XKB context");

  names.rules = "evdev";
  names.model = "pc105";
  names.layout = "us";
  names.variant = "";
  names.options = "";
  keymap->xkb_keymap = xkb_keymap_new_from_names (context, &names, 0);
  if (G_UNLIKELY (!keymap->xkb_keymap))
    g_error ("Failed to create XKB keymap");

  keymap->xkb_state = xkb_state_new (keymap->xkb_keymap);
  if (G_UNLIKELY (!keymap->xkb_state))
    g_error ("Failed to create XKB state");
  xkb_context_unref (context);
""", """  GdkWaylandKeymap *keymap;
  /* compiled once per process, shared by all seats (webOS: three keyboards) */
  static struct xkb_keymap *default_xkb_keymap = NULL;

  keymap = g_object_new (_gdk_wayland_keymap_get_type(), NULL);

  if (!default_xkb_keymap)
    {
      struct xkb_context *context;
      struct xkb_rule_names names;

      context = xkb_context_new (0);
      if (G_UNLIKELY (!context))
        g_error ("Failed to create XKB context");

      names.rules = "evdev";
      names.model = "pc105";
      names.layout = "us";
      names.variant = "";
      names.options = "";
      default_xkb_keymap = xkb_keymap_new_from_names (context, &names, 0);
      if (G_UNLIKELY (!default_xkb_keymap))
        g_error ("Failed to create XKB keymap");
      xkb_context_unref (context);
    }
  keymap->xkb_keymap = xkb_keymap_ref (default_xkb_keymap);

  keymap->xkb_state = xkb_state_new (keymap->xkb_keymap);
  if (G_UNLIKELY (!keymap->xkb_state))
    g_error ("Failed to create XKB state");
""")
edit(K, """  GdkWaylandKeymap *keymap_wayland = GDK_WAYLAND_KEYMAP (keymap);
  struct xkb_context *context;
  struct xkb_keymap *xkb_keymap;
  char *map_str;

  context = xkb_context_new (0);
  if (G_UNLIKELY (!context))
    g_error ("Failed to create XKB context");

  map_str = mmap (NULL, size, PROT_READ, MAP_SHARED, fd, 0);
  if (map_str == MAP_FAILED)
    {
      close(fd);
      return;
    }
""", """  GdkWaylandKeymap *keymap_wayland = GDK_WAYLAND_KEYMAP (keymap);
  struct xkb_context *context;
  struct xkb_keymap *xkb_keymap;
  char *map_str;
  /* the last compositor keymap that failed to compile: identical copies (one per seat) fail the same way */
  static char *failed_map = NULL;
  static uint32_t failed_size = 0;

  map_str = mmap (NULL, size, PROT_READ, MAP_SHARED, fd, 0);
  if (map_str == MAP_FAILED)
    {
      close(fd);
      return;
    }

  if (failed_map && size == failed_size && memcmp (map_str, failed_map, size) == 0)
    {
      munmap (map_str, size);
      close (fd);
      return;
    }

  context = xkb_context_new (0);
  if (G_UNLIKELY (!context))
    g_error ("Failed to create XKB context");
""")
edit(K, """  xkb_keymap = xkb_keymap_new_from_string (context, map_str, format, 0);
  munmap (map_str, size);
  close (fd);

  if (!xkb_keymap)
    {
      g_warning ("Got invalid keymap from compositor, keeping previous/default one");
""", """  xkb_keymap = xkb_keymap_new_from_string (context, map_str, format, 0);
  if (!xkb_keymap)
    {
      g_free (failed_map);
      failed_map = g_memdup2 (map_str, size);
      failed_size = size;
    }
  munmap (map_str, size);
  close (fd);

  if (!xkb_keymap)
    {
      g_warning ("Got invalid keymap from compositor, keeping previous/default one");
""")

# ---------------------------------------------------------------- remote keys (webfox #48/#54)
# LG's remote sends keycodes from the TV's own XKB keycodes (/usr/share/X11/xkb/keycodes/lg): Back is
# <IR_KEY_BACK> = 420, above the evdev range (maximum 255) of the default keymap, so it has no keysym there, and
# deliver_key_event drops keys without one. LG's own keymap (rejected, see above) gives it a private keysym
# (Qt::Key_webOS_Back, 0x01200003). Map it to XF86Back: GTK applications know that one (Firefox: "BrowserBack").
D = "gdk/wayland/gdkdevice-wayland.c"
edit(D, "static void\ndeliver_key_event (GdkWaylandSeat *seat,\n",
     "#define WEBOS_KEYCODE_BACK 420        /* <IR_KEY_BACK> in the TV's keycodes/lg */\n"
     "#define WEBOS_KEYSYM_BACK  0x01200003 /* Qt::Key_webOS_Back in LG's keymap */\n\n"
     "static xkb_keysym_t\n"
     "webos_remote_keysym (uint32_t key, xkb_keysym_t sym)\n"
     "{\n"
     "  if (key == WEBOS_KEYCODE_BACK && (sym == XKB_KEY_NoSymbol || sym == WEBOS_KEYSYM_BACK))\n"
     "    return XKB_KEY_XF86Back;\n"
     "  return sym;\n"
     "}\n\n"
     "static void\ndeliver_key_event (GdkWaylandSeat *seat,\n")
edit(D, "  sym = xkb_state_key_get_one_sym (xkb_state, key);\n"
        "  layout = xkb_state_key_get_layout (xkb_state, key);\n"
        "  if (sym == XKB_KEY_NoSymbol)\n    return;\n",
     "  sym = xkb_state_key_get_one_sym (xkb_state, key);\n"
     "  layout = xkb_state_key_get_layout (xkb_state, key);\n"
     "  if (GDK_WAYLAND_DISPLAY (seat->display)->webos_shell)\n"
     "    {\n"
     "      sym = webos_remote_keysym (key, sym);\n"
     "      if (layout == XKB_LAYOUT_INVALID)   /* a key outside the keymap (Back) */\n"
     "        layout = 0;\n"
     "    }\n"
     "  if (sym == XKB_KEY_NoSymbol)\n    return;\n")

# ---------------------------------------------------------------- diff
lines = []
for root, _, files in os.walk(mod):
    for f in sorted(files):
        b = os.path.join(root, f)
        rel = os.path.relpath(b, mod)
        a = os.path.join(src, rel)
        try:
            new = open(b).read().splitlines(keepends=True)
            old = open(a).read().splitlines(keepends=True) if os.path.exists(a) else []
        except UnicodeDecodeError:
            continue
        if new != old:
            lines += difflib.unified_diff(old, new, f"a/{rel}" if old else "/dev/null", f"b/{rel}")
open(out, "w").writelines(lines)
shutil.rmtree(work)
print(f"wrote {out}: {sum(1 for l in lines if l.startswith('+') and not l.startswith('+++'))} lines added")
