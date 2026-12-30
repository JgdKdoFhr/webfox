/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * webfox (Gecko on webOS TVs): tab limiter + memory watchdog, blank new tab page, WebGL switch in the app menu,
 * one-time switch to the webfox theme.
 *
 * Installed as <app>/firefox/webfox/WebfoxMemoryGuard.sys.mjs and started by <app>/firefox/webfox.cfg (autoconfig),
 * which maps resource://webfox/ to that directory.
 *
 * 1. Tab limiter: at most `webfox.tabs.maxLoaded` tabs have a loaded browser. When one more gets loaded (new tab,
 *    or a discarded tab is selected), the least recently used background tabs are discarded with
 *    gBrowser.discardBrowser() - the same call Firefox's own TabUnloader, about:unloads and tabs.discard() use.
 *    Discarded tabs stay in the tab strip ("pending") and SessionStore reloads them (URL, history, scroll position,
 *    form fields) when they are selected again.
 *    Never discarded: the selected tab (of every window), tabs playing audio, picture-in-picture, WebRTC, tabs with
 *    an open tab-modal dialog, parent-process pages (about:preferences, ...), tabs marked undiscardable.
 *    Pinned and private tabs count and are discarded like any other (webfox.tabs.unloadPinned / unloadPrivate).
 *    For pages with "beforeunload" handlers (editors, forms that warn about unsaved input) discardBrowser() asks the
 *    page without showing a prompt: if the page objects (it has unsaved input and the user interacted with it), the
 *    tab stays loaded, the next least recently used tab is taken instead, and the page is not asked again for
 *    webfox.tabs.vetoBackoffMs. Plain form fields survive a discard anyway (SessionStore restores them).
 *
 * 2. Memory watchdog: polls MemAvailable from /proc/meminfo (independent of user input - Firefox's own Linux
 *    watcher stops polling when the user is idle, e.g. while a video plays).
 *      low      (< webfox.memory.lowMB):      lower the tab cap by one every webfox.memory.lowStepMs, down to
 *                                             webfox.memory.minLoaded; when nothing is left to unload, a light
 *                                             memory-pressure "heap-minimize" round (all processes).
 *      critical (< webfox.memory.criticalMB): cap = webfox.memory.minLoaded at once + full minimizeMemoryUsage()
 *                                             (GC/CC, caches, bfcache, jemalloc dirty pages in every process).
 *                                             Ends at webfox.memory.criticalRecoverMB, not right above criticalMB.
 *      normal   (>= webfox.memory.recoverMB): cap back to webfox.tabs.maxLoaded (tabs reload only when selected).
 *    While memory stays critical, the pause between full minimize rounds doubles (up to 8x minimizeCooldownMs):
 *    if another app holds the memory, minimizing again every 30 s only makes the visible page stutter.
 *
 * 3. New tab page: at "final-ui-startup", AboutNewTab.newTabURL = webfox.newtab.url (default about:blank), so new
 *    tabs open in the web content process and the privileged about: process (about:newtab) never starts.
 *    "" keeps Firefox's new tab page. Read once at startup.
 *
 * 4. WebGL switch: a "WebGL" checkbox item in the app (hamburger) menu of every window, for the remote. Checked =
 *    WebGL on (the default). It sets webgl.disabled as a user pref (saved in the profile); that pref is mirrored live
 *    to all processes, so pages loaded afterwards get the new setting without a restart. The item is created the
 *    first time the menu opens; if the menu looks different (other Firefox version), it is logged and skipped.
 *
 * 5. webfox theme: the built-in theme webfox-theme@webfox (Firefox patch "browser/themes: add the webfox theme") is
 *    the default for new profiles (default pref extensions.activeThemeID). Profiles that still use Firefox's default
 *    theme are switched to it once, after the first window has finished starting (AddonManager, like about:addons);
 *    webfox.theme.migrated = true marks this done, so a theme the user picks later is kept. A profile that already
 *    uses another theme is only marked. If the build has no webfox theme, nothing is marked (a later build switches).
 *
 * All other prefs are read live (about:config / Marionette changes apply immediately).
 *
 * Firefox prefs this module relies on (browser.sessionstore.restore_on_demand, ...) are set in
 * browser/defaults/preferences/webfox-webos.js, NOT in defaults/pref/autoconfig.js: $GRE/defaults/pref is read
 * before browser/omni.ja's firefox.js, so firefox.js would override any value set there.
 */

