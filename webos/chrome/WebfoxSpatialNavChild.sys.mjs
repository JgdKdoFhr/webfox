/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Arrow keys on web pages (#48): move the focus to the nearest link, button or field in that direction, as TV apps
// do. Registered by WebfoxRemote.sys.mjs for top-level web pages, runs in the content process.
//
// - Pages first: the listener is in the system group, after the page's own handlers; a page that uses an arrow key
//   itself (players, games, menus) calls preventDefault, and webfox leaves the key alone.
// - Nothing visible in that direction: the key does what it did before, the page scrolls. Up at the very top (nothing
//   above, nothing left to scroll up) goes to webfox's toolbar (WebfoxRemote.sys.mjs, through the parent actor).
// - Text fields keep Left/Right while the caret can still move, text areas also Up/Down inside the text, rich
//   editors (contenteditable) and sliders keep their keys. Moving onto a field does not open LG's keyboard
//   (Firefox patch 0016, widget.gtk.on-screen-keyboard.user-request-only): OK or a click does.
// - OK (Enter) on a focused element that Enter does not activate by itself (role="button" and the like) clicks it.
// - The focus frame is in webfox-ui.css (:focus-visible on web pages).
// Not yet: elements inside shadow DOM and frames.
// webfox.remote.arrowNavigation = false switches it off. It also stays out of TV pages (WebfoxTvMode.sys.mjs, #49),
// which have their own; Back comes to them from here.

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});
ChromeUtils.defineLazyGetter(lazy, "enabled", () => {
  const read = () => Services.prefs.getBoolPref("webfox.remote.arrowNavigation", true);
  const state = { value: read() };
  Services.prefs.addObserver("webfox.remote.arrowNavigation", () => (state.value = read()));
  return state;
});

const DIRECTIONS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };

// what can take the focus: natively interactive elements, and others the page made focusable
const NATIVE = "a[href], area[href], button, input:not([type=hidden]), select, textarea, summary";
const ROLES = ["button", "link", "menuitem", "tab", "option", "checkbox", "radio", "switch", "treeitem"];
const CANDIDATES = `${NATIVE}, [tabindex], ${ROLES.map(r => `[role="${r}"]`).join(", ")}`;
// elements Enter activates by itself
const ENTER_NATIVE = "a[href], area[href], button, input, select, textarea, summary";

const TEXT_INPUTS = new Set(["", "text", "search", "email", "url", "tel", "password", "number"]);

// a candidate may overlap the current element by this share of the smaller height (width) and still count as
// below (beside) it: rows of links with slightly different heights
const OVERLAP = 0.3;

// Back on LG's remote, as webOS sends it to web apps
const LG_BACK_KEYCODE = 461;
// a page that uses Back has moved its focus or its address after this time
const BACK_REACTION_MS = 700;

export class WebfoxSpatialNavChild extends JSWindowActorChild {
  // TV mode: give Back to the page. Resolves to true if the page did something with it.
  async receiveMessage(message) {
    if (message.name !== "WebfoxSpatialNav:TvBack") {
      return undefined;
    }
    const win = this.contentWindow;
    const doc = this.document;
    const before = [win.location.href, doc.activeElement];
    const init = { key: "GoBack", keyCode: LG_BACK_KEYCODE, which: LG_BACK_KEYCODE, bubbles: true, cancelable: true };
    for (const type of ["keydown", "keyup"]) {
      (doc.activeElement || doc.body || doc).dispatchEvent(new win.KeyboardEvent(type, init));
    }
    const changed = () => win.location.href !== before[0] || doc.activeElement !== before[1];
    for (let waited = 0; waited < BACK_REACTION_MS && !changed(); waited += 100) {
      await new Promise(resolve => lazy.setTimeout(resolve, 100));
    }
    return changed();
  }

  isTvPage() {
    const tv = Services.prefs.getStringPref("webfox.tv.userAgent", "");
    return !!tv && this.browsingContext.top.customUserAgent === tv;
  }

