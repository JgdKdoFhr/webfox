/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// The TV remote's Back key in every webfox window (#48, #54). Started by webfox.cfg.
//
// LG's system UI keeps Back unless the active window claims it; the webOS GDK patch claims it for every toplevel and
// delivers it as XF86Back, which Firefox turns into a "BrowserBack" keydown. Firefox itself only uses that key for
// history (an AppCommand), and dialog windows ignore it, so Back would do nothing there. webfox handles it instead,
// in the capture phase of the window before anything else sees it, and closes the innermost open thing:
//   1. a popup (menu, context menu, panel); in a panel subview, back to the previous view
//   2. separate windows (About, Library, Page Info, ...): the window itself; there is no window manager to close them
//   3. browser window, in order: a window-modal dialog, a tab dialog or page prompt, an in-page dialog of a settings
//      page, fullscreen, the find bar, the address bar's results or typed text, then the tab's history
//   4. a tab without history that was opened from another tab (a link opening a new tab): close it, back to that tab
//   5. otherwise "Press Back again to exit webfox"; a second Back within EXIT_HINT_MS quits (session restore keeps
//      the tabs)
// Pages do not see Back, except in TV mode (WebfoxTvMode.sys.mjs, #49): there the page gets it first. If the page does
// nothing with it, Back goes to the last page before the TV interface, or back to the tab it was opened from, or shows
// the toolbar with "Press Back again to exit webfox". In the toolbar or the tabs, Back returns to the page.
//
// Arrow keys (#48): on web pages WebfoxSpatialNavChild.sys.mjs (registered here) moves between links and fields; Up
// at the top of a page comes here (WebfoxSpatialNavParent.sys.mjs) and goes to the toolbar. Here:
//   toolbar (nav-bar): Left/Right through its buttons and the address bar as one row, Up to the tabs, Down to the
//     page; OK is Firefox's (buttons: ToolbarKeyboardNavigator; address bar: LG's keyboard, Firefox patch 0016)
//   tabs: Left/Right move Firefox's tab focus frame without switching tabs (each switch would reload unloaded tabs),
//     past the last tab to the new-tab button; OK switches to the tab and goes to the page; Down to the toolbar
//   a blank page (about:blank, no page script to ask): Up to the toolbar
// Open popups, dialogs and the address bar's results keep their keys. webfox.remote.arrowNavigation = false: off.

const EXIT_HINT_MS = 3000;
const EXIT_HINT_ID = "webfox-back-exit";
const NAV_KEYS = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Enter"]);

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  PanelMultiView: "moz-src:///browser/components/customizableui/PanelMultiView.sys.mjs",
  WebfoxTvMode: "resource://webfox/WebfoxTvMode.sys.mjs",
});

function log(msg) {
  dump(`[webfox-remote] ${msg}\n`);
}