import {
  setTimeout,
  clearTimeout,
} from "resource://gre/modules/Timer.sys.mjs";

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  AboutNewTab: "resource:///modules/AboutNewTab.sys.mjs",
  AddonManager: "resource://gre/modules/AddonManager.sys.mjs",
  AddonSettings: "resource://gre/modules/addons/AddonSettings.sys.mjs",
  BuiltInThemeConfig: "resource:///modules/BuiltInThemeConfig.sys.mjs",
  PrivateBrowsingUtils: "resource://gre/modules/PrivateBrowsingUtils.sys.mjs",
  webrtcUI: "resource:///modules/webrtcUI.sys.mjs",
});

const PREF_ROOT = "webfox.";

// Fallbacks when a pref is missing (the shipped defaults live in defaults/pref/autoconfig.js).
const DEFAULTS = {
  "tabs.maxLoaded": 5, // 0 = no tab limit
  "tabs.unloadDelayMs": 1000, // debounce after a tab got loaded/selected
  "tabs.unloadPinned": true, // false: pinned tabs are never discarded
  "tabs.unloadPrivate": true, // false: private-browsing tabs are never discarded
  "tabs.vetoBackoffMs": 60000, // a page that refused (beforeunload) is not asked again for this long
  "tabs.flushTimeoutMs": 3000, // max wait for the session-state flush before discarding
  "tabs.audioGraceMs": 30000, // a tab that stopped playing audio stays loaded this long (playlist gaps, ads)
  "newtab.url": "about:blank", // new tab page (startup only); "" = Firefox's about:newtab
  "memory.watchdog": true,
  "memory.meminfoPath": "/proc/meminfo", // tests point this at a fake file
  "memory.pollMs": 2000, // poll interval while memory is fine (1 s while low/critical)
  "memory.lowMB": 400,
  "memory.criticalMB": 300,
  "memory.criticalRecoverMB": 350, // critical ends here, so that it doesn't flip at criticalMB
  "memory.recoverMB": 500,
  "memory.minLoaded": 1, // lowest cap the watchdog goes to (the selected tab)
  "memory.lowStepMs": 5000, // while low: lower the cap by one this often
  "memory.minimizeCooldownMs": 30000, // at most one minimize round per this interval
  "memory.excludeCmaFree": false, // count MemAvailable - CmaFree (free CMA pages are kept for graphics)
  "memory.log": true, // log to stdout (/tmp/webfox.log) and the browser console
  "memory.logHosts": false, // include host names of unloaded tabs in the log (the log file is world-readable)
};

// While memory stays critical, the minimize pause doubles up to this factor.
const MAX_MINIMIZE_BACKOFF = 8;

const LEVEL_NORMAL = "normal";
const LEVEL_LOW = "low";
const LEVEL_CRITICAL = "critical";

// Poll interval while memory is low or critical.
const FAST_POLL_MS = 1000;
// Give up polling after this many consecutive read failures.
const MAX_READ_FAILURES = 5;
// Tab events that can change the number of loaded tabs or which tabs are protected.
const TAB_EVENTS = ["TabBrowserInserted", "TabSelect", "TabAttrModified"];
// TabAttrModified only matters when one of these changed (a protected tab became discardable).
const PROTECTION_ATTRS = ["soundplaying", "pictureinpicture", "undiscardable"];

// App menu WebGL switch. webgl.disabled is "mirror: always" (StaticPrefList.yaml) and read when a page creates a
// WebGL context, so no restart is needed.
const WEBGL_PREF = "webgl.disabled";
const WEBGL_ITEM_ID = "appMenu-webfox-webgl-button";

// One-time theme switch (see 5. above).
const THEME_ID = "webfox-theme@webfox";
const ACTIVE_THEME_PREF = "extensions.activeThemeID";
const THEME_MIGRATED_PREF = PREF_ROOT + "theme.migrated";