  handleEvent(event) {
    if (event.type !== "keydown" || event.defaultPrevented || !lazy.enabled.value) {
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.isComposing) {
      return;
    }
    if (this.isTvPage()) {
      return;
    }
    if (event.key === "Enter") {
      this.activate(event);
      return;
    }
    const direction = DIRECTIONS[event.key];
    if (!direction) {
      return;
    }
    const current = this.focusedElement();
    if (current && this.keepsKey(current, direction)) {
      return;
    }
    const next = this.findNext(current, direction);
    if (!next) {
      if (direction === "up" && !this.canScrollUp(current)) {
        event.preventDefault();
        this.sendAsyncMessage("WebfoxSpatialNav:ExitUp");
      }
      return; // otherwise the page scrolls as before
    }
    event.preventDefault();
    next.focus({ focusVisible: true, preventScroll: true });
    next.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  // Up would still scroll something: the page, or a scrolled box around the focused element (or the viewport centre)
  canScrollUp(current) {
    const win = this.contentWindow;
    let el = current || this.document.elementFromPoint(win.innerWidth / 2, win.innerHeight / 2);
    for (; el && el !== this.document.documentElement; el = el.parentElement) {
      if (el.scrollTop > 0 && /auto|scroll/.test(win.getComputedStyle(el).overflowY)) {
        return true;
      }
    }
    return (this.document.scrollingElement?.scrollTop || 0) > 0;
  }

  focusedElement() {
    let el = this.document.activeElement;
    while (el?.shadowRoot?.activeElement) {
      el = el.shadowRoot.activeElement;
    }
    return el && el !== this.document.body && el !== this.document.documentElement ? el : null;
  }

  // OK on an element that Enter does not activate by itself, but a click does
  activate(event) {
    const el = this.focusedElement();
    if (!el || event.target !== el || el.matches(ENTER_NATIVE) || el.isContentEditable) {
      return;
    }
    if (!ROLES.includes(el.getAttribute("role")) && !el.hasAttribute("onclick")) {
      return;
    }
    event.preventDefault();
    el.click();
  }

  // the focused element needs this arrow key itself
  keepsKey(el, direction) {
    if (el.isContentEditable) {
      return true;
    }
    const horizontal = direction === "left" || direction === "right";
    const tag = el.localName;
    if (tag === "input") {
      const type = (el.getAttribute("type") || "").toLowerCase();
      if (type === "range") {
        return horizontal;
      }
      if (!TEXT_INPUTS.has(type) || !horizontal) {
        return false;
      }
      return this.caretCanMove(el, direction);
    }
    if (tag === "textarea") {
      if (horizontal) {
        return this.caretCanMove(el, direction);
      }
      const { selectionStart: start, selectionEnd: end, value } = el;
      return direction === "up" ? value.lastIndexOf("\n", start - 1) >= 0 : value.indexOf("\n", end) >= 0;
    }
    return false;
  }

  caretCanMove(el, direction) {
    let start, end;
    try {
      ({ selectionStart: start, selectionEnd: end } = el);
    } catch (e) {
      return false; // number fields have no selection
    }
    if (start == null) {
      return false;
    }
    if (start !== end) {
      return true; // collapse the selection first
    }
    return direction === "left" ? start > 0 : end < el.value.length;
  }

  candidates() {
    const out = [];
    const focus = Services.focus;
    for (const el of this.document.querySelectorAll(CANDIDATES)) {
      if (el.disabled || el.localName === "iframe") {
        continue;
      }
      // containers made focusable only for scripts (tabindex="-1") are no stops, links and buttons are
      if (el.tabIndex < 0 && !el.matches(NATIVE)) {
        continue;
      }
      if (!focus.elementIsFocusable(el, 0)) {
        continue;
      }
      out.push(el);
    }
    return out;
  }

  // the nearest visible candidate in `direction` from `current` (or from the viewport edge without one)
  findNext(current, direction) {
    const win = this.contentWindow;
    const vw = win.innerWidth;
    const vh = win.innerHeight;
    const visible = r => r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw;

    let from = current?.getBoundingClientRect();
    if (!from || !visible(from)) {
      current = from = null;
    }

    let best = null;
    let bestScore = Infinity;
    for (const el of this.candidates()) {
      if (el === current || (current && (el.contains(current) || current.contains(el)))) {
        continue;
      }
      const r = el.getBoundingClientRect();
      if (!visible(r) || !el.checkVisibility({ checkVisibilityCSS: true })) {
        continue;
      }
      // nothing focused (or scrolled out of view): reading order, Down and Right start at the top left, Up and Left
      // at the bottom right (rows of 8 px)
      const score = from
        ? this.score(from, r, direction)
        : (direction === "down" || direction === "right" ? 1 : -1) * (Math.round(r.top / 8) * 1e5 + r.left);
      if (score < bestScore) {
        bestScore = score;
        best = el;
      }
    }
    return best;
  }

  // distance of `r` from `from` in `direction`, Infinity if it is not in that direction
  score(from, r, direction) {
    let gap, across, offset;
    if (direction === "up" || direction === "down") {
      const overlap = OVERLAP * Math.min(from.height, r.height);
      if (direction === "down" ? r.top < from.bottom - overlap : r.bottom > from.top + overlap) {
        return Infinity;
      }
      gap = direction === "down" ? Math.max(0, r.top - from.bottom) : Math.max(0, from.top - r.bottom);
      across = Math.max(0, Math.max(r.left, from.left) - Math.min(r.right, from.right));
      offset = Math.abs(r.left + r.width / 2 - (from.left + from.width / 2));
    } else {
      const overlap = OVERLAP * Math.min(from.width, r.width);
      if (direction === "right" ? r.left < from.right - overlap : r.right > from.left + overlap) {
        return Infinity;
      }
      gap = direction === "right" ? Math.max(0, r.left - from.right) : Math.max(0, from.left - r.right);
      across = Math.max(0, Math.max(r.top, from.top) - Math.min(r.bottom, from.bottom));
      offset = Math.abs(r.top + r.height / 2 - (from.top + from.height / 2));
    }
    // as in the CSS spatial navigation draft (css-nav-1, "find the shortest distance"): the straight distance between
    // the nearest edges, plus the distance in the direction, plus the sideways distance weighted 30 for Left/Right
    // (stay in the row) and 2 for Up/Down (columns are often not aligned); the centre offset only breaks ties
    const weight = direction === "left" || direction === "right" ? 30 : 2;
    return Math.hypot(gap, across) + gap + weight * across + 0.05 * offset;
  }
}
