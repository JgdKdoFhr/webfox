# Milestone 4: popups on LG's compositor (2026-12-21)

The webOS 4.x compositor (LSM, `surface-manager-starfish`, QtWayland 5.4 based; a relative of webOS OSE
`luna-surfacemanager`) has no `wl_subcompositor`, `xdg_shell` or viewporter. Findings from
`spikes/layer-test/layertest*.c` and Firefox runs on the C9.

## Popups as surface-group layers

- A plain `wl_shell` transient makes LSM treat the popup as a new app window and minimize the browser.
  Popups therefore join a surface group owned by the app window (`wl_webos_surface_group`, anonymous layers).
- LSM stretches every group layer to the size of the group root and ignores the transient offset. Popups are
  window-sized SHM layers with the content at the popup position (Firefox patch 0007, pref
  `widget.wayland.popup-layers`); GDK limits the input region to the popup rect and subtracts the offset from
  pointer coordinates.
- Alpha blending, input regions and 50 fps on the root with 1-3 extra layers all work (layertest, layertest2).

## Protocol order differs from the SDK

The request order of `wl_webos_surface_group` on the TV is create_layer, attach, attach_anonymous,
allow_anonymous_layers, detach, focus_owner, focus_layer, destroy (destroy = opcode 7). The SDK header and the
OSE XML put destroy at 5, which the TV runs as focus_owner. `patches/gtk/webos-surface-group.xml` follows the
TV. The authoritative source is the interface table in the TV's `/usr/lib/libwayland-webos-client.so`
(read it with `dlsym` on the TV), as for `text_model` before.

## The compositor crash (fixed)

Symptom: webfox "crashes" while menus and tooltips are used. The kernel log shows `MaliitServer main process
terminated with status 1` twice, then `surface-manager main process ... killed by SEGV signal`; LSM respawns,
every client loses its connection.

Cause (LSM `WebOSSurfaceGroup`, same code in OSE up to 2025):
- `attach_anonymous` appends a z-order entry on every call, without a duplicate check;
- `detach` sent on the group owner's handle is refused ("Detaching of root ... not allowed");
- destroying a surface removes only one of its entries;
- the next `attach_anonymous` sorts the list and calls `->z()` on the stale entries.

GDK used the owner handle, so every re-show of a popup added an entry; destroying such a popup armed the crash
and the next popup map triggered it. `layertest6` mode B reproduces it exactly; mode F does not crash.
Fix (GDK patch): popups attach and detach through a second, non-owner handle from `get_surface_group(name)`, so
each popup has at most one entry; on app window hide, attached popups are detached first, then the non-owner
handle and the group are destroyed. The wl_shell transient parent is always the app window.

False lead: free CMA (`CmaFree` in /proc/meminfo) drops to ~1 MB while webfox runs. On this kernel ordinary
application memory is taken from the CMA region first (a plain malloc test drains it 1:1) and the kernel
migrates it back when graphics needs it; a GPU client under that pressure ran fine.

## Keyboard focus

When a layer maps, LSM sends `wl_keyboard.leave` to the app window. In the spikes the focus came back after
~70 ms; with Firefox it only came back after the popup closed, and Firefox closes popups on focus-out. GDK
reports a leave only after 250 ms without a new enter, and sends `focus_owner` on the group when the leave
follows a popup map within 1 s.

## Debugging without root

- `WAYLAND_DEBUG=1` works (format `wl_surface#43`, not `@`); the launcher reads extra env from
  `/media/developer/temp/webfox-debug.env` and keeps the previous log as `/tmp/webfox.log.1`.
- Compositor liveness: a client doing one `wl_display_roundtrip` with a timeout.
- `dmesg` is readable; LSM crashes and restarts are logged there.
- Processes of the app user (uid of the IPK) cannot be inspected beyond `/proc/<pid>/status`; Firefox started
  from ssh (same user) can, including `/proc/<pid>/maps` and gdbserver.
