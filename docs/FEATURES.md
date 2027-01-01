# What works in webfox, and what is switched off

webfox is Firefox ESR 153.9.0 for LG webOS TVs. A TV leaves about 1 GB of memory to apps, its processor is much
slower than a PC's, and webOS lacks some things a desktop has. So webfox switches some Firefox features off or makes
them smaller. This page lists **every** one of them: what you notice, why, and whether you can switch it back on.

Matches the current development version (webfox 0.2.0, tested on an LG OLED C9 with webOS TV 4.5). Anything not on this page is unchanged from
Firefox ESR, but most of it is not tested on a TV yet.

**"Back on?"** says how to undo something:

- **about:config** - a setting you can change yourself: open `about:config` in the address bar, search for the name and
  change the value. Most need a restart of webfox. Your changes stay when you update webfox. Settings marked
  *memory* can make webfox slow or let the TV close it.
- **build** - not compiled into webfox or removed from the package; cannot be switched on.
- **webOS** - not possible on the TV.

## Confirmed on the test TV

- Websites load and render (HTML, CSS, JavaScript); tabs open, close and switch
- Address bar and web forms with the on-screen keyboard
- Magic remote pointer and buttons; holding OK opens context menus
- Menus, tooltips, context menus and the app menu
- The webfox theme
- Extensions: uBlock Origin and Privacy Badger install and run (their memory cost is not measured yet)

## Not tested on the TV yet

- Audio and video playback (for example YouTube), fullscreen video
- Other extensions
- Downloads and file uploads
- WebGL (on by default) and GPU rendering

## Using webfox with the remote

