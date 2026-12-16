#!/bin/sh
echo $$ > /tmp/net-keepalive.pid

build_wpa_conf() {
    cat > /tmp/wpa_keepalive.conf << WEOF
ctrl_interface=/var/run/wpa_supplicant_weather
update_config=0
WEOF
    if [ -f /mnt/fat/wifi.conf ]; then
        SSID_USER=$(grep "^SSID=" /mnt/fat/wifi.conf | head -n1 | cut -d= -f2-)
        PSK_USER=$(grep "^PSK=" /mnt/fat/wifi.conf | head -n1 | cut -d= -f2-)
        if [ -n "$SSID_USER" ]; then
            cat >> /tmp/wpa_keepalive.conf << WEOF
network={
    ssid="$SSID_USER"
    psk="$PSK_USER"
    priority=100
}
WEOF
        fi
    fi
    if [ -f /priv/private/wconf/aplists.xml ]; then
        awk -F"CDATA\\[|\\]\\]>" '
        {
            for (i=1; i<=NF; i++) {
                if ($i ~ /<ssid>/) ssid=$(i+1)
                if ($i ~ /<key>/) {
                    psk=$(i+1)
                    if (ssid != "" && psk != "") {
                        printf "network={\n    ssid=\"%s\"\n    psk=\"%s\"\n}\n", ssid, psk
                        ssid=""; psk=""
                    }
                }
            }
        }' /priv/private/wconf/aplists.xml >> /tmp/wpa_keepalive.conf
    fi
}

wifi_is_up() {
    INFO=$(ifconfig wlan0 2>/dev/null) || return 1
    echo "$INFO" | grep -q "UP " || return 1
    echo "$INFO" | grep -q "inet addr:" || return 1
    IW=$(iwconfig wlan0 2>/dev/null) || return 1
    echo "$IW" | grep -qE "Not-Associated|Access Point: 00:00:00:00:00:00" && return 1
    return 0
}

gw_reachable() {
    GW=$(route -n 2>/dev/null | awk '$1=="0.0.0.0"{print $2; exit}')
    [ -n "$GW" ] && ping -c 1 -W 3 "$GW" >/dev/null 2>&1
}

ensure_weather_wifi() {
    /etc/init.d/wlan resume >/dev/null 2>&1 || true
    if ! ifconfig wlan0 >/dev/null 2>&1; then
        /etc/init.d/wlan start >/dev/null 2>&1
        sleep 2
    fi
    if ! ifconfig wlan0 2>/dev/null | grep -q "UP "; then
        ifconfig wlan0 up >/dev/null 2>&1
        sleep 1
    fi
    if ! wifi_is_up; then
        for p in $(ps | grep -E "wpa_keepalive.conf|wpa_supplicant-global|wpa_supplicant.*wlan0" | grep -v grep | grep -v tailscaled | awk '{print $1}'); do
            kill "$p" 2>/dev/null || true
        done
        sleep 1
        build_wpa_conf
        wpa_supplicant -B -i wlan0 -c /tmp/wpa_keepalive.conf >/dev/null 2>&1
        sleep 5
        udhcpc -i wlan0 -t 5 -T 3 -n -q >/dev/null 2>&1
    fi
    iwconfig wlan0 power off >/dev/null 2>&1 || true
}

hard_reset_wifi() {
    for p in $(ps | grep -E "wpa_keepalive\.conf|wpa_supplicant-global|wpa_supplicant.*wlan0" | grep -v grep | grep -v tailscaled | awk '{print $1}'); do
        kill "$p" 2>/dev/null || true
    done
    ifconfig wlan0 down >/dev/null 2>&1 || true
    /etc/init.d/wlan resume >/dev/null 2>&1 || true
    FORCE_WLAN_STOP=1 /etc/init.d/wlan restart >/dev/null 2>&1 || true
    sleep 2
    ensure_weather_wifi
    rm -f /tmp/ts.up.done
}

cap_logs() {
    for f in /tmp/tailscaled.log /tmp/net-keepalive.log; do
        if [ -f "$f" ]; then
            SZ=$(wc -c < "$f" 2>/dev/null || echo 0)
            [ -n "$SZ" ] && [ "$SZ" -gt 524288 ] && : > "$f"
        fi
    done
}