function pref(name) {
  const def = DEFAULTS[name];
  const full = PREF_ROOT + name;
  try {
    switch (typeof def) {
      case "boolean":
        return Services.prefs.getBoolPref(full, def);
      case "number":
        return Services.prefs.getIntPref(full, def);
      default:
        return Services.prefs.getStringPref(full, def);
    }
  } catch (e) {
    return def; // pref exists with another type
  }
}

/** Parse /proc/meminfo into { Name: kB }. Lines like "Active(anon):" are skipped. */
export function parseMeminfo(text) {
  const out = {};
  for (const line of text.split("\n")) {
    const m = /^(\w+):\s+(\d+)/.exec(line);
    if (m) {
      out[m[1]] = Number(m[2]);
    }
  }
  return out;
}

/**
 * Memory level with hysteresis: between critical and criticalRecover, and between low and recover, the previous
 * state decides.
 */
export function computeLevel(prev, availMB, { lowMB, criticalMB, criticalRecoverMB, recoverMB }) {
  if (availMB < criticalMB) {
    return LEVEL_CRITICAL;
  }
  if (prev == LEVEL_CRITICAL && availMB < Math.min(criticalRecoverMB, lowMB)) {
    return LEVEL_CRITICAL;
  }
  if (availMB < lowMB) {
    return LEVEL_LOW;
  }
  if (availMB >= Math.max(recoverMB, lowMB)) {
    return LEVEL_NORMAL;
  }
  return prev == LEVEL_NORMAL ? LEVEL_NORMAL : LEVEL_LOW;
}

/** "#3 example.org" for diagnostics; for log lines only "#3 https:" unless webfox.memory.logHosts is set. */
function describeTab(tab, withHost = true) {
  try {
    const uri = tab.linkedBrowser.currentURI;
    const host = withHost || pref("memory.logHosts") ? uri.asciiHost : "";
    return `#${tab._tPos} ${host || uri.scheme + ":"}`;
  } catch (e) {
    return `#${tab._tPos}`;
  }
}

function hasBeforeUnload(tab) {
  try {
    const browser = tab.linkedBrowser;
    return !!browser.browsingContext && browser.hasBeforeUnload;
  } catch (e) {
    return true; // unknown: treat like a page that may object
  }
}

/** Why a loaded tab must stay loaded, or null if it may be discarded. */
function protectionReason(tab) {
  if (tab.selected || tab.splitview?.hasActiveTab) {
    return "selected";
  }
  if (tab.closing) {
    return "closing";
  }
  const browser = tab.linkedBrowser;
  if (!browser?.isRemoteBrowser) {
    return "parent-process page"; // discardBrowser() refuses these anyway
  }
  if (tab.undiscardable) {
    return "undiscardable";
  }
  if (tab.soundPlaying) {
    return "playing audio";
  }
  if (tab.pictureinpicture) {
    return "picture-in-picture";
  }
  // tabbrowser removes "soundplaying" 3 s after the audio stops (browser.tabs.delayHidingAudioPlayingIconMS);
  // give a playlist or an ad break more time before the tab may go.
  if (Date.now() - (tab._webfoxAudioStoppedAt || 0) < pref("tabs.audioGraceMs")) {
    return "played audio recently";
  }
  try {
    if (
      lazy.webrtcUI.browserHasStreams(browser) ||
      browser.browsingContext?.currentWindowGlobal?.hasActivePeerConnections()
    ) {
      return "webrtc";
    }
  } catch (e) {}
  if (tab.pinned && !pref("tabs.unloadPinned")) {
    return "pinned";
  }
  if (
    !pref("tabs.unloadPrivate") &&
    lazy.PrivateBrowsingUtils.isBrowserPrivate(browser)
  ) {
    return "private";
  }
  if ((tab._webfoxVetoUntil || 0) > Date.now()) {
    return "page refused (beforeunload)";
  }
  return null;
}

function* browserWindows() {
  for (const win of Services.wm.getEnumerator("navigator:browser")) {
    if (!win.closed && win.gBrowser?.tabContainer) {
      yield win;
    }
  }
}

