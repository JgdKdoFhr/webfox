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
edit("gdk/wayland/meson.build", "  ['cursor-shape-v1', 'private', ],\n",
     "  ['cursor-shape-v1', 'private', ],\n  ['webos-shell', 'private', ],\n")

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
     "  struct wl_webos_shell *webos_shell;\n")
edit("gdk/wayland/gdkdisplay-wayland.h",
     "#include <gdk/wayland/xdg-shell-unstable-v6-client-protocol.h>\n",
     "#include <gdk/wayland/xdg-shell-unstable-v6-client-protocol.h>\n"
     "#include <gdk/wayland/webos-shell-client-protocol.h>\n")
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
     "    gboolean webos_popup;\n")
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
                                GDK_WINDOW_STATE_FULLSCREEN | GDK_WINDOW_STATE_FOCUSED);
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
    webos_simulate_configure (window, width, height, GDK_WINDOW_STATE_FULLSCREEN | GDK_WINDOW_STATE_FOCUSED);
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

  switch (state)
    {
    case WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN:
      gstate |= GDK_WINDOW_STATE_FULLSCREEN;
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

static void
create_webos_toplevel_resources (GdkWindow *window)
{
  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);
  GdkWaylandDisplay *display_wayland = GDK_WAYLAND_DISPLAY (gdk_window_get_display (window));
  const char *app_id = g_getenv ("APPID");   /* set by webOS's application manager */

  if (app_id == NULL)
    app_id = g_get_prgname ();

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
  wl_webos_shell_surface_set_state (impl->display_server.webos_shell_surface,
                                    WL_WEBOS_SHELL_SURFACE_STATE_FULLSCREEN);
  g_idle_add_full (G_PRIORITY_DEFAULT_IDLE, webos_resend_configure_idle, g_object_ref (window), NULL);
}

static void
create_webos_popup_resources (GdkWindow *window, GdkWindow *parent)
{
  GdkWindowImplWayland *impl = GDK_WINDOW_IMPL_WAYLAND (window->impl);
  GdkWindowImplWayland *parent_impl = GDK_WINDOW_IMPL_WAYLAND (parent->impl);
  GdkWaylandDisplay *display_wayland = GDK_WAYLAND_DISPLAY (gdk_window_get_display (window));
  int x, y;

  /* wl_shell transients are positioned relative to the parent's surface; for move_to_rect popups
   * open below the anchor rectangle (no flipping/sliding: the TV window is fullscreen) */
  if (impl->position_method == POSITION_METHOD_MOVE_TO_RECT)
    {
      x = impl->pending_move_to_rect.rect.x;
      y = impl->pending_move_to_rect.rect.y + impl->pending_move_to_rect.rect.height;
    }
  else
    {
      x = window->x - parent->x;
      y = window->y - parent->y;
    }

  impl->display_server.webos_popup = TRUE;
  impl->display_server.wl_shell_surface =
    wl_shell_get_shell_surface (display_wayland->wl_shell, impl->display_server.wl_surface);
  wl_shell_surface_add_listener (impl->display_server.wl_shell_surface,
                                 &webos_wl_shell_surface_listener, window);
  wl_shell_surface_set_transient (impl->display_server.wl_shell_surface,
                                  parent_impl->display_server.wl_surface, x, y,
                                  WL_SHELL_SURFACE_TRANSIENT_INACTIVE);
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
     "                                GDK_WINDOW_STATE_FULLSCREEN | GDK_WINDOW_STATE_FOCUSED);\n"
     "    }\n}\n")

p = os.path.join(mod, W)
s = open(p).read()
# popup creation: insert a webOS branch before the xdg positioner is built (create_dynamic_positioner() only knows
# the xdg variants and asserts otherwise - every move_to_rect popup, e.g. Firefox's panels, would abort)
anchor = "gdk_wayland_window_create_xdg_popup (GdkWindow      *window,"
if anchor not in s:
    sys.exit("popup function anchor not found")
start = s.index(anchor)
sw = s.index("  if (impl->position_method == POSITION_METHOD_MOVE_TO_RECT)\n    positioner = create_dynamic_positioner", start)
s = s[:sw] + ("  if (display->shell_variant == GDK_WAYLAND_SHELL_VARIANT_WEBOS)\n"
              "    {\n"
              "      create_webos_popup_resources (window, parent);\n"
              "      return;\n"
              "    }\n\n") + s[sw:]
open(p, "w").write(s)

# destroy (hide): release the webOS role objects like the xdg ones, keeping freeze/thaw balanced
edit(W, "      if (impl->display_server.zxdg_surface_v6)\n        {\n          zxdg_surface_v6_destroy",
     "      if (impl->display_server.wl_shell_surface)\n"
     "        {\n"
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
