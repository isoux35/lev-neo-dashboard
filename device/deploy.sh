#!/bin/sh
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LEV_HOST="${1:-root@100.80.8.18}"

sh -n "${SCRIPT_DIR}/lev-weather/net-keepalive.sh" "${SCRIPT_DIR}/lev-weather/weather-display.sh"

for f in net-keepalive.sh weather-display.sh; do
    ssh -o ConnectTimeout=8 "$LEV_HOST" "cat > /mnt/fat/lev-weather/${f}.new && mv /mnt/fat/lev-weather/${f}.new /mnt/fat/lev-weather/${f} && cp /mnt/fat/lev-weather/${f} /tmp/lev-weather/${f}.new && chmod +x /tmp/lev-weather/${f}.new && mv /tmp/lev-weather/${f}.new /tmp/lev-weather/${f}" < "${SCRIPT_DIR}/lev-weather/${f}"
done

ssh -o ConnectTimeout=8 "$LEV_HOST" '
if [ -f /tmp/net-keepalive.pid ]; then
    OLD_PID=$(cat /tmp/net-keepalive.pid 2>/dev/null)
else
    OLD_PID=$(ps | awk '\''$3=="/bin/sh" && $4=="/tmp/lev-weather/net-keepalive.sh" {print $1}'\'')
fi
[ -n "$OLD_PID" ] && kill "$OLD_PID" 2>/dev/null || true
sleep 1
setsid /tmp/lev-weather/net-keepalive.sh </dev/null >/tmp/net-keepalive.log 2>&1 &
touch /tmp/weather.relaunch /tmp/weather.exit
sleep 4
echo "net-keepalive.pid=$(cat /tmp/net-keepalive.pid 2>/dev/null || echo none)"
echo "weather-display.pid=$(cat /tmp/weather-display.pid 2>/dev/null || echo none)"
ps | awk '\''$0 ~ /net-keepalive|weather-display|lev-helper|wpa_supplicant|tailscaled|ebrmain|boordr/ && $0 !~ /tailscaled be-child|awk/ {print}'\''
'