/** All tabs that currently have a browser (= loaded or loading), across windows. */
function loadedTabs() {
  const list = [];
  for (const win of browserWindows()) {
    for (const tab of win.gBrowser.tabs) {
      if (tab.linkedPanel && !tab.closing) {
        list.push({ tab, gBrowser: win.gBrowser });
      }
    }
  }
  return list;
}

function withTimeout(promise, ms) {
  let timer;
  const timeout = new Promise(resolve => {
    timer = setTimeout(resolve, ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

class MemoryGuard {
  #started = false;
  #windows = new Map(); // window -> event handler
  #enforcing = false;
  #enforceAgain = false;
  #enforceTimer = null;
  #lastStuckLog = "";
  #themeChecked = false;

  // watchdog
  #pollTimer = null;
  #polling = false;
  #readFailures = 0;
  #level = LEVEL_NORMAL;
  #watchCap = Infinity;
  #lastStep = 0;
  #lastMinimize = 0;
  #minimizeBackoff = 1; // cooldown factor: doubles while memory stays critical, back to 1 when it is not
  #criticalRounds = 0; // full minimize rounds in the current critical period
  #mem = null; // last parsed meminfo (kB values) + availMB

  // statistics for tests / diagnostics
  #unloaded = 0;
  #refused = 0;
  #minimized = 0;
  #events = [];

  QueryInterface = ChromeUtils.generateQI([
    "nsIObserver",
    "nsISupportsWeakReference",
  ]);

  /** Called once by webfox.cfg (autoconfig), very early during startup. Cheap: only registers observers. */
  init() {
    if (this.#started) {
      return;
    }
    this.#started = true;
    Services.obs.addObserver(this, "final-ui-startup");
    Services.obs.addObserver(this, "browser-delayed-startup-finished");
    Services.obs.addObserver(this, "quit-application-granted");
    Services.prefs.addObserver(PREF_ROOT, this);
    // Windows that already finished startup (only when the module is loaded late, e.g. from a test).
    for (const win of browserWindows()) {
      if (win.gBrowserInit?.delayedStartupFinished) {
        this.#addWindow(win);
      }
    }
  }

  observe(subject, topic, data) {
    switch (topic) {
      case "final-ui-startup":
        Services.obs.removeObserver(this, topic);
        this.#setNewTabURL();
        break;
      case "browser-delayed-startup-finished":
        this.#addWindow(subject);
        this.#migrateThemeOnce();
        break;
      case "quit-application-granted":
        this.#shutdown();
        break;
      case "nsPref:changed":
        this.#log(`pref ${data} changed`);
        if (data == PREF_ROOT + "memory.watchdog") {
          this.#restartWatchdog();
        } else if (data.startsWith(PREF_ROOT + "memory.")) {
          this.#schedulePoll(0);
        }
        this.#scheduleEnforce("pref change", 0);
        break;
    }
  }

  handleEvent(event) {
    if (event.type == "TabAttrModified") {
      const changed = event.detail?.changed || [];
      if (!changed.some(attr => PROTECTION_ATTRS.includes(attr))) {
        return;
      }
      const tab = event.target;
      if (changed.includes("soundplaying") && !tab.soundPlaying && tab.linkedPanel) {
        // Audio stopped: the tab stays protected for audioGraceMs, then gets another chance to be unloaded.
        tab._webfoxAudioStoppedAt = Date.now();
        const grace = pref("tabs.audioGraceMs");
        if (grace > 0) {
          setTimeout(() => this.#scheduleEnforce("audio grace over", 0), grace + 100);
        }
      }
    }
    this.#scheduleEnforce(event.type);
  }

  /** New tabs open this URL instead of about:newtab (no privileged about: content process). */
  #setNewTabURL() {
    const url = pref("newtab.url").trim();
    if (!url) {
      return;
    }
    try {
      lazy.AboutNewTab.newTabURL = url;
      this.#log(`new tab page: ${url}`);
    } catch (e) {
      this.#log(`setting the new tab page failed: ${e}`);
    }
  }

  // ---- tab limiter -------------------------------------------------------------------------------------------

  /** The cap in force now: webfox.tabs.maxLoaded, lowered by the watchdog while memory is low. */
  get effectiveCap() {
    const max = pref("tabs.maxLoaded");
    let cap = max > 0 ? max : Infinity;
    cap = Math.min(cap, this.#watchCap);
    return Math.max(1, cap);
  }

  #addWindow(win) {
    if (!this.#started || this.#windows.has(win) || !win.gBrowser) {
      return;
    }
    const container = win.gBrowser.tabContainer;
    for (const type of TAB_EVENTS) {
      container.addEventListener(type, this);
    }
    this.#windows.set(win, container);
    win.addEventListener(
      "unload",
      () => {
        for (const type of TAB_EVENTS) {
          container.removeEventListener(type, this);
        }
        this.#windows.delete(win);
      },
      { once: true }
    );
    if (this.#windows.size == 1) {
      this.#restartWatchdog();
    }
    this.#addWebGLItem(win);
    this.#scheduleEnforce("window opened");
  }

  #scheduleEnforce(reason, delay = pref("tabs.unloadDelayMs")) {
    if (!this.#started || this.#enforceTimer) {
      return;
    }
    this.#enforceTimer = setTimeout(() => {
      this.#enforceTimer = null;
      this.enforce(reason).catch(e => this.#log(`enforce failed: ${e}`));
    }, delay);
  }

  /**
   * Discard least recently used background tabs until at most `effectiveCap` tabs are loaded.
   *
   * @returns {Promise<number>} number of tabs discarded
   */
  async enforce(reason = "manual") {
    if (this.#enforcing) {
      this.#enforceAgain = true;
      return 0;
    }
    this.#enforcing = true;
    let discarded = 0;
    try {
      do {
        this.#enforceAgain = false;
        if (Services.startup.shuttingDown) {
          break;
        }
        const cap = this.effectiveCap;
        const loaded = loadedTabs();
        let excess = loaded.length - cap;
        if (excess <= 0) {
          this.#lastStuckLog = "";
          break;
        }
        // Least recently used first; tabs that are still loading last (like TabUnloader's isLoading weight -
        // e.g. several links opened in the background at once). Pages that object to being unloaded
        // (beforeunload: unsaved input) are skipped by #discard() and the next tab is tried.
        const candidates = loaded.filter(entry => !protectionReason(entry.tab));
        const busy = tab => (tab.hasAttribute("busy") ? 1 : 0);
        candidates.sort(
          (a, b) =>
            busy(a.tab) - busy(b.tab) || a.tab.lastAccessed - b.tab.lastAccessed
        );
        // Recounted before each discard: tabs may get closed (or the cap raised) during a state flush.
        const overCap = () => loadedTabs().length > this.effectiveCap;
        for (const entry of candidates) {
          if (excess <= 0 || !overCap()) {
            break;
          }
          if (await this.#discard(entry, `${reason}, cap ${cap}`, overCap)) {
            excess--;
            discarded++;
          }
        }
        if (excess > 0 && overCap()) {
          const kept = loadedTabs()
            .map(({ tab }) => protectionReason(tab))
            .filter(Boolean)
            .join(", ");
          const msg = `cap ${cap} exceeded by ${excess}; kept loaded: ${kept}`;
          if (msg != this.#lastStuckLog) {
            this.#lastStuckLog = msg;
            this.#log(msg);
          }
        }
      } while (this.#enforceAgain);
    } finally {
      this.#enforcing = false;
    }
    return discarded;
  }

  async #discard({ tab, gBrowser }, why, stillNeeded) {
    const name = describeTab(tab, false);
    // Save the latest session state (scroll position, form fields) so the tab comes back as it was.
    try {
      await withTimeout(
        gBrowser.prepareDiscardBrowser(tab),
        pref("tabs.flushTimeoutMs")
      );
    } catch (e) {
      this.#log(`state flush for ${name} failed: ${e}`);
    }
    // The user may have selected it (or audio started, or other tabs were closed) while we waited.
    if (!tab.linkedPanel || protectionReason(tab) || !stillNeeded()) {
      return false;
    }
    let ok = false;
    try {
      // Not forced: refuses tabs with an open dialog, and asks beforeunload handlers without prompting.
      ok = gBrowser.discardBrowser(tab, false);
    } catch (e) {
      this.#log(`discarding ${name} threw: ${e}`);
    }
    if (ok) {
      this.#unloaded++;
      this.#log(`unloaded ${name} (${why})`);
    } else if (tab.linkedPanel && !tab.selected && !tab.closing) {
      this.#refused++;
      tab._webfoxVetoUntil = Date.now() + pref("tabs.vetoBackoffMs");
      this.#log(`${name} refused to unload (dialog or unsaved input)`);
    }
    return ok;
  }

  // ---- memory watchdog ---------------------------------------------------------------------------------------

  #restartWatchdog() {
    clearTimeout(this.#pollTimer);
    this.#pollTimer = null;
    this.#readFailures = 0;
    if (!pref("memory.watchdog")) {
      this.#setLevel(LEVEL_NORMAL, "watchdog disabled");
      this.#watchCap = Infinity;
      return;
    }
    this.#schedulePoll(0);
  }

  #schedulePoll(delay) {
    if (!this.#started || !pref("memory.watchdog") || !this.#windows.size) {
      return;
    }
    clearTimeout(this.#pollTimer);
    this.#pollTimer = setTimeout(() => {
      this.#pollTimer = null;
      this.poll()
        .catch(e => this.#log(`poll failed: ${e}`))
        .finally(() => {
          const ms =
            this.#level == LEVEL_NORMAL
              ? pref("memory.pollMs")
              : Math.min(FAST_POLL_MS, pref("memory.pollMs"));
          if (!this.#pollTimer && this.#readFailures < MAX_READ_FAILURES) {
            this.#schedulePoll(Math.max(250, ms));
          }
        });
    }, delay);
  }

  async #readMemory() {
    // /proc files report size 0, so read with an explicit maximum (IOUtils.readUTF8 would return "").
    const bytes = await IOUtils.read(pref("memory.meminfoPath"), {
      maxBytes: 16384,
    });
    const info = parseMeminfo(new TextDecoder().decode(bytes));
    if (!info.MemAvailable) {
      throw new Error("no MemAvailable in meminfo");
    }
    let availKB = info.MemAvailable;
    if (pref("memory.excludeCmaFree") && info.CmaFree) {
      availKB -= info.CmaFree;
    }
    return { ...info, availMB: Math.round(availKB / 1024) };
  }

  /** One watchdog step (also callable from tests). */
  async poll() {
    if (this.#polling || Services.startup.shuttingDown) {
      return;
    }
    this.#polling = true;
    try {
      let mem;
      try {
        mem = await this.#readMemory();
        this.#readFailures = 0;
      } catch (e) {
        if (++this.#readFailures == MAX_READ_FAILURES) {
          this.#log(`cannot read ${pref("memory.meminfoPath")}, watchdog stopped: ${e}`);
          this.#setLevel(LEVEL_NORMAL, "watchdog stopped");
          this.#watchCap = Infinity;
        }
        return;
      }
      this.#mem = mem;
      const thresholds = {
        lowMB: pref("memory.lowMB"),
        criticalMB: pref("memory.criticalMB"),
        criticalRecoverMB: pref("memory.criticalRecoverMB"),
        recoverMB: pref("memory.recoverMB"),
      };
      const level = computeLevel(this.#level, mem.availMB, thresholds);
      const minLoaded = Math.max(1, pref("memory.minLoaded"));
      const now = Date.now();

      if (level != LEVEL_CRITICAL) {
        this.#criticalRounds = 0;
        this.#minimizeBackoff = 1;
      }

      if (level == LEVEL_NORMAL) {
        this.#setLevel(level, "memory recovered");
        this.#watchCap = Infinity;
        return;
      }

      if (level == LEVEL_CRITICAL) {
        this.#setLevel(level, "unloading all background tabs");
        this.#watchCap = minLoaded;
        await this.enforce("memory critical");
        if (this.#minimize(true)) {
          // Still critical next time: wait 1x, 2x, 4x, 8x the cooldown between rounds.
          this.#criticalRounds++;
          this.#minimizeBackoff = Math.min(
            MAX_MINIMIZE_BACKOFF,
            2 ** Math.max(0, this.#criticalRounds - 1)
          );
        }
        return;
      }

      // LEVEL_LOW: lower the cap step by step (one tab per lowStepMs).
      const entering = this.#level == LEVEL_NORMAL;
      this.#setLevel(level, "unloading background tabs step by step");
      if (entering || now - this.#lastStep >= pref("memory.lowStepMs")) {
        this.#lastStep = now;
        const loaded = loadedTabs().length;
        const cap = Math.max(minLoaded, Math.min(this.#watchCap, loaded) - 1);
        this.#watchCap = cap;
        const discarded = await this.enforce("memory low");
        if (!discarded) {
          this.#minimize(false); // nothing (more) to unload: free caches instead
        }
      }
    } finally {
      this.#polling = false;
    }
  }

  #setLevel(level, what) {
    if (level == this.#level) {
      return;
    }
    const m = this.#mem;
    const cma = m?.CmaTotal
      ? `, CmaFree ${Math.round(m.CmaFree / 1024)}/${Math.round(m.CmaTotal / 1024)} MB`
      : "";
    this.#log(
      `memory ${this.#level} -> ${level}: available ${m?.availMB ?? "?"} MB${cma}, ` +
        `${loadedTabs().length} tabs loaded; ${what}`
    );
    this.#level = level;
  }

  /**
   * full = nsIMemoryReporterManager.minimizeMemoryUsage(): three "memory-pressure"/"heap-minimize" rounds in the
   * parent, each forwarded to every content process by ContentParent (GC/CC, image/font/WebRender caches, bfcache
   * content viewers, jemalloc dirty pages). light = a single round.
   *
   * @returns {boolean} false if skipped because of the cooldown
   */
  #minimize(full) {
    const now = Date.now();
    const cooldown = pref("memory.minimizeCooldownMs") * this.#minimizeBackoff;
    if (now - this.#lastMinimize < cooldown) {
      return false;
    }
    this.#lastMinimize = now;
    this.#minimized++;
    this.#log(`minimizing memory (${full ? "full" : "light"})`);
    if (full) {
      Cc["@mozilla.org/memory-reporter-manager;1"]
        .getService(Ci.nsIMemoryReporterManager)
        .minimizeMemoryUsage(() => this.#log("memory minimized"));
    } else {
      Services.obs.notifyObservers(null, "memory-pressure", "heap-minimize");
    }
    return true;
  }

  // ---- WebGL menu item ---------------------------------------------------------------------------------------

  /** Hooks the app menu's main view; the view may still be in its lazy template (appMenu-viewCache). */
  #addWebGLItem(win) {
    try {
      const view = win.PanelMultiView?.getViewNode(win.document, "appMenu-mainView");
      if (!view) {
        this.#log("app menu not found, no WebGL menu item");
        return;
      }
      view.addEventListener("ViewShowing", event => {
        if (event.target == view) {
          this.#updateWebGLItem(win, view);
        }
      });
    } catch (e) {
      this.#log(`WebGL menu item not added: ${e}`);
    }
  }

  /** On every menu opening: create the item once, then sync its check mark with the pref. */
  #updateWebGLItem(win, view) {
    try {
      let item = view.querySelector("#" + WEBGL_ITEM_ID);
      if (!item) {
        const body = view.querySelector(".panel-subview-body");
        if (!body) {
          this.#log("app menu has no item list, no WebGL menu item");
          return;
        }
        item = win.document.createXULElement("toolbarbutton");
        item.id = WEBGL_ITEM_ID;
        item.className = "subviewbutton";
        item.setAttribute("type", "checkbox");
        item.setAttribute("label", "WebGL");
        item.setAttribute("tooltiptext", "3D graphics for web pages; applies to pages loaded afterwards");
        item.setAttribute("closemenu", "none"); // the menu stays open and shows the new state
        item.addEventListener("command", () => this.#toggleWebGL(item));
        // after the zoom row (page display), else at the end
        const zoom = view.querySelector("#appMenu-zoom-controls");
        body.insertBefore(item, zoom?.parentNode == body ? zoom.nextSibling : null);
      }
      item.toggleAttribute("checked", !Services.prefs.getBoolPref(WEBGL_PREF, false));
    } catch (e) {
      this.#log(`WebGL menu item: ${e}`);
    }
  }

  #toggleWebGL(item) {
    try {
      const enable = Services.prefs.getBoolPref(WEBGL_PREF, false);
      Services.prefs.setBoolPref(WEBGL_PREF, !enable);
      item.toggleAttribute("checked", enable);
      this.#log(`WebGL ${enable ? "on" : "off"} (pages loaded from now on)`);
    } catch (e) {
      this.#log(`switching WebGL failed: ${e}`);
    }
  }

  // ---- webfox theme ------------------------------------------------------------------------------------------

  /** First browser window only; asynchronous, never throws. */
  #migrateThemeOnce() {
    if (this.#themeChecked) {
      return;
    }
    this.#themeChecked = true;
    this.#migrateTheme().catch(e => this.#log(`switching to the webfox theme failed: ${e}`));
  }

  async #migrateTheme() {
    if (Services.prefs.getBoolPref(THEME_MIGRATED_PREF, false)) {
      return;
    }
    const firefoxDefault = lazy.AddonSettings.DEFAULT_THEME_ID;
    const active = Services.prefs.getStringPref(ACTIVE_THEME_PREF, firefoxDefault);
    if (active != firefoxDefault) {
      // webfox theme: new profile, Firefox installs and enables its active built-in theme itself
      // (BuiltInThemes.maybeInstallActiveBuiltInTheme). Any other theme was picked by the user.
      Services.prefs.setBoolPref(THEME_MIGRATED_PREF, true);
      if (active != THEME_ID) {
        this.#log(`keeping the theme ${active}`);
      }
      return;
    }
    const config = lazy.BuiltInThemeConfig.get(THEME_ID);
    if (!config) {
      this.#log("this build has no webfox theme");
      return;
    }
    // No-op if this version is installed already (the same call BuiltInThemes makes).
    await lazy.AddonManager.maybeInstallBuiltinAddon(THEME_ID, config.version, config.path);
    const theme = await lazy.AddonManager.getAddonByID(THEME_ID);
    if (!theme) {
      throw new Error(`${THEME_ID} is not installed`);
    }
    // The user may have picked a theme in the meantime.
    if (Services.prefs.getStringPref(ACTIVE_THEME_PREF, firefoxDefault) == firefoxDefault) {
      await theme.enable();
    }
    Services.prefs.setBoolPref(THEME_MIGRATED_PREF, true);
    this.#log(`theme: ${Services.prefs.getStringPref(ACTIVE_THEME_PREF, "?")}`);
  }

  // ---- misc --------------------------------------------------------------------------------------------------

  #shutdown() {
    clearTimeout(this.#pollTimer);
    clearTimeout(this.#enforceTimer);
    this.#pollTimer = this.#enforceTimer = null;
    this.#started = false;
  }

  #log(msg) {
    const line = `[webfox-memguard] ${msg}`;
    this.#events.push(`${new Date().toISOString().slice(11, 19)} ${msg}`);
    if (this.#events.length > 100) {
      this.#events.shift();
    }
    if (pref("memory.log")) {
      dump(line + "\n");
      Services.console.logStringMessage(line);
    }
  }

  /** Snapshot for tests and diagnostics (Marionette, Browser Console). */
  state() {
    return {
      started: this.#started,
      windows: this.#windows.size,
      level: this.#level,
      availableMB: this.#mem?.availMB ?? null,
      cmaFreeMB: this.#mem?.CmaFree != null ? Math.round(this.#mem.CmaFree / 1024) : null,
      maxLoaded: pref("tabs.maxLoaded"),
      cap: this.effectiveCap,
      loaded: loadedTabs().map(({ tab }) => ({
        tab: describeTab(tab),
        selected: tab.selected,
        protectedBy: protectionReason(tab),
        beforeUnload: hasBeforeUnload(tab),
        lastAccessed: tab.lastAccessed,
      })),
      totalTabs: [...browserWindows()].reduce((n, w) => n + w.gBrowser.tabs.length, 0),
      unloaded: this.#unloaded,
      refused: this.#refused,
      minimized: this.#minimized,
      minimizeBackoff: this.#minimizeBackoff,
      events: this.#events.slice(-30),
    };
  }
}

export const WebfoxMemoryGuard = new MemoryGuard();