sync_clock() {
    YR=$(date -u +%Y)
    if [ "$YR" -lt 2025 ] || [ "$CLOCK_TICK" -ge 2160 ]; then
        rdate -s time.nist.gov >/dev/null 2>&1 || rdate -s time-a-g.nist.gov >/dev/null 2>&1
        CLOCK_TICK=0
    fi
}

ensure_tailscale() {
    if [ ! -x /tmp/ts/tailscaled ]; then
        mkdir -p /tmp/ts
        cp /mnt/fat/tailscale/tailscaled /tmp/ts/tailscaled
        cp /mnt/fat/tailscale/tailscale /tmp/ts/tailscale
        chmod +x /tmp/ts/tailscaled /tmp/ts/tailscale
    fi
    if ! pidof tailscaled >/dev/null 2>&1; then
        rm -f /tmp/tailscaled.sock /tmp/ts.up.done
        setsid env SSL_CERT_FILE=/mnt/fat/tailscale/ca-certificates.crt /tmp/ts/tailscaled \
            --tun=userspace-networking \
            --statedir=/mnt/fat/tailscale/state \
            --socket=/tmp/tailscaled.sock \
            --outbound-http-proxy-listen=127.0.0.1:1055 \
            </dev/null >/tmp/tailscaled.log 2>&1 &
        w=0
        while [ $w -lt 10 ] && [ ! -S /tmp/tailscaled.sock ]; do
            sleep 1
            w=$((w + 1))
        done
    fi
    if [ -S /tmp/tailscaled.sock ] && [ "$TS_CHECK_TICK" -ge 6 ] && [ -f /tmp/ts.up.done ]; then
        TS_CHECK_TICK=0
        cap_logs
        if ! /tmp/ts/tailscale --socket=/tmp/tailscaled.sock status --peers=false >/dev/null 2>&1; then
            rm -f /tmp/ts.up.done
        fi
    fi
    if [ -S /tmp/tailscaled.sock ] && [ ! -f /tmp/ts.up.done ]; then
        if SSL_CERT_FILE=/mnt/fat/tailscale/ca-certificates.crt /tmp/ts/tailscale \
            --socket=/tmp/tailscaled.sock up --hostname=lev-neo --ssh --timeout=15s >/dev/null 2>&1; then
            SSL_CERT_FILE=/mnt/fat/tailscale/ca-certificates.crt /tmp/ts/tailscale \
                --socket=/tmp/tailscaled.sock set --ssh >/dev/null 2>&1 || true
            touch /tmp/ts.up.done
        fi
    fi
}

keep_awake() {
    if [ -f /mnt/fat/lev-weather/keep-wifi ]; then
        mount | grep -q " /sys/power/state " || mount --bind /dev/null /sys/power/state >/dev/null 2>&1 || true
    fi
}

WIFI_DOWN_TICKS=0
TS_CHECK_TICK=0
PING_TICK=0
PING_FAILS=0
CLOCK_TICK=0

keep_awake

while true; do
    keep_awake
    if wifi_is_up; then
        WIFI_DOWN_TICKS=0
        iwconfig wlan0 power off >/dev/null 2>&1 || true
        TS_CHECK_TICK=$((TS_CHECK_TICK + 1))
        CLOCK_TICK=$((CLOCK_TICK + 1))
        PING_TICK=$((PING_TICK + 1))
        if [ "$PING_TICK" -ge 3 ]; then
            PING_TICK=0
            if gw_reachable; then
                PING_FAILS=0
            else
                PING_FAILS=$((PING_FAILS + 1))
                if [ "$PING_FAILS" -ge 3 ]; then
                    echo "$(date) wifi hard reset" >> /tmp/net-keepalive.log
                    hard_reset_wifi
                    PING_FAILS=0
                fi
            fi
        fi
        sync_clock
        ensure_tailscale
    else
        WIFI_DOWN_TICKS=$((WIFI_DOWN_TICKS + 1))
        if ! ps | grep "wpa_supplicant-global" | grep -v grep >/dev/null 2>&1 || [ "$WIFI_DOWN_TICKS" -ge 2 ]; then
            ensure_weather_wifi
            wifi_is_up && WIFI_DOWN_TICKS=0
        fi
    fi
    sleep 10
done
