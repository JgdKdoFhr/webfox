#!/usr/bin/env bash
# Package the webOS build (build/obj-webos) as an unrooted native IPK: build/ipk/io.github.jgdkdofhr.webfox_<ver>_arm.ipk
#
#   <app>/bin/webfox     launcher (webos/launcher): environment, profile dir, log /tmp/webfox.log
#   <app>/firefox/       Firefox (./mach package staging dir) + webos/chrome: defaults/pref/autoconfig.js, webfox.cfg,
#                        webfox/WebfoxMemoryGuard.sys.mjs (tab limiter, memory watchdog, blank new tab, WebGL menu item)
#                        webfox/WebfoxRemote.sys.mjs + WebfoxSpatialNav{Child,Parent}.sys.mjs (the remote's Back and
#                        arrow keys), webfox/WebfoxTvMode.sys.mjs (YouTube's TV interface)
#   <app>/lib/           GTK stack + everything else the TV lacks (tools/bundle-libs.py), IM module
#   <app>/share/         GSettings schemas, the webfox GTK theme (share/themes/webfox)
#   <app>/etc/           gtk-3.0/settings.ini (selects the webfox GTK theme)
#
# Run inside the direnv environment after tools/build.sh webos.
set -euo pipefail
: "${FXW_ROOT:?run inside the direnv environment}"
APP=io.github.jgdkdofhr.webfox
SYSROOT=$FXW_ROOT/build/webos-sysroot
OBJ=$FXW_OBJ_WEBOS
VER=$(sed -n 's/^WEBFOX_VERSION=//p' "$FXW_ROOT/deps/versions.env")
ESR=$(sed -n 's/^FIREFOX_ESR_VERSION=//p' "$FXW_ROOT/deps/versions.env")
[[ $VER =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "WEBFOX_VERSION must be x.y.z (appinfo.json): $VER"; exit 1; }
# the commit the package was built from ("-dirty" with uncommitted changes): About dialog and the launcher's log, so
# every IPK a tester reports on can be traced
COMMIT=$(git -C "$FXW_ROOT" rev-parse --short=7 HEAD 2>/dev/null || echo unknown)
[[ $COMMIT != unknown && -n $(git -C "$FXW_ROOT" status --porcelain --untracked-files=no 2>/dev/null) ]] \
  && COMMIT=$COMMIT-dirty
OUT=$FXW_ROOT/build/ipk
STRIP=$WEBOS_SDK/bin/$WEBOS_TRIPLE-strip

echo "== mach package"
# Built-in add-ons a patch stopped building (0009, 0012) stay in dist/bin of an incremental build, and mach package
# would pack them into omni.ja unused. Keep only those built_in_addons.json lists. (The folders hold links into the
# source tree; rm removes the links, not the sources.)
B=$OBJ/dist/bin/browser/chrome/browser
[[ -s $B/content/browser/built_in_addons.json ]] || { echo "missing $B/content/browser/built_in_addons.json"; exit 1; }
for d in "$B"/builtin-addons/*/; do
  d=${d%/}
  grep -q "resource://builtin-addons/${d##*/}/" "$B/content/browser/built_in_addons.json" \
    || { echo "dropping stale built-in add-on ${d##*/}"; rm -rf "$d"; }
done
(cd "$FXW_SRC" && MOZCONFIG=$FXW_ROOT/mozconfigs/webos ./mach --no-interactive package >"$FXW_ROOT/build/logs/package-webos.log" 2>&1) \
  || { tail -20 "$FXW_ROOT/build/logs/package-webos.log"; exit 1; }

rm -rf "$OUT/stage"
A=$OUT/stage/data/usr/palm/applications/$APP
mkdir -p "$A/bin" "$A/lib" "$A/share/glib-2.0/schemas" "$OUT/stage/control"
cp -a "$OBJ/dist/firefox" "$A/firefox"
# not used on the TV: crash/telemetry pinger, VA-API/Vulkan probes, ClearKey CDM, local-AI runtime, updater lists
# (glxtest stays: GPU detection; v4l2test stays: probe for future hardware video decoding)
rm -rf "$A"/firefox/{pingsender,vaapitest,vulkantest,gmp-clearkey,libmozinference.so,precomplete,removed-files}

# webOS defaults. popup-layers is also set at runtime when wl_subcompositor is missing; shipping it here does not
# depend on the preferences service being up at that point.
# browser/defaults/preferences: loaded after the GRE and browser defaults, so these win
mkdir -p "$A/firefox/browser/defaults/preferences"
cat > "$A/firefox/browser/defaults/preferences/webfox-webos.js" <<'PREFS'
pref("widget.wayland.popup-layers", true);
// the TV window is fullscreen for GTK; keep the toolbars visible (no F11-style autohide)
pref("browser.fullscreen.autohide", false);
// the Magic Remote has no right button: holding OK (the primary button) opens the context menu (#51)
pref("ui.click_hold_context_menus", true);
// the arrow keys move between links, buttons and fields on pages (webos/chrome/WebfoxSpatialNavChild.sys.mjs, #48)
pref("webfox.remote.arrowNavigation", true);
// LG's keyboard opens on a click or OK, not when script or the arrow keys focus a field (Firefox patch 0016, #48)
pref("widget.gtk.on-screen-keyboard.user-request-only", true);
// webfox theme (Firefox patch 0010) for new profiles; WebfoxMemoryGuard switches existing profiles once (#27)
pref("extensions.activeThemeID", "webfox-theme@webfox");
// Memory: the TV has about 1 GB for apps, so few processes:
pref("fission.autostart", false);                 // no per-site processes (like Firefox for Android)
pref("dom.ipc.processCount", 1);                  // one web content process
pref("dom.ipc.processPrelaunch.enabled", false);  // no spare process kept ready
pref("browser.tabs.remote.separatePrivilegedMozillaWebContentProcess", false);
pref("network.process.enabled", false);           // networking in the main process
pref("browser.cache.memory.capacity", 16384);     // KB
// Marionette (debugging via MOZ_MARIONETTE) must not apply its test-automation prefs: they get saved to the real
// profile (Safe Browsing off, dummy add-on update URLs, the new tab page without its feeds, ...)
pref("remote.prefs.recommended", false);
// ---- strip-down (plan phase 1); every name checked against the 153.9.0 source ----
// -- allocator: give freed heap pages back right away (no lazy purge, no 16x page cache for the one web process)
pref("memory.lazypurge.enable", false);
pref("dom.memory.foreground_content_processes_have_larger_page_cache", false);
// -- software WebRender in the main process (restart needed: mirror once)
pref("gfx.webrender.max-shared-surface-size", 1024);   // render targets 2048^2 (16 MiB) -> 1024^2 (4 MiB)
pref("gfx.webrender.picture-tile-width", 512);         // Linux default 1024x512
pref("gfx.webrender.picture-tile-height", 256);
pref("gfx.webrender.enable-subpixel-aa", false);       // grayscale AA: R8 glyph atlas; RGB AA is wrong on WRGB OLED anyway
// -- new tab / home page: blank, no privileged about: process kept around (Phase 2 also stops it from starting)
pref("browser.newtab.preload", false);
pref("browser.newtabpage.enabled", false);
pref("browser.startup.homepage", "about:blank");
pref("browser.aboutwelcome.enabled", false);
pref("dom.ipc.keepProcessesAlive.privilegedabout", 0);
pref("browser.newtabpage.activity-stream.feeds.section.topstories", false);
pref("browser.newtabpage.activity-stream.feeds.system.topstories", false);
pref("browser.newtabpage.activity-stream.feeds.discoverystreamfeed", false);
pref("browser.newtabpage.activity-stream.feeds.weatherfeed", false);
pref("browser.newtabpage.activity-stream.feeds.adsfeed", false);
pref("browser.newtabpage.activity-stream.feeds.telemetry", false);
pref("browser.newtabpage.activity-stream.feeds.smartshortcutsfeed", false);
pref("browser.newtabpage.activity-stream.feeds.inferredpersonalizationfeed", false);
pref("browser.newtabpage.activity-stream.feeds.newtabattributionfeed", false);
pref("browser.newtabpage.activity-stream.feeds.sportsfeed", false);
pref("browser.newtabpage.activity-stream.feeds.listsfeed", false);
pref("browser.newtabpage.activity-stream.feeds.timerfeed", false);
pref("browser.newtabpage.activity-stream.feeds.wallpaperfeed", false);
pref("browser.newtabpage.activity-stream.showSponsored", false);
pref("browser.newtabpage.activity-stream.system.showSponsored", false);
pref("browser.newtabpage.activity-stream.showSponsoredTopSites", false);
pref("browser.newtabpage.activity-stream.showWeather", false);
pref("browser.newtabpage.activity-stream.system.showWeather", false);
pref("browser.topsites.contile.enabled", false);
pref("browser.pagethumbnails.capturing_disabled", true);
// -- back/forward cache and history
pref("browser.sessionhistory.max_total_viewers", 1);   // auto = 8 on a 2 GB device; 0 if memory is still tight
pref("browser.sessionhistory.contentViewerTimeout", 300);
pref("browser.sessionhistory.max_entries", 25);
pref("browser.sessionstore.max_tabs_undo", 3);
pref("browser.sessionstore.max_windows_undo", 0);
pref("browser.sessionstore.restore_pinned_tabs_on_demand", true);
// -- media buffers (the file media cache lives in $TMPDIR = /tmp)
pref("media.cache_size", 32768);
pref("media.cache_readahead_limit", 30);
pref("media.cache_resume_threshold", 10);
pref("media.memory_caches_combined_limit_kb", 32768);
pref("media.mediasource.eviction_threshold.video", 52428800);
pref("media.mediasource.eviction_threshold.audio", 10485760);
// the TV's own FFmpeg 3.3 decodes only H.264 keyframes, so its video decoders are not offered to sites (Firefox
// patch 0015, #53); its AAC decoder is still used. H.264 waits for LG's hardware decoder (#47).
pref("media.ffmpeg.system-video.enabled", false);
// -- images (max_size_kb is ignored on 32-bit builds, so cap via the factor)
pref("image.mem.surfacecache.size_factor", 16);
pref("image.mem.surfacecache.min_expiration_ms", 30000);
pref("image.cache.size", 5242880);
pref("image.animated.decode-on-demand.threshold-kb", 4096);
// -- JS heap
pref("javascript.options.mem.nursery.max_kb", 16384);
pref("javascript.options.mem.gc_parallel_marking", false);   // as on Android
pref("javascript.options.mem.gc_min_empty_chunk_count", 0);
// -- HTTP cache: RAM waiting for the slow flash, fixed disk size
pref("browser.cache.disk.max_chunks_memory_usage", 8192);
pref("browser.cache.disk.max_priority_chunks_memory_usage", 8192);
pref("browser.cache.disk.smart_size.enabled", false);
pref("browser.cache.disk.capacity", 102400);
// -- tab strip: no warming / hover previews (the remote's pointer rests on the tab strip)
pref("browser.tabs.remote.warmup.enabled", false);
pref("browser.tabs.hoverPreview.enabled", false);
pref("browser.tabs.hoverPreview.showThumbnails", false);
pref("browser.tabs.groups.hoverPreview.enabled", false);
pref("ui.prefersReducedMotion", 1);
// -- speculative network work
pref("network.http.speculative-parallel-limit", 0);
pref("browser.urlbar.speculativeConnect.enabled", false);
pref("browser.places.speculativeConnect.enabled", false);
pref("network.dns.disablePrefetch", true);
pref("network.dns.disablePrefetchFromHTTPS", true);
pref("network.prefetch-next", false);
pref("network.early-hints.preconnect.enabled", false);
// -- telemetry collection, studies, recommendations (nothing is uploaded by this build anyway)
pref("datareporting.healthreport.uploadEnabled", false);
pref("datareporting.policy.dataSubmissionEnabled", false);
pref("datareporting.usage.uploadEnabled", false);
pref("toolkit.telemetry.archive.enabled", false);
pref("app.normandy.enabled", false);
pref("app.shield.optoutstudies.enabled", false);
pref("nimbus.rollouts.enabled", false);
// Firefox Labs alone keeps Nimbus (experiments) running; off, Nimbus evaluates nothing (#25, Firefox patch 0017)
pref("nimbus.labs.enabled", false);
// Mozilla's lists for switched-off features (AI, experiments, translations, Firefox Home): not kept up to date (#56, Firefox
// patch "services/settings: a pref to skip collections"). Security, tracking-protection and search lists have to stay.
pref("services.settings.skipped_collections", "ai-window-prompts,nimbus-desktop-experiments,nimbus-secure-experiments,normandy-recipes-capabilities,translations-models,translations-models-v2,translations-wasm,newtab-wallpapers-v2,sites-classification");
pref("browser.discovery.enabled", false);
pref("extensions.htmlaboutaddons.recommendations.enabled", false);
pref("extensions.getAddons.cache.enabled", false);
pref("browser.newtabpage.activity-stream.asrouter.userprefs.cfr.addons", false);
pref("browser.newtabpage.activity-stream.asrouter.userprefs.cfr.features", false);
pref("browser.places.interactions.enabled", false);
// -- AI / on-device ML (same prefs the AIControls policy sets for "blocked")
pref("browser.ai.control.default", "blocked");
pref("browser.ai.control.translations", "blocked");
pref("browser.ai.control.pdfjsAltText", "blocked");
pref("browser.ai.control.smartTabGroups", "blocked");
pref("browser.ai.control.linkPreviewKeyPoints", "blocked");
pref("browser.ai.control.sidebarChatbot", "blocked");
pref("browser.ai.control.smartWindow", "blocked");
pref("browser.ml.enable", false);
pref("browser.ml.chat.enabled", false);
pref("browser.ml.chat.page", false);
pref("browser.ml.linkPreview.enabled", false);
pref("browser.tabs.groups.smart.enabled", false);
pref("browser.tabs.groups.smart.userEnabled", false);
pref("browser.translations.enable", false);
pref("browser.translations.select.enable", false);
pref("extensions.ml.enabled", false);
// -- services a TV does not use
pref("screenshots.browser.component.enabled", false);
pref("dom.push.enabled", false);
pref("network.captive-portal-service.enabled", false);
pref("media.gmp-provider.enabled", false);
pref("media.gmp-manager.updateEnabled", false);
pref("media.gmp-gmpopenh264.enabled", false);
pref("media.videocontrols.picture-in-picture.enabled", false);
pref("media.videocontrols.picture-in-picture.video-toggle.enabled", false);
// address and credit-card autofill: the add-on is not built (patch 0012, #39); "off" hides the settings sections
pref("extensions.formautofill.addresses.supported", "off");
pref("extensions.formautofill.creditCards.supported", "off");
pref("browser.backup.enabled", false);
pref("browser.backup.archive.enabled", false);   // hides "create backup" and "restore" in the settings
pref("browser.backup.restore.enabled", false);   // (backup.enabled only stops the background service)
pref("accessibility.force_disabled", 1);
pref("layout.spellcheckDefault", 0);
// -- tab unloading is done by WebfoxMemoryGuard (firefox/webfox/, started by defaults/pref/autoconfig.js + webfox.cfg).
//    Firefox's TabUnloader stays off; its Linux poller only sends "low-memory" pressure below 150 MB (or 5% of
//    MemTotal if that is more), as a last resort.
//    These live here, not in autoconfig.js: $GRE/defaults/pref is read before firefox.js, which would win there.
pref("browser.tabs.unloadOnLowMemory", false);
pref("browser.low_commit_space_threshold_mb", 150);
pref("browser.sessionstore.restore_on_demand", true);   // unloaded tabs reload only when selected
// -- startup (milestone M6): a dark system theme by DEFAULT pref skips two of GTK's four full theme loads (#35;
//    a user pref is read too late); fewer startup services (#36)
pref("ui.systemUsesDarkTheme", 1);
pref("privacy.query_stripping.strip_on_share.enabled", false);
pref("browser.profiles.enabled", false);
// -- privacy (milestone M7): no Mozilla account/Sync UI (#22); no connectivity checks, Firefox Suggest/Merino, add-on
//    recommendations or network region detection (#23). Security channels stay (see #24).
pref("identity.fxaccounts.enabled", false);
pref("network.connectivity-service.enabled", false);
// sticky: Firefox Suggest flips its DEFAULT to true at runtime in some regions; only a stored user value (written once
// by webfox.cfg) keeps it off, and libpref stores a user value equal to the default only for sticky prefs
sticky_pref("browser.urlbar.quicksuggest.enabled", false);
pref("browser.urlbar.suggest.quicksuggest.sponsored", false);
pref("browser.urlbar.suggest.quicksuggest.nonsponsored", false);
pref("browser.urlbar.merino.endpointURL", "");
// no group headings in the address bar list: Firefox labels your own bookmarks and history "Firefox Suggest", which
// reads as if Suggest were on (it is off, see above)
pref("browser.urlbar.groupLabels.enabled", false);
pref("extensions.getAddons.showPane", false);
pref("browser.region.update.enabled", false);
// ... and no lookup at all: without a stored region Firefox asks location.services.mozilla.com on the first start,
// whatever browser.region.update.enabled says (#25); search engines then follow the language
pref("browser.region.network.url", "");
pref("extensions.systemAddon.update.enabled", false);
// no trending searches when the address bar is opened empty: they ask the search engine before you type anything;
// suggestions while typing stay (#23)
pref("browser.urlbar.suggest.trending", false);
// no download checks at Google: they send the address, file name and hash of downloaded programs, with a key webfox
// does not have; a TV does not install programs. Also off with your own Safe Browsing key (webfox.cfg, #24)
pref("browser.safebrowsing.downloads.remote.enabled", false);
PREFS

echo "== chrome code (tab limiter, memory watchdog, blank new tab, WebGL menu item, theme switch, Back and arrow keys: webos/chrome)"
# defaults/pref/autoconfig.js names webfox.cfg (GRE dir), which maps resource://webfox/ to firefox/webfox/ and starts
# WebfoxMemoryGuard. Ship all three together: without webfox.cfg, startup stops at a modal autoconfig error alert.
mkdir -p "$A/firefox/webfox" "$A/firefox/defaults/pref"
cp "$FXW_ROOT/webos/chrome/WebfoxMemoryGuard.sys.mjs" "$FXW_ROOT/webos/chrome/WebfoxRemote.sys.mjs" \
   "$FXW_ROOT/webos/chrome/WebfoxSpatialNavChild.sys.mjs" "$FXW_ROOT/webos/chrome/WebfoxSpatialNavParent.sys.mjs" \
   "$FXW_ROOT/webos/chrome/WebfoxScreenSaver.sys.mjs" \
   "$FXW_ROOT/webos/chrome/WebfoxTvMode.sys.mjs" \
   "$A/firefox/webfox/"
cp "$FXW_ROOT/webos/chrome/webfox.cfg" "$A/firefox/webfox.cfg"
cp "$FXW_ROOT/webos/chrome/webfox-ui.css" "$A/firefox/webfox/webfox-ui.css"
cp "$FXW_ROOT/webos/chrome/autoconfig.js" "$A/firefox/defaults/pref/autoconfig.js"
# fingerprint of the chrome code: the launcher purges Firefox's startup caches once when it changes (#43)
(cd "$FXW_ROOT/webos/chrome" && cat WebfoxMemoryGuard.sys.mjs WebfoxRemote.sys.mjs WebfoxSpatialNavChild.sys.mjs \
   WebfoxSpatialNavParent.sys.mjs WebfoxScreenSaver.sys.mjs WebfoxTvMode.sys.mjs webfox.cfg autoconfig.js webfox-ui.css) | sha256sum | cut -c1-16 \
  > "$A/firefox/webfox/chrome.stamp"

# webfox version for the About dialog, about:support and Settings; the application name, ID, version and user agent
# stay Firefox's (extensions, sites)
mkdir -p "$A/firefox/distribution"
cat > "$A/firefox/distribution/distribution.ini" <<EOF
[Global]
id=webfox
version=$VER
about=webfox $VER (Firefox ESR $ESR, $COMMIT)

[Preferences]
app.support.vendor="webfox $VER"
EOF

echo "== launcher"
# (it only needs libc, and LG's libraries at run time if the TV has them: screensaver.c, videoplayer.c; the rpath tells Homebrew Channel's checker where the bundled libraries are)
"$WEBOS_SDK/bin/$WEBOS_TRIPLE-gcc" -O2 -Wall -Wno-format-truncation -march=armv7-a -mfloat-abi=softfp -mfpu=neon \
  -DWEBFOX_VERSION="\"$VER\"" -DWEBFOX_COMMIT="\"$COMMIT\"" -DFIREFOX_ESR_VERSION="\"$ESR\"" \
  -Wl,--disable-new-dtags -Wl,-rpath,'$ORIGIN/../lib' \
  -o "$A/bin/webfox" "$FXW_ROOT/webos/launcher/webfox.c" "$FXW_ROOT/webos/launcher/screensaver.c" \
  "$FXW_ROOT/webos/launcher/videoplayer.c" -lpthread -ldl

echo "== libraries"
IM=$SYSROOT/usr/lib/gtk-3.0/3.0.0/immodules/libim-webos.so
mkdir -p "$A/lib/gtk-3.0/3.0.0/immodules"
cp "$IM" "$A/lib/gtk-3.0/3.0.0/immodules/"
patchelf --force-rpath --set-rpath '$ORIGIN/../../..' "$A/lib/gtk-3.0/3.0.0/immodules/libim-webos.so"
mapfile -t ELFS < <(find "$A/firefox" -type f \( -name "*.so" -o -perm -u+x \) -exec sh -c \
  'head -c4 "$1" | grep -q "ELF" && echo "$1"' _ {} \;)
python3 "$FXW_ROOT/tools/bundle-libs.py" --have "$A/firefox" "$SYSROOT" "$A/lib" "${ELFS[@]}" "$IM"
# Firefox's own binaries find each other via $ORIGIN and the bundled stack in ../lib
for f in "${ELFS[@]}"; do patchelf --force-rpath --set-rpath '$ORIGIN:$ORIGIN/../lib' "$f"; done
"$STRIP" --strip-unneeded "$A/bin/webfox" "$A"/lib/*.so* "${ELFS[@]}" 2>/dev/null || true

cp "$SYSROOT"/usr/share/glib-2.0/schemas/org.gtk.Settings.*.gschema.xml "$A/share/glib-2.0/schemas/"
glib-compile-schemas "$A/share/glib-2.0/schemas"

# webfox's minimal GTK theme instead of Adwaita (#37): GTK parses its whole theme twice at every start. The launcher
# points XDG_CONFIG_DIRS at <app>/etc, whose gtk-3.0/settings.ini selects it; XDG_DATA_DIRS=<app>/share finds it.
# This only works because no org.gnome.desktop.interface schema is shipped: GDK's Wayland backend would answer the
# theme name from GSettings ("Adwaita") and ignore settings.ini.
mkdir -p "$A/share/themes/webfox/gtk-3.0" "$A/etc/gtk-3.0"
cp "$FXW_ROOT"/webos/gtk-theme/webfox/gtk-3.0/gtk.css "$FXW_ROOT"/webos/gtk-theme/webfox/gtk-3.0/gtk-dark.css \
  "$A/share/themes/webfox/gtk-3.0/"
cp "$FXW_ROOT/webos/gtk-theme/settings.ini" "$A/etc/gtk-3.0/settings.ini"
! ls "$A/share/glib-2.0/schemas" | grep -q "org.gnome.desktop.interface" \
  || { echo "org.gnome.desktop.interface schema shipped: GDK would ignore the webfox GTK theme"; exit 1; }

echo "== third-party notices"
python3 "$FXW_ROOT/tools/third-party.py" write "$A" "$COMMIT"

# brand assets (branding/): launcher icons 80x80 / 130x130, splash 1920x1080
cp "$FXW_ROOT/branding/icon.png" "$FXW_ROOT/branding/largeIcon.png" "$FXW_ROOT/branding/splashBackground.png" "$A/"
cat > "$A/appinfo.json" <<EOF
{
  "id": "$APP",
  "version": "$VER",
  "vendor": "webfox",
  "type": "native",
  "main": "bin/webfox",
  "title": "webfox",
  "icon": "icon.png",
  "largeIcon": "largeIcon.png",
  "splashBackground": "splashBackground.png",
  "iconColor": "#0B1622",
  "bgColor": "#0B1622",
  "resolution": "1920x1080",
  "requiredMemory": 350
}
EOF

# LG's packager writes this file too; Homebrew Channel's checker reads nothing without it
mkdir -p "$OUT/stage/data/usr/palm/packages/$APP"
cat > "$OUT/stage/data/usr/palm/packages/$APP/packageinfo.json" <<EOF
{
  "id": "$APP",
  "version": "$VER",
  "app": "$APP",
  "services": []
}
EOF

cat > "$OUT/stage/control/control" <<EOF
Package: $APP
Version: $VER
Section: misc
Priority: optional
Architecture: arm
Installed-Size: $(du -sk "$OUT/stage/data" | cut -f1)
Maintainer: webfox
Description: webfox - Gecko browser for webOS TVs
webOS-Package-Format-Version: 2
webOS-Packager-Version: x.y.x
EOF
printf '2.0\n' > "$OUT/stage/debian-binary"
(cd "$OUT/stage/control" && tar --owner=0 --group=0 -czf ../control.tar.gz .)
(cd "$OUT/stage/data" && tar --owner=0 --group=0 -czf ../data.tar.gz .)
IPK=$OUT/${APP}_${VER}_arm.ipk
rm -f "$OUT/${APP}"_*_arm.ipk
(cd "$OUT/stage" && "$WEBOS_SDK/bin/$WEBOS_TRIPLE-ar" rc "$IPK" debian-binary control.tar.gz data.tar.gz)
printf '%s  %.1f MB (installed %.0f MB)\n' "$IPK" "$(stat -c %s "$IPK" | awk '{print $1/1048576}')" \
  "$(du -sk "$OUT/stage/data" | awk '{print $1/1024}')"
