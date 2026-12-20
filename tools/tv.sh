#!/bin/sh
# Device helper for an unrooted webOS TV in developer mode (ssh alias in $FXW_TV_SSH, default "lgtv").
#   tools/tv.sh install <file.ipk>     copy + install via appInstallService (dev)
#   tools/tv.sh launch <app-id>        start the app
#   tools/tv.sh close <app-id>         stop the app
#   tools/tv.sh remove <app-id>        uninstall
#   tools/tv.sh log [file]             show a log file the app writes to /tmp (default /tmp/fxwebos.log)
#   tools/tv.sh mem                    memory overview of the TV
# Note: luna-send-pub watches stdin and exits on EOF, so stdin must stay open while waiting for replies.
set -eu
TV=${FXW_TV_SSH:-lgtv}
luna() { # luna <seconds> <uri> <json>
  ssh "$TV" "sleep $1 | luna-send-pub -i '$2' '$3'" 2>/dev/null
}
case "${1:-}" in
  install)
    f=$2; b=$(basename "$f")
    ssh "$TV" "cat > /media/developer/temp/$b" < "$f"
    luna 60 luna://com.webos.appInstallService/dev/install \
      "{\"id\":\"com.ares.defaultName\",\"ipkUrl\":\"/media/developer/temp/$b\",\"subscribe\":true}" \
      | grep -oE '"(state|errorText)":"[^"]*"' | awk '!s[$0]++' ;;
  launch) ssh "$TV" "sleep 5 | luna-send-pub -n 1 luna://com.webos.applicationManager/launch '{\"id\":\"$2\"}'" ;;
  close)  ssh "$TV" "sleep 5 | luna-send-pub -n 1 luna://com.webos.applicationManager/closeByAppId '{\"id\":\"$2\"}'" ;;
  remove)
    luna 30 luna://com.webos.appInstallService/dev/remove "{\"id\":\"$2\",\"subscribe\":true}" \
      | grep -oE '"(state|errorText)":"[^"]*"' | awk '!s[$0]++' ;;
  log) ssh "$TV" "cat ${2:-/tmp/fxwebos.log}" ;;
  mem) ssh "$TV" "grep -E 'MemTotal|MemAvailable|SwapTotal|SwapFree' /proc/meminfo" ;;
  *) sed -n '2,10p' "$0"; exit 1 ;;
esac
