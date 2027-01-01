/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// TV mode (#49): YouTube's interface for TVs, made for the remote. Started by webfox.cfg.
//
// YouTube serves it at youtube.com/tv, and only to browsers that identify as a TV. While TV mode is on:
//   - Opening YouTube's home page or a video goes to the TV interface (tvURL below). YouTube's other pages (channels,
//     playlists, settings) stay as they are.
//   - Only the TV interface gets a webOS TV user agent: the top-level page, what it loads, and its scripts. It is set
//     on the tab when the page is requested, and taken off again when the tab goes anywhere else. Every other page,
//     YouTube's normal ones too, sees Firefox's.
//   - webfox's toolbar is hidden while a TV page is selected (webfox-ui.css). It comes back with the pointer at the
//     top edge, or with Back where the page has no use for it, and goes again with a click on the page. Not the window's
//     fullscreen mode: a TV's window manager may keep every window fullscreen, and then there is no way back.
//   - The remote's keys belong to the page: webfox's own arrow keys stay out (WebfoxSpatialNavChild.sys.mjs), and Back
//     reaches the page as LG's key code. If nothing changes there, Back is webfox's again (WebfoxRemote.sys.mjs).
// "YouTube for TV" in the app menu switches it (webfox.tv.enabled); an open YouTube page changes over at once.

const PREF = "webfox.tv.enabled";
const ITEM_ID = "appMenu-webfox-tv-button";
const TV_PATH = "/tv";
// on the browser window's root element: hides the toolbar
const HIDE_ATTRIBUTE = "webfox-tv-page";

const lazy = {};
ChromeUtils.defineLazyGetter(lazy, "defaultUserAgent", () => {
  return Cc["@mozilla.org/network/protocol;1?name=http"].getService(Ci.nsIHttpProtocolHandler).userAgent;
});

function log(msg) {
  dump(`[webfox-tv] ${msg}\n`);
}

