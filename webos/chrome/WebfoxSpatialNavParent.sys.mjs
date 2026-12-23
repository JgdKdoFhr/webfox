/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// Parent side of WebfoxSpatialNavChild (#48): Up at the top of a page moves the focus to webfox's toolbar.

export class WebfoxSpatialNavParent extends JSWindowActorParent {
  receiveMessage(message) {
    if (message.name !== "WebfoxSpatialNav:ExitUp") {
      return;
    }
    const browser = this.browsingContext.top.embedderElement;
    const win = this.browsingContext.topChromeWindow;
    if (!win?.gBrowser || win.gBrowser.selectedBrowser !== browser) {
      return;
    }
    const { WebfoxRemote } = ChromeUtils.importESModule("resource://webfox/WebfoxRemote.sys.mjs");
    WebfoxRemote.enterToolbar(win);
  }
}