| What | How | Setting |
|---|---|---|
| Context menus (tabs, links, images, pages) | Hold OK for half a second; the Magic Remote has no right button | about:config: `ui.click_hold_context_menus` |
| Moving around a page | The arrow keys move the focus to the nearest link, button or field in that direction; a cyan frame shows where you are, and OK opens it. Where nothing is left in that direction, they scroll. Pages that use the arrow keys themselves (video players, games) get them first. Not yet: content inside frames and web components (shadow DOM) (#48) | about:config: `webfox.remote.arrowNavigation` |
| Toolbar and tabs | Up at the top of a page goes to the address bar. Left and Right move along the toolbar's buttons and the address bar, Up goes on to the tabs. In the tabs, Left and Right move a frame without switching tabs (each switch would reload a tab that was unloaded to save memory), past the last tab to the new-tab button; OK switches to the tab and goes to the page. Down goes back one level, Back returns to the page. On a blank tab, Up goes to the address bar | about:config: `webfox.remote.arrowNavigation` |
| LG's keyboard | Opens when you click a text field, or press OK on it; not when a page or the arrow keys move the focus to a field. After typing on a USB keyboard, Enter works as Enter | about:config: `widget.gtk.on-screen-keyboard.user-request-only` |
| Back | Closes the innermost open thing: a menu (in a panel's subview: back to the previous view), a dialog or prompt, the find bar, the address bar's results or typed text, fullscreen, and separate windows such as About, Library and Page Info. Then it goes back a page. A tab opened from another tab (a link that opens a new tab) closes, and you are back on that tab. On the first page, Back shows "Press Back again to exit webfox"; a second Back within 3 seconds closes webfox (your tabs come back at the next start) | |
| Back on pages | Pages don't get the Back key, webfox handles it; YouTube's TV interface is the exception (next row) | |
| YouTube for TV | YouTube's home page and videos open in YouTube's own interface for TVs, made for the remote, with webfox's toolbar hidden. YouTube only shows it to TVs, so webfox identifies itself there as an LG TV; every other page, YouTube's other pages too, still sees Firefox. The arrow keys, OK and Back belong to YouTube. The pointer at the top edge of the screen brings the toolbar back, a click on the page hides it. Where Back does nothing there, webfox goes back to the page before, or shows the toolbar with "Press Back again to exit webfox". YouTube may ask you to sign in first (#49) | Menu: **YouTube for TV** off gives you the normal website, at the same video. about:config: `webfox.tv.enabled` |

## Tabs and memory

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| More than 5 loaded tabs | You can open as many tabs as you like, but only the 5 used last stay loaded. Older ones (pinned and private tabs too) are unloaded and load again when you select them; their page state (unsent forms, playing media) is lost | Every loaded tab costs memory | about:config: `webfox.tabs.maxLoaded` (0 = no limit), `webfox.tabs.unloadPinned`, `webfox.tabs.unloadPrivate`, *memory* |
| Memory watchdog | When the TV has less than 400 MB free, webfox unloads more tabs, down to the one you are on, and frees caches; it goes back to normal above 500 MB | Otherwise webOS closes webfox | about:config: `webfox.memory.lowMB`, `webfox.memory.criticalMB`, `webfox.memory.criticalRecoverMB`, `webfox.memory.recoverMB`, `webfox.memory.minLoaded` |
| Firefox's own tab unloading | Replaced by the two rows above; Firefox only steps in below 150 MB free | Firefox's version reacts too late on a TV | about:config: `browser.tabs.unloadOnLowMemory`, `browser.low_commit_space_threshold_mb` |
| Restoring the last session | Tabs from your last session (pinned ones too) load only when you select them | Memory and startup time | about:config: `browser.sessionstore.restore_on_demand`, `browser.sessionstore.restore_pinned_tabs_on_demand` |
| Site isolation (Fission) and several web processes | All websites share one process. If it crashes, all tabs show the crash page at once (the browser itself keeps running) | Each process costs tens of MB; Firefox for Android does the same | about:config: `fission.autostart`, `dom.ipc.processCount` (Firefox: 8), *memory* |
| Spare and extra processes | Nothing visible: no process is kept ready for the next tab, networking runs in the main process, Mozilla's own pages (such as addons.mozilla.org) share the web process | Memory | about:config: `dom.ipc.processPrelaunch.enabled`, `network.process.enabled`, `browser.tabs.remote.separatePrivilegedMozillaWebContentProcess`, `dom.ipc.keepProcessesAlive.privilegedabout` |
| Reopen closed tabs and windows | Up to 3 closed tabs (Firefox: 25), no closed windows (Firefox: 5) | Kept in memory | about:config: `browser.sessionstore.max_tabs_undo`, `browser.sessionstore.max_windows_undo` |
| Instant "Back" (back/forward cache) | Only the last page comes back instantly; pages further back load again (Firefox would keep up to 8) | Each kept page stays in memory | about:config: `browser.sessionhistory.max_total_viewers`, `browser.sessionhistory.contentViewerTimeout`, *memory* |
| Back history per tab | Up to 25 pages (Firefox: 50) | Memory | about:config: `browser.sessionhistory.max_entries` |

## New tab and home page

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| Firefox Home (shortcuts, stories, weather, sponsored tiles) | New tabs and the home page are blank | Firefox Home needs its own process and loads feeds from the internet | about:config: `webfox.newtab.url` = empty, `browser.newtabpage.enabled` = true, `browser.startup.homepage` = `about:home`, restart; the feeds stay off (`browser.newtabpage.activity-stream.*` below) |
| Preloaded new tab | Nothing visible | Memory | about:config: `browser.newtab.preload` |
| Welcome tour on first start | Not shown | Not useful on a TV | about:config: `browser.aboutwelcome.enabled` |
| Stories, weather, sponsored content, sports, lists, timers and wallpapers on Firefox Home | Not shown, even if you switch Firefox Home back on | Privacy, memory, network | about:config: `browser.newtabpage.activity-stream.feeds.section.topstories`, `browser.newtabpage.activity-stream.feeds.system.topstories`, `browser.newtabpage.activity-stream.feeds.discoverystreamfeed`, `browser.newtabpage.activity-stream.feeds.weatherfeed`, `browser.newtabpage.activity-stream.feeds.adsfeed`, `browser.newtabpage.activity-stream.feeds.telemetry`, `browser.newtabpage.activity-stream.feeds.smartshortcutsfeed`, `browser.newtabpage.activity-stream.feeds.inferredpersonalizationfeed`, `browser.newtabpage.activity-stream.feeds.newtabattributionfeed`, `browser.newtabpage.activity-stream.feeds.sportsfeed`, `browser.newtabpage.activity-stream.feeds.listsfeed`, `browser.newtabpage.activity-stream.feeds.timerfeed`, `browser.newtabpage.activity-stream.feeds.wallpaperfeed`, `browser.newtabpage.activity-stream.showSponsored`, `browser.newtabpage.activity-stream.system.showSponsored`, `browser.newtabpage.activity-stream.showSponsoredTopSites`, `browser.newtabpage.activity-stream.showWeather`, `browser.newtabpage.activity-stream.system.showWeather`, `browser.topsites.contile.enabled` |
| Page thumbnails | No thumbnails of visited pages | Memory and CPU | about:config: `browser.pagethumbnails.capturing_disabled` |

## Tab strip, animations and look

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| Tab previews on hover | No preview pop-up over tabs and tab groups | The remote's pointer often rests on the tab strip; previews cost memory | about:config: `browser.tabs.hoverPreview.enabled`, `browser.tabs.hoverPreview.showThumbnails`, `browser.tabs.groups.hoverPreview.enabled` |
| Tab warming | Switching to a tab can take a moment longer | Firefox preloads the tab under the pointer, which costs memory | about:config: `browser.tabs.remote.warmup.enabled` |
| Animations | Fewer animations in the browser; websites are told you prefer reduced motion | Smoother on the TV's software rendering | about:config: `ui.prefersReducedMotion` = 0 |
| Dark mode | The browser is dark and websites that support it show their dark design | Starts faster (GTK loads its theme fewer times) and fits a TV | Settings > General > Website appearance > Light (for websites only); `ui.systemUsesDarkTheme` must stay a default setting to keep the faster start |
| Auto-hiding toolbars | Toolbars stay visible although webfox runs full screen | webOS shows every app full screen | about:config: `browser.fullscreen.autohide` |
| webfox theme | webfox has its own theme instead of Firefox's default | Branding | Add-ons and themes (`about:addons`); default setting `extensions.activeThemeID` |
| Popups as full-screen layers | Nothing visible (menus look normal) | The TV's compositor cannot place small popup windows | No (needed on the TV): `widget.wayland.popup-layers` |
| GTK theme | Menus, tooltips, selection and the accent colour of checkboxes and sliders in pages use webfox's colours; GTK's own dialogs (file and colour pickers) look plainer than with GTK's default theme | Startup time: GTK reads its whole theme twice at every start, and its default theme (Adwaita) is about 200 KB of CSS | No (part of the package): `share/themes/webfox`, selected by `etc/gtk-3.0/settings.ini` |

## Display and images

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| GPU rendering | Pages are drawn in software: scrolling and video can be slower | GPU rendering is still being evaluated (it moves memory into the TV's compositor), see the issue tracker | Not a setting yet; developers: `MOZ_WEBRENDER=1` and `MOZ_ACCELERATED=1` in the debug environment on the TV |
| Colored (subpixel) font smoothing | Text is smoothed in gray, not in color | An OLED TV's pixels (white, red, green, blue) do not match Firefox's RGB smoothing; it also saves memory | about:config: `gfx.webrender.enable-subpixel-aa` |
| WebGL | On by default; can be switched off in the app menu ("WebGL") | 3D content can use a lot of memory | App menu, or about:config: `webgl.disabled` |
| Image cache | Images may be decoded again when you scroll back to them | A smaller cache for decoded images | about:config: `image.mem.surfacecache.size_factor` (Firefox: 4), *memory* |

## Video and audio

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| H.264 and HEVC video | Sites that offer only H.264 or HEVC video don't play (YouTube uses VP9 and works); a Jellyfin server has to convert such files | The TV's own decoder library (FFmpeg 3.3) decodes only the first frame of these videos, and offering it made sites choose formats that then failed with “file is corrupt”. A hardware decoder is planned (#47) | about:config: `media.ffmpeg.system-video.enabled` (on the test TV nothing works behind it) |
| Hardware video (H.264 on LG's own player) | Nothing: it is switched off. Switched on, sites also offer H.264. While a page scrolls, **the picture trails behind a little**; web pages that copy the picture (canvas) get a black one. Where a page rounds the video's corners, they are square. **One video at a time:** the one started last plays, the one before is paused. Before a video is played, its place is black unless the page has a preview picture. Playback speed cannot be changed | Being built step by step for 0.4.0 (#47, #59, #60); the TV has only one decoder for apps. It takes H.264 up to 1920x1080 (also upright) with 8 bits; 4K, 10 bit, HEVC and DRM are not possible this way. If LG's player doesn't work, webfox stops offering H.264 until its next start | about:config: `media.webos.hwvideo.enabled` = `true`, then restart; only useful for testing |
| VP9 and AV1 on YouTube, only with hardware video switched on | Nothing: YouTube sends H.264, up to 1080p | YouTube prefers VP9, which plays in software on the TV and stutters in 1080p. All other sites can still use VP9 | about:config: remove the site from `media.webos.hwvideo.only-h264-sites` |
| DRM-protected video (Netflix, Disney+, Prime Video and others in the browser) | Does not play | Firefox supports the Widevine DRM module on Linux only on x86 PCs; the TV is 32-bit ARM | build (Firefox does not offer it for this platform) |
| Picture-in-Picture | No Picture-in-Picture button on videos | webOS shows an app as one full-screen window, so a floating video window is not possible; it also costs memory. Its add-on with site fixes is not built | build (the `pictureinpicture` add-on); about:config: `media.videocontrols.picture-in-picture.enabled`, `media.videocontrols.picture-in-picture.video-toggle.enabled` (the video would not float) |
| Plugin downloads (OpenH264, Widevine) | Nothing visible | OpenH264 is only used by video calls (not built, see below); Widevine is not available for the TV | build: `media.gmp-provider.enabled`, `media.gmp-manager.updateEnabled`, `media.gmp-gmpopenh264.enabled` |
| Video buffer | Videos buffer up to 30 seconds ahead (Firefox: 60); streaming sites keep up to 50 MB of video and 10 MB of audio (Firefox: 150 and 20 MB); the media cache is 32 MB (Firefox: 500 MB). On slow connections videos may pause more often | Memory and the TV's small flash storage | about:config: `media.cache_size`, `media.cache_readahead_limit`, `media.mediasource.eviction_threshold.video`, `media.mediasource.eviction_threshold.audio`, *memory* |
| Screen saver of the TV | Stays off while a video with sound or a live stream plays in the tab you see. It starts as usual on all other pages, also when a page asks to keep the screen on, when a video is paused and for silent videos | Still pictures must not stay on an OLED screen (#50) | about:config: `webfox.screensaver.offDuringVideo` = `false` lets it start during videos too |

## Network

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| Speculative connections and prefetching | The first click on a link can be a little slower; less traffic in the background | Saves CPU, memory and network on the TV | about:config: `network.http.speculative-parallel-limit`, `browser.urlbar.speculativeConnect.enabled`, `browser.places.speculativeConnect.enabled`, `network.dns.disablePrefetch`, `network.dns.disablePrefetchFromHTTPS`, `network.prefetch-next`, `network.early-hints.preconnect.enabled` |
| Disk cache size | Fixed at 100 MB (Firefox sizes it automatically) | The TV's flash memory is small and slow | about:config: `browser.cache.disk.capacity`, `browser.cache.disk.smart_size.enabled` |
| Captive portal detection | Login pages of hotel or public Wi-Fi are not detected automatically: open any `http://` page to get the login page | Checks a Mozilla server regularly | about:config: `network.captive-portal-service.enabled` |
| Connectivity checks | Nothing visible | Contacts Mozilla to check the internet connection | about:config: `network.connectivity-service.enabled` |
| Kerberos single sign-on (Negotiate) | Company sign-on with Windows/Kerberos tickets does not work; normal logins do | Not used on a TV | build (`--disable-negotiateauth`) |
| Location from Wi-Fi networks | Websites that ask for your location get none | No Wi-Fi scanning and no Google location key in webfox | build (`--disable-necko-wifi`) |

## Features and services

| Feature | What you notice | Why | Back on? |
|---|---|---|---|
| Mozilla account and Sync | No sign-in, nothing is synced; the account button and menu entry are gone, and the settings say "Account settings are unavailable" | Privacy; few people sign in on a TV | about:config: `identity.fxaccounts.enabled` |
| Translations | No page translation | Downloads language models and needs a lot of memory and CPU while translating | about:config: `browser.translations.enable`, `browser.translations.select.enable`, `browser.ai.control.translations`, *memory* |
| AI features (chatbot sidebar, link previews, smart tab groups, PDF image descriptions, smart window) | Not shown | Memory and CPU; the local AI library is removed | build (`libmozinference.so` removed); settings: `browser.ai.control.default`, `browser.ai.control.pdfjsAltText`, `browser.ai.control.smartTabGroups`, `browser.ai.control.linkPreviewKeyPoints`, `browser.ai.control.sidebarChatbot`, `browser.ai.control.smartWindow`, `browser.ml.enable`, `browser.ml.chat.enabled`, `browser.ml.chat.page`, `browser.ml.linkPreview.enabled`, `browser.tabs.groups.smart.enabled`, `browser.tabs.groups.smart.userEnabled`, `extensions.ml.enabled` |
| Screenshots | No Screenshots tool | Memory; rarely useful on a TV | about:config: `screenshots.browser.component.enabled` |
| Web Push notifications | Websites cannot send push notifications | Keeps a permanent connection to Mozilla | about:config: `dom.push.enabled` |
| Printing and "Save as PDF" | No print option | No printer on a TV | build (`--disable-printing`) |
| Spell checking | No red underlines in text fields | Dictionaries cost memory | about:config: `layout.spellcheckDefault` = 1 |
| Screen readers | webfox does not work with screen readers | The TV has no Linux screen-reader service (AT-SPI) for apps; it costs memory | build (`--disable-accessibility`, `accessibility.force_disabled`) |
| Speech in websites (Web Speech API) | Websites cannot recognize speech or read text aloud | The TV has no Linux speech service (speech-dispatcher) for apps | build (`--disable-webspeech`, `--disable-synth-speechd`) |
| Video calls, camera and microphone (WebRTC) | Video-call websites (Meet, Jitsi and others) and other WebRTC connections do not work; websites see no camera or microphone | Most TVs have no camera; it costs memory and build time | build (`--disable-webrtc`) |
| JPEG XL images | Not shown | Also off in regular Firefox | build (`--disable-jxl`) |
| Firefox Suggest | No suggestions from Mozilla in the address bar | Privacy. Firefox switches Suggest on by itself in Germany, France, the UK, Italy and the US, so webfox stores `false` as your own setting once | about:config: `browser.urlbar.quicksuggest.enabled`, `browser.urlbar.suggest.quicksuggest.sponsored`, `browser.urlbar.suggest.quicksuggest.nonsponsored`, `browser.urlbar.merino.endpointURL` |
| Group headings in the address bar | The address bar list has no headings such as “Firefox Suggest” or “Recent searches” | Firefox labels your own bookmarks and history “Firefox Suggest”, which reads as if Suggest were on | about:config: `browser.urlbar.groupLabels.enabled` |
| Trending searches | Opening the empty address bar shows no trending search terms; suggestions while you type stay | Privacy: they are fetched from your search engine before you type anything | Settings, Search: "Trending search suggestions"; about:config: `browser.urlbar.suggest.trending` |
| Add-on recommendations | No recommendations in the add-ons manager | Privacy | about:config: `extensions.getAddons.showPane`, `extensions.htmlaboutaddons.recommendations.enabled`, `extensions.getAddons.cache.enabled`, `browser.discovery.enabled` |
| Feature and add-on tips | No tips about Firefox features or add-ons | Privacy | about:config: `browser.newtabpage.activity-stream.asrouter.userprefs.cfr.addons`, `browser.newtabpage.activity-stream.asrouter.userprefs.cfr.features` |
| Address and credit-card autofill | Firefox does not offer to save or fill addresses and payment cards, and the settings have no such sections; saved passwords and form history still work | Shared TV: Linux has no system login prompt, so saved cards would be open to anyone using the TV; startup time | build (the `formautofill` add-on is not built); settings: `extensions.formautofill.addresses.supported`, `extensions.formautofill.creditCards.supported` |
| Profile backups | No backup section in the settings | Not useful on a TV; memory and flash storage | about:config: `browser.backup.enabled`, `browser.backup.archive.enabled`, `browser.backup.restore.enabled` |
| Several profiles (profile switcher) | No profile switcher | Startup time | about:config: `browser.profiles.enabled` |
| "Copy Clean Link" | Not in the context menu | Startup time; copy and paste does not work on the TV anyway | about:config: `privacy.query_stripping.strip_on_share.enabled` |
| Page interaction tracking | Firefox does not record how long and how you use pages (used for some history features) | Privacy, CPU | about:config: `browser.places.interactions.enabled` |
| Telemetry, studies and experiments | Nothing visible: no data is sent | Privacy, see [PRIVACY.md](PRIVACY.md) | about:config: `datareporting.healthreport.uploadEnabled`, `datareporting.policy.dataSubmissionEnabled`, `datareporting.usage.uploadEnabled`, `toolkit.telemetry.archive.enabled`, `app.normandy.enabled`, `app.shield.optoutstudies.enabled`, `nimbus.rollouts.enabled`, `nimbus.labs.enabled`; uploads are not built in (build: `pingsender` removed) |
| Mozilla's lists for switched-off features | Nothing visible: lists for AI prompts, experiments, translations and Firefox Home are not stored or kept up to date | Less work and flash storage on the first start, about 0.3 MB less to download (#56). Lists for security, tracking protection and search stay | about:config: `services.settings.skipped_collections` (a webfox patch): remove the lists of a feature when you switch it back on |
| Firefox Labs | The "Firefox Labs" section in the settings (experimental features to try) is missing | On its own it keeps Nimbus, Mozilla's experiments system, running | about:config: `nimbus.labs.enabled` (a webfox patch) |
| Search detection and VPN promotion | Nothing visible | Two built-in add-ons that only collect telemetry or advertise; they watch every request | build (patch 0009) |
| Region detection, system add-on updates | The search engines on offer follow the language instead of the country | Privacy, see [PRIVACY.md](PRIVACY.md) | about:config: `browser.region.update.enabled`, `browser.region.network.url` (Firefox's default: `https://location.services.mozilla.com/v1/country?key=%MOZILLA_API_KEY%`), `extensions.systemAddon.update.enabled` |
| Automatic updates | Update by installing a new webfox version | No update server for webfox; webOS installs apps | build (`--disable-updater`; `precomplete` and `removed-files` removed) |
| Crash reporter | Crashes are not reported anywhere; details are in `/tmp/webfox.log` on the TV | Privacy, no crash server | build (`--disable-crashreporter`; launcher: `MOZ_CRASHREPORTER_DISABLE`) |
| Automatic safe mode | webfox never offers safe mode after start problems | TV apps are often closed hard (Home button), and Firefox would take that for crashed starts | Developers: `MOZ_DISABLE_AUTO_SAFE_MODE` in the debug environment |
| Desktop services (D-Bus), parental controls of the system | Nothing visible | webOS offers apps none of them | build (`--disable-dbus`, `--disable-parental-controls`) |

## Not possible on webOS

| Feature | What you notice | Why |
|---|---|---|
| Copy and paste, drag and drop | Do not work | The TV's compositor offers apps no clipboard interface |

## Security trade-offs

These make webfox less protected than Firefox on a PC. Keep that in mind before you log in to important accounts.

| Feature | What it means | Why |
|---|---|---|
| Process sandboxes | Web pages, media decoding and networking run without Firefox's sandbox: a security hole in Firefox could reach your webfox profile. A warning bar says so at every start; its “Don’t show again” button (or about:config `webfox.sandbox.warning` = false) hides it | The webOS app jail lacks the kernel features the sandbox needs; launcher: `MOZ_DISABLE_CONTENT_SANDBOX`, `MOZ_DISABLE_GMP_SANDBOX`, `MOZ_DISABLE_RDD_SANDBOX`, `MOZ_DISABLE_SOCKET_PROCESS_SANDBOX`, `MOZ_DISABLE_UTILITY_SANDBOX` |
| Site isolation off | All sites share one process, so a malicious site has an easier time reading data of other open sites (Spectre-type attacks) | Memory (see "Tabs and memory") |
| Sandboxed libraries (RLBox) | Libraries for fonts, spell checking, XML, web fonts and audio (graphite, hunspell, expat, woff2, ogg, soundtouch) run without their extra WebAssembly sandbox | Off since the first webOS build (`--without-wasm-sandboxed-libraries`) to keep the cross build simple; to be re-checked |
| Phishing and malware warnings (Safe Browsing) | No warnings about dangerous sites unless you set them up | webfox has no Google API key, and Firefox switches Safe Browsing off without one. Use uBlock Origin's malware lists or your own Google key (`webfox.safebrowsing.apiKey`), see [PRIVACY.md](PRIVACY.md) |
| Download checks at Google | Downloaded programs are not checked against Google's reputation service | Privacy: the check sends the address, file name and hash of the download to Google; a TV does not install programs. Also off with your own Google key (`browser.safebrowsing.downloads.remote.enabled`) |

## Not visible: tuning and development

These change sizes and internals but nothing you can see.

- **Memory tuning:** `memory.lazypurge.enable`, `dom.memory.foreground_content_processes_have_larger_page_cache`,
  `browser.cache.memory.capacity`, `media.cache_resume_threshold`, `media.memory_caches_combined_limit_kb`,
  `image.mem.surfacecache.min_expiration_ms`, `image.cache.size`, `image.animated.decode-on-demand.threshold-kb`,
  `javascript.options.mem.nursery.max_kb`, `javascript.options.mem.gc_parallel_marking`,
  `javascript.options.mem.gc_min_empty_chunk_count`, `browser.cache.disk.max_chunks_memory_usage`,
  `browser.cache.disk.max_priority_chunks_memory_usage`; launcher: `MALLOC_OPTIONS`
- **Rendering tuning:** `gfx.webrender.max-shared-surface-size`, `gfx.webrender.picture-tile-width`,
  `gfx.webrender.picture-tile-height`
- **Development:** `remote.prefs.recommended` (stops the remote-control test mode from changing your profile);
  build: `--disable-tests`, `--disable-debug`, `--disable-elf-hack` (crashes on the TV); removed test programs
  `vaapitest`, `vulkantest` (the TV has neither VA-API nor Vulkan) and `gmp-clearkey` (a test DRM module)
- **Startup trims** (`webfox.cfg`): Firefox's fallback list for blocked Mozilla domains, its Remote Settings list of
  unknown link schemes, the profile switcher's command-line handler and Normandy (studies and rollouts, off anyway)
  are not started. The telemetry environment is not collected at startup: Firefox only uses it for crash reports, and
  webfox has no crash reporter (patch 0011)

## For contributors

When you switch something off or make it smaller (a pref, a build option, a removed file, a launcher setting), add it
to this page in the same change: what users notice, why, and how to switch it back on. CI checks that every pref in
`tools/package-webos.sh`, every `--disable`/`--without` option in `mozconfigs/webos`, every removed file and every
`MOZ_DISABLE_*` launcher switch is named here (`tools/check-features-doc.sh`).
