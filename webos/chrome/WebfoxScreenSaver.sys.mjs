/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// No screen saver while a video plays (#50): this side tells the launcher whether one does, by a file that exists as
// long as it plays. The launcher answers the TV (webos/launcher/screensaver.c), which asks before its screen saver.
//
// "A video plays" is Firefox's own "video-playing" wake lock, the one that keeps screens on elsewhere: a video with
// sound or a live stream, playing, in a visible tab. Silent background videos don't count, and neither do a page's own
// requests to keep the screen on ("screen" wake lock): still pictures must not stay on an OLED screen.

const PREF = "webfox.screensaver.offDuringVideo";
const TOPIC = "video-playing";

export const WebfoxScreenSaver = {
  _file: null,
  _playing: false,

  init() {
    const path = Services.env.get("WEBFOX_VIDEO_FLAG"); // set by the launcher
    if (!path || this._file) {
      return;
    }
    this._file = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
    this._file.initWithPath(path);
    const power = Cc["@mozilla.org/power/powermanagerservice;1"].getService(Ci.nsIPowerManagerService);
    power.addWakeLockListener((topic, state) => {
      if (topic === TOPIC) {
        this._playing = state === "locked-foreground";
        this.update();
      }
    });
    Services.prefs.addObserver(PREF, () => this.update());
  },

  update() {
    const wanted = this._playing && Services.prefs.getBoolPref(PREF, true);
    try {
      if (wanted !== this._file.exists()) {
        if (wanted) {
          this._file.create(Ci.nsIFile.NORMAL_FILE_TYPE, 0o600);
        } else {
          this._file.remove(false);
        }
      }
    } catch (e) {
      dump(`[webfox-screensaver] ${this._file.path}: ${e}\n`);
    }
  },
};