export const WebfoxRemote = {
  _started: false,
  // open popups per window, innermost last (popupshown/popuphidden)
  _popups: new WeakMap(),
  // the toolbar stop that had the focus last, per window
  _lastStop: new WeakMap(),
  _exitUntil: 0,
  // the exit hint came from a TV page: the focus is in the toolbar, and a second Back still quits
  _tvExit: false,
  _tvBackPending: false,
  // last action, for tools/remote-test.py
  lastAction: null,

  init() {
    if (this._started) {
      return;
    }
    this._started = true;
    Services.ww.registerNotification(this);
    try {
      // arrow keys on web pages: WebfoxSpatialNavChild.sys.mjs, in the content process; its keydown listener is in
      // the system group, so the page's own handlers come first
      ChromeUtils.registerWindowActor("WebfoxSpatialNav", {
        parent: { esModuleURI: "resource://webfox/WebfoxSpatialNavParent.sys.mjs" },
        child: {
          esModuleURI: "resource://webfox/WebfoxSpatialNavChild.sys.mjs",
          events: { keydown: { mozSystemGroup: true } },
        },
        matches: ["<all_urls>"],
        messageManagerGroups: ["browsers"],
      });
    } catch (e) {
      log(`arrow keys: ${e}`);
    }
  },

  observe(subject, topic) {
    if (topic !== "domwindowopened") {
      return;
    }
    this.attach(subject);
  },

  // Listeners on the window root: it gets the events of every document in the window, also of in-process frames
  // (window and tab dialogs, settings pages), which the window itself does not see; for pages in content processes
  // it sees them before they are sent there. The root belongs to the outer window: it exists from the first event of a
  // new window and stays when the window's document loads.
  attach(win) {
    if (this._popups.has(win)) {
      return;
    }
    this._popups.set(win, []);
    const listener = { handleEvent: event => this.onEvent(win, event) };
    for (const type of ["keydown", "keyup", "popupshown", "popuphidden"]) {
      win.windowRoot.addEventListener(type, listener, true);
    }
  },

  onEvent(win, event) {
    switch (event.type) {
      case "keydown":
      case "keyup":
        if (event.key !== "BrowserBack" || !event.isTrusted) {
          if (event.type === "keydown" && NAV_KEYS.has(event.key)) {
            this.onNavKey(win, event);
          }
          return;
        }
        // nothing else gets it: no history AppCommand from Firefox's widget, no page, no menu
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.type === "keydown" && !event.repeat) {
          try {
            this.lastAction = this.back(win);
            log(`Back: ${this.lastAction}`);
          } catch (e) {
            this.lastAction = `error: ${e}`;
            log(`Back failed: ${e}\n${e?.stack || ""}`);
          }
        }
        break;
      case "popupshown": {
        const popup = event.target;
        if (popup.localName === "tooltip" || popup.getAttribute("type") === "arrow-tooltip") {
          return;
        }
        const stack = this._popups.get(win);
        if (stack && !stack.includes(popup)) {
          stack.push(popup);
        }
        break;
      }
      case "popuphidden": {
        const stack = this._popups.get(win);
        const i = stack ? stack.indexOf(event.target) : -1;
        if (i >= 0) {
          stack.splice(i, 1);
        }
        break;
      }
    }
  },

  // One Back press in `win`. Returns what it did.
  back(win) {
    const popup = this.closeTopPopup(win);
    if (popup) {
      return popup;
    }
    const gBrowser = win.gBrowser;
    if (!gBrowser) {
      const dialog = win.document.querySelector("dialog");
      if (dialog && typeof dialog.cancelDialog === "function") {
        dialog.cancelDialog();
        return "cancel dialog window";
      }
      win.close();
      return "close window";
    }

    if (this.closeSubDialog(win.gDialogBox?.dialog)) {
      return "close window dialog";
    }
    const browser = gBrowser.selectedBrowser;
    const box = browser.tabDialogBox; // only exists once a tab dialog or prompt was opened
    for (const manager of [box?._tabDialogManager, box?._contentDialogManager]) {
      if (manager?.hasDialogs && this.closeSubDialog(manager._topDialog)) {
        return "close tab dialog";
      }
    }
    if (!browser.isRemoteBrowser) {
      // settings pages (about:preferences) open their dialogs inside the page; gSubDialog is a lazy getter there:
      // only look at it once it has been created
      const desc = browser.contentWindow && Object.getOwnPropertyDescriptor(browser.contentWindow, "gSubDialog");
      const manager = desc && desc.value;
      if (manager?.hasDialogs && this.closeSubDialog(manager._topDialog)) {
        return "close page dialog";
      }
    }

    const tv = lazy.WebfoxTvMode.selectedIsTv(win);
    if (tv && this._tvExit && Date.now() < this._exitUntil) {
      this._exitUntil = 0;
      this.quit();
      return "quit";
    }

    const doc = win.document;
    if (doc.fullscreenElement) {
      doc.exitFullscreen();
      return "exit fullscreen";
    }
    if (gBrowser.isFindBarInitialized()) {
      const findBar = gBrowser.getCachedFindBar();
      if (!findBar.hidden) {
        findBar.close();
        return "close find bar";
      }
    }
    const urlbar = win.gURLBar;
    if (urlbar?.view?.isOpen) {
      urlbar.view.close();
      return "close address bar results";
    }
    if (urlbar?.focused && urlbar.valueIsTyped) {
      urlbar.handleRevert();
      browser.focus();
      return "revert address bar";
    }
    if (this.zone(win).kind) {
      browser.focus();
      if (tv) {
        lazy.WebfoxTvMode.hideToolbar(win);
      }
      return "back to page";
    }

    if (tv) {
      this.tvBack(win, browser);
      return "to the TV page";
    }
    if (gBrowser.canGoBack) {
      gBrowser.goBack();
      return "history back";
    }
    return this.leave(win);
  },

  // TV mode: the page first; webfox's own Back only if nothing changed there
  async tvBack(win, browser) {
    if (this._tvBackPending) {
      return; // still waiting for the page
    }
    this._tvBackPending = true;
    let used = false;
    try {
      used = await browser.browsingContext.currentWindowGlobal
        .getActor("WebfoxSpatialNav")
        .sendQuery("WebfoxSpatialNav:TvBack");
    } catch (e) {
      log(`Back to the TV page: ${e}`); // page gone or still loading
    } finally {
      this._tvBackPending = false;
    }
    if (used || win.closed || browser !== win.gBrowser.selectedBrowser || !lazy.WebfoxTvMode.selectedIsTv(win)) {
      return;
    }
    const index = lazy.WebfoxTvMode.lastOtherPage(browser);
    if (index >= 0) {
      browser.gotoIndex(index);
      this.lastAction = "leave TV page";
    } else {
      this.lastAction = this.leave(win, true);
    }
    log(`Back, not used by the TV page: ${this.lastAction}`);
  },

  // Back where there is nothing left to go back to in the tab
  leave(win, tv = false) {
    const gBrowser = win.gBrowser;
    const tab = gBrowser.selectedTab;
    const opener = tab.owner || tab.openerTab;
    if (opener && opener !== tab && opener.isConnected && !opener.closing && gBrowser.visibleTabs.length > 1) {
      gBrowser.removeTab(tab, { animate: false });
      // a page that asks before leaving (beforeunload) keeps its tab and shows the question
      if (tab.closing || !tab.isConnected) {
        gBrowser.selectedTab = opener;
      }
      return "close tab, back to opener";
    }

    const now = Date.now();
    if (now < this._exitUntil) {
      this._exitUntil = 0;
      this.quit();
      return "quit";
    }
    this._exitUntil = now + EXIT_HINT_MS;
    this._tvExit = tv;
    if (tv) {
      lazy.WebfoxTvMode.showToolbar(win); // the hint is there, and so is the menu to switch TV mode off
      this.enterToolbar(win);
    }
    this.showExitHint(win);
    return "exit hint";
  },

  // --- arrow keys in the toolbar and the tabs (#48)

  // Where the focus is: { kind: "toolbar" | "tabs" | "blank" | null, el }
  zone(win) {
    // the window's own focused element (for a page: its <browser>), also while another window is active
    const el = Services.focus.getFocusedElementForWindow(win, false, {});
    if (!el) {
      return { kind: null, el };
    }
    if (el.closest("#nav-bar")) {
      return { kind: "toolbar", el };
    }
    if (el.closest("#TabsToolbar")) {
      return { kind: "tabs", el };
    }
    const browser = win.gBrowser?.selectedBrowser;
    if (el === browser && browser.currentURI?.spec === "about:blank") {
      return { kind: "blank", el };
    }
    return { kind: null, el };
  },

  onNavKey(win, event) {
    if (!event.isTrusted || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
      return;
    }
    if (!win.gBrowser || !Services.prefs.getBoolPref("webfox.remote.arrowNavigation", true)) {
      return;
    }
    if ((this._popups.get(win) || []).some(p => p.state === "open") || win.gDialogBox?.isOpen) {
      return;
    }
    const { kind, el } = this.zone(win);
    let action = null;
    try {
      if (kind === "toolbar") {
        action = this.toolbarKey(win, el, event.key);
      } else if (kind === "tabs") {
        action = this.tabsKey(win, el, event.key);
      } else if (kind === "blank" && event.key === "ArrowUp") {
        action = this.enterToolbar(win);
      }
    } catch (e) {
      log(`${event.key} failed: ${e}
${e?.stack || ""}`);
    }
    if (action) {
      event.preventDefault();
      event.stopPropagation();
      this.lastAction = action;
    }
  },

  // The toolbar's stops from left to right: its buttons (not the ones inside the address bar) and the address bar
  toolbarStops(win) {
    const bar = win.document.getElementById("nav-bar");
    const stops = [];
    for (const el of bar?.querySelectorAll("toolbarbutton, #urlbar-input") || []) {
      if (el.id !== "urlbar-input" && el.closest("#urlbar-container, #urlbar")) {
        continue;
      }
      if (el.disabled || el.getAttribute("keyNav") === "false" || el.closest("panel, menupopup")) {
        continue;
      }
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height || !el.checkVisibility({ checkVisibilityCSS: true })) {
        continue;
      }
      stops.push({ el, left: r.left });
    }
    stops.sort((a, b) => a.left - b.left);
    return stops.map(s => s.el).filter((el, i, all) => !all.some(o => o !== el && el.contains(o)));
  },

  focusStop(win, el, remember = true) {
    if (remember) {
      this._lastStop.set(win, el);
    }
    if (el.id === "urlbar-input") {
      win.gURLBar.focus();
    } else if (win.ToolbarKeyboardNavigator?._focusButton) {
      win.ToolbarKeyboardNavigator._focusButton(el); // focusable only while it has the focus, as Firefox does it
    } else {
      el.setAttribute("tabindex", "-1");
      el.focus();
    }
  },

  // From the page or the tabs: the stop that had the focus last, otherwise the address bar
  enterToolbar(win) {
    const stops = this.toolbarStops(win);
    const last = this._lastStop.get(win);
    const target = stops.includes(last) ? last : stops.find(el => el.id === "urlbar-input") || stops[0];
    if (!target) {
      return null;
    }
    this.focusStop(win, target);
    return "toolbar";
  },

  enterTabs(win) {
    const tabs = win.gBrowser.tabContainer;
    win.gBrowser.selectedTab.focus();
    tabs.ariaFocusedItem = win.gBrowser.selectedTab;
    return "tabs";
  },

  toolbarKey(win, el, key) {
    if (el.id === "urlbar-input" && win.gURLBar.view.isOpen) {
      return null; // the results: Firefox's keys
    }
    switch (key) {
      case "ArrowLeft":
      case "ArrowRight": {
        const stops = this.toolbarStops(win);
        const i = stops.findIndex(s => s === el || s.contains(el));
        const next = stops[i + ((key === "ArrowRight") !== win.RTL_UI ? 1 : -1)];
        if (next) {
          this.focusStop(win, next);
          return "toolbar move";
        }
        return "toolbar end"; // stay, and keep the caret of the address bar where it is
      }
      case "ArrowUp":
        this._lastStop.set(win, el);
        return this.enterTabs(win);
      case "ArrowDown":
        this._lastStop.set(win, el);
        win.gBrowser.selectedBrowser.focus();
        return "page";
    }
    return null; // OK: the button's or the address bar's own
  },

  tabsKey(win, el, key) {
    const gBrowser = win.gBrowser;
    const tabs = gBrowser.tabContainer;
    const items = tabs.ariaFocusableItems;
    const newTab = win.document.getElementById("tabs-newtab-button");
    const onNewTab = el === newTab;
    const current = onNewTab ? null : tabs.ariaFocusedItem || gBrowser.selectedTab;
    const i = items.indexOf(current);
    const forward = (key === "ArrowRight") !== win.RTL_UI;
    switch (key) {
      case "ArrowLeft":
      case "ArrowRight":
        if (onNewTab) {
          if (forward) {
            return "tabs end";
          }
          this.enterTabs(win);
          tabs.ariaFocusedItem = items.at(-1);
          tabs.arrowScrollbox?.ensureElementIsVisible?.(items.at(-1));
          return "tabs move";
        }
        if (items[i + (forward ? 1 : -1)]) {
          const item = items[i + (forward ? 1 : -1)];
          tabs.ariaFocusedItem = item;
          tabs.arrowScrollbox?.ensureElementIsVisible?.(item);
          return "tabs move";
        }
        if (forward && newTab?.checkVisibility()) {
          this.focusStop(win, newTab, false); // no toolbar stop
          return "tabs move";
        }
        return "tabs end";
      case "ArrowUp":
        return "tabs top";
      case "ArrowDown":
        return this.enterToolbar(win);
      case "Enter":
        if (current?.localName === "tab") {
          gBrowser.selectedTab = current;
          gBrowser.selectedBrowser.focus();
          return "select tab";
        }
        return null; // tab group labels, the new-tab button: Firefox's own
    }
    return null;
  },

  // Close the innermost open popup, or go back one subview in a panel. Returns what it did, or null.
  closeTopPopup(win) {
    const stack = this._popups.get(win) || [];
    while (stack.length) {
      const popup = stack[stack.length - 1];
      if (!popup.isConnected || (popup.state !== "open" && popup.state !== "showing")) {
        stack.pop();
        continue;
      }
      const multiView = popup.localName === "panel" && popup.querySelector("panelmultiview");
      if (multiView && typeof multiView.goBack === "function") {
        const subView = [...multiView.querySelectorAll("panelview[visible]")].some(v => !v.hasAttribute("mainview"));
        if (subView) {
          multiView.goBack();
          return "panel back";
        }
      }
      if (multiView) {
        lazy.PanelMultiView.hidePopup(popup);
      } else {
        popup.hidePopup(true); // like Escape: only this popup, a parent menu stays open
      }
      return `close ${popup.localName}`;
    }
    return null;
  },

  // Close a SubDialog: with its Cancel action if it is a <dialog> (prompts, Clear recent history: the caller gets
  // "cancel"), otherwise through its window, as Escape does outside the dialog (SubDialog._onKeyDown). Returns true if
  // there was one.
  closeSubDialog(dialog) {
    if (!dialog || dialog._isClosing) {
      return false;
    }
    const content = dialog._frame?.contentWindow;
    const element = content?.document?.querySelector("dialog");
    if (element && typeof element.cancelDialog === "function") {
      element.cancelDialog();
    } else if (content) {
      content.close();
    } else {
      dialog.close();
    }
    return true;
  },

  showExitHint(win) {
    const box = win.gNotificationBox;
    if (!box || box.getNotificationWithValue(EXIT_HINT_ID)) {
      return;
    }
    Promise.resolve(
      box.appendNotification(EXIT_HINT_ID, {
        label: "Press Back again to exit webfox",
        priority: box.PRIORITY_INFO_MEDIUM,
      })
    )
      .then(() => {
        win.setTimeout(() => {
          const n = box.getNotificationWithValue(EXIT_HINT_ID);
          if (n) {
            box.removeNotification(n);
          }
        }, EXIT_HINT_MS);
      })
      .catch(e => log(`exit hint: ${e}`));
  },

  quit() {
    Services.startup.quit(Ci.nsIAppStartup.eAttemptQuit);
  },
};