export const WebfoxTvMode = {
  _started: false,

  init() {
    if (this._started) {
      return;
    }
    this._started = true;
    Services.obs.addObserver(this, "http-on-modify-request");
    Services.obs.addObserver(this, "browser-delayed-startup-finished");
  },

  get enabled() {
    return Services.prefs.getBoolPref(PREF, true);
  },

  get userAgent() {
    return Services.prefs.getStringPref("webfox.tv.userAgent", "");
  },

  // "https:" page on one of the sites; tests add their own host (then also http:)
  isSite(uri) {
    try {
      const hosts = Services.prefs.getStringPref("webfox.tv.hosts", "").split(/[\s,]+/);
      return (uri.schemeIs("https") || uri.host === "localhost") && hosts.includes(uri.host);
    } catch (e) {
      return false; // no host (about:, data:)
    }
  },

  isTvPage(uri) {
    return this.isSite(uri) && (uri.filePath === TV_PATH || uri.filePath === TV_PATH + "/");
  },

  // the TV interface's address for a normal page, or null if it has none
  tvURL(uri) {
    const params = new URLSearchParams(uri.query);
    let video = null;
    if (uri.filePath === "/watch") {
      video = params.get("v");
    } else {
      video = /^\/shorts\/([\w-]+)$/.exec(uri.filePath)?.[1];
    }
    if (video) {
      return `${uri.prePath}${TV_PATH}#/watch?v=${encodeURIComponent(video)}`;
    }
    return uri.filePath === "/" ? uri.prePath + TV_PATH : null;
  },

  // the normal address of what the TV interface shows
  normalURL(uri) {
    const video = /^\/watch\?(?:.*&)?v=([\w-]+)/.exec(uri.ref)?.[1];
    return video ? `${uri.prePath}/watch?v=${video}` : `${uri.prePath}/`;
  },

  observe(subject, topic) {
    try {
      if (topic === "http-on-modify-request") {
        this.onRequest(subject);
      } else {
        this.onWindow(subject);
      }
    } catch (e) {
      log(`${topic}: ${e}\n${e?.stack || ""}`);
    }
  },

  // Every top-level page request, before it is sent
  onRequest(subject) {
    if (!(subject instanceof Ci.nsIHttpChannel)) {
      return;
    }
    const { loadInfo } = subject;
    if (loadInfo?.externalContentPolicyType !== Ci.nsIContentPolicy.TYPE_DOCUMENT) {
      return;
    }
    const bc = loadInfo.browsingContext || loadInfo.targetBrowsingContext;
    if (!bc || bc !== bc.top || !bc.isContent) {
      return;
    }
    const uri = subject.URI;
    if (this.enabled && this.isSite(uri) && !this.isTvPage(uri) && subject.requestMethod === "GET") {
      const target = this.tvURL(uri);
      if (target) {
        subject.redirectTo(Services.io.newURI(target));
        return;
      }
    }
    if (this.setUserAgent(bc, uri)) {
      subject.setRequestHeader("User-Agent", bc.customUserAgent || lazy.defaultUserAgent, false);
    }
  },

  // The TV user agent on the tab for a TV page, none otherwise. True if that changed something.
  setUserAgent(bc, uri) {
    const tv = this.userAgent;
    const want = this.enabled && this.isTvPage(uri) ? tv : "";
    const now = bc.customUserAgent;
    if (now === want || (!want && now !== tv)) {
      return false; // right already, or set by something else (developer tools)
    }
    bc.customUserAgent = want;
    return true;
  },

  onWindow(win) {
    const { gBrowser } = win;
    // pages from the back/forward cache come without a request
    gBrowser.addTabsProgressListener({
      onLocationChange: (browser, progress, request, uri) => {
        if (!progress.isTopLevel) {
          return;
        }
        if (browser.browsingContext) {
          this.setUserAgent(browser.browsingContext, uri);
        }
        if (browser === gBrowser.selectedBrowser) {
          this.updateWindow(win);
        }
      },
    });
    gBrowser.tabContainer.addEventListener("TabSelect", () => this.updateWindow(win));
    const pointer = event => {
      if (event.type === "mousemove" && event.clientY <= 1 && this.toolbarHidden(win)) {
        this.showToolbar(win);
      } else if (event.type === "mousedown" && event.target === gBrowser.selectedBrowser) {
        this.updateWindow(win);
      }
    };
    win.addEventListener("mousemove", pointer, true);
    win.addEventListener("mousedown", pointer, true);
    this.updateWindow(win);

    const view = win.PanelMultiView?.getViewNode(win.document, "appMenu-mainView");
    if (view) {
      view.addEventListener("ViewShowing", event => {
        if (event.target === view) {
          this.updateMenuItem(win, view);
        }
      });
    } else {
      log("app menu not found, no menu item");
    }
  },

  selectedIsTv(win) {
    return this.enabled && !!win.gBrowser && this.isTvPage(win.gBrowser.selectedBrowser.currentURI);
  },

  // After a page or tab change: hidden for a TV page, shown for any other
  updateWindow(win) {
    if (this.selectedIsTv(win)) {
      this.hideToolbar(win);
    } else {
      this.showToolbar(win);
    }
  },

  hideToolbar(win) {
    win.document.documentElement.setAttribute(HIDE_ATTRIBUTE, "true");
  },

  showToolbar(win) {
    if (!this.toolbarHidden(win)) {
      return;
    }
    win.document.documentElement.removeAttribute(HIDE_ATTRIBUTE);
    // in a fullscreen window Firefox may have moved the toolbar away as well
    if (win.fullScreen) {
      win.FullScreen.showNavToolbox();
    }
  },

  toolbarHidden(win) {
    return win.document.documentElement.hasAttribute(HIDE_ATTRIBUTE);
  },

  updateMenuItem(win, view) {
    try {
      let item = view.querySelector("#" + ITEM_ID);
      if (!item) {
        const body = view.querySelector(".panel-subview-body");
        if (!body) {
          log("app menu has no item list, no menu item");
          return;
        }
        item = win.document.createXULElement("toolbarbutton");
        item.id = ITEM_ID;
        item.className = "subviewbutton";
        item.setAttribute("type", "checkbox");
        item.setAttribute("label", "YouTube for TV");
        item.setAttribute("tooltiptext", "YouTube's interface for TVs and the remote; off: the normal website");
        item.addEventListener("command", () => this.toggle(win)); // closes the menu: an open YouTube page changes
        const zoom = view.querySelector("#appMenu-zoom-controls");
        body.insertBefore(item, zoom?.parentNode === body ? zoom.nextSibling : null);
      }
      item.toggleAttribute("checked", this.enabled);
    } catch (e) {
      log(`menu item: ${e}`);
    }
  },

  toggle(win) {
    const enable = !this.enabled;
    Services.prefs.setBoolPref(PREF, enable);
    log(enable ? "on" : "off");
    const browser = win.gBrowser.selectedBrowser;
    const uri = browser.currentURI;
    let target = null;
    if (enable && this.isSite(uri)) {
      target = this.tvURL(uri);
    } else if (!enable && this.isTvPage(uri)) {
      target = this.normalURL(uri);
    }
    if (target) {
      browser.fixupAndLoadURIString(target, {
        triggeringPrincipal: Services.scriptSecurityManager.createContentPrincipal(uri, {}),
      });
    }
    this.updateWindow(win);
  },

  // Index of the last page in the tab's history that is not part of the TV interface, or -1
  lastOtherPage(browser) {
    const history = browser.browsingContext.sessionHistory;
    for (let i = (history?.index ?? 0) - 1; i >= 0; i--) {
      if (!this.isTvPage(history.getEntryAtIndex(i).URI)) {
        return i;
      }
    }
    return -1;
  },
};
