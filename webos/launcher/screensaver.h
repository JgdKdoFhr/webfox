/* SPDX-License-Identifier: MPL-2.0 */
#ifndef WEBFOX_SCREENSAVER_H
#define WEBFOX_SCREENSAVER_H
#include <sys/types.h>

/* Starts the process that answers LG's screen saver. `flag`: a file that exists while a video plays
 * (webos/chrome/WebfoxScreenSaver.sys.mjs). Returns its pid, or -1. It ends with this process. */
pid_t screensaver_start(const char *appid, const char *flag);

#endif
