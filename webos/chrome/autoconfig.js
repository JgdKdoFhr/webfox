// webfox: installed as <app>/firefox/defaults/pref/autoconfig.js. Default-branch prefs only (pref(), not user_pref()):
// autoconfig reads general.config.* from the default branch after all default pref files are loaded.
//
// Only general.config.* and webfox.* belong here. $GRE/defaults/pref/*.js is read BEFORE browser/omni.ja's
// firefox.js (modules/libpref/Preferences.cpp, pref_InitInitialObjects), so a Firefox pref set here is silently
// overridden by firefox.js. Firefox prefs go into browser/defaults/preferences/webfox-webos.js (read last).
pref("general.config.filename", "webfox.cfg");
pref("general.config.obscure_value", 0);      // webfox.cfg is plain text (default 13 = byte-shifted)
pref("general.config.sandbox_enabled", false); // chrome access for webfox.cfg (the default is already false for
                                               // the "default" update channel, true only for beta/release)

// Tab limiter (WebfoxMemoryGuard.sys.mjs). All values are read live.
pref("webfox.tabs.maxLoaded", 5);              // loaded tabs at most (pinned and private ones too); 0 = no limit
pref("webfox.tabs.unloadDelayMs", 1000);
pref("webfox.tabs.unloadPinned", true);
pref("webfox.tabs.unloadPrivate", true);
pref("webfox.tabs.vetoBackoffMs", 60000);
pref("webfox.tabs.flushTimeoutMs", 3000);
pref("webfox.tabs.audioGraceMs", 30000);       // tab stays loaded this long after its audio stopped

// No screen saver while a video plays (WebfoxScreenSaver.sys.mjs, webos/launcher/screensaver.c)
pref("webfox.screensaver.offDuringVideo", true);

// TV mode (WebfoxTvMode.sys.mjs): YouTube's interface for TVs. Off: the normal website. The user agent is LG's for
// webOS TV 22; YouTube serves the TV interface only to TVs.
pref("webfox.tv.enabled", true);
pref("webfox.tv.hosts", "www.youtube.com");
pref("webfox.tv.userAgent", "Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.88 Safari/537.36 WebAppManager");

// New tab page, read once at startup: "about:blank" = no privileged about: process; "" = Firefox's about:newtab
pref("webfox.newtab.url", "about:blank");

// Memory watchdog: MemAvailable thresholds in MB (TV: ~975 MB available before webfox starts).
// Starting values - calibrate on the TV: critical = MemAvailable where the TV got into trouble + ~100 MB,
// low = critical + 100, recover = low + 100.
pref("webfox.memory.watchdog", true);
pref("webfox.memory.meminfoPath", "/proc/meminfo");
pref("webfox.memory.pollMs", 2000);
pref("webfox.memory.lowMB", 400);
pref("webfox.memory.criticalMB", 300);
pref("webfox.memory.criticalRecoverMB", 350);
pref("webfox.memory.recoverMB", 500);
pref("webfox.memory.minLoaded", 1);
pref("webfox.memory.lowStepMs", 5000);
pref("webfox.memory.minimizeCooldownMs", 30000); // doubles (up to 8x) while memory stays critical
pref("webfox.memory.excludeCmaFree", false);
pref("webfox.memory.log", true);               // level changes, unloads, minimize rounds -> /tmp/webfox.log
pref("webfox.memory.logHosts", false);         // host names of unloaded tabs in that log (world-readable file)
