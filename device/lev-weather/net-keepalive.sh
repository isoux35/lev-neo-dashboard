#!/bin/sh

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

ensure_weather_wifi() {
    if ! ifconfig wlan0 >/dev/null 2>&1; then
        /etc/init.d/wlan start >/dev/null 2>&1
        sleep 2
    fi
    if ! ifconfig wlan0 2>/dev/null | grep -q "UP "; then
        ifconfig wlan0 up >/dev/null 2>&1
        sleep 1
    fi
    if ! wifi_is_up; then
        for p in $(ps | grep wpa_keepalive.conf | grep -v grep | awk '{print $1}'); do
            kill "$p" 2>/dev/null || true
        done
        sleep 1
        build_wpa_conf
        wpa_supplicant -B -i wlan0 -c /tmp/wpa_keepalive.conf >/dev/null 2>&1
        sleep 5
        udhcpc -i wlan0 -t 5 -T 3 -n -q >/dev/null 2>&1
    fi
}

sync_clock() {
    YR=$(date -u +%Y)
    if [ "$YR" -lt 2025 ]; then
        rdate -s time.nist.gov >/dev/null 2>&1 || rdate -s time-a-g.nist.gov >/dev/null 2>&1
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
        SSL_CERT_FILE=/mnt/fat/tailscale/ca-certificates.crt /tmp/ts/tailscaled \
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
    if [ -S /tmp/tailscaled.sock ] && [ ! -f /tmp/ts.up.done ]; then
        if SSL_CERT_FILE=/mnt/fat/tailscale/ca-certificates.crt /tmp/ts/tailscale \
            --socket=/tmp/tailscaled.sock up --hostname=lev-neo --ssh --timeout=15s >/dev/null 2>&1; then
            SSL_CERT_FILE=/mnt/fat/tailscale/ca-certificates.crt /tmp/ts/tailscale \
                --socket=/tmp/tailscaled.sock set --ssh >/dev/null 2>&1 || true
            touch /tmp/ts.up.done
        fi
    fi
}

while true; do
    if ! wifi_is_up && ! ps | grep "wpa_supplicant-global" | grep -v grep >/dev/null 2>&1; then
        ensure_weather_wifi
    fi
    if wifi_is_up; then
        sync_clock
        ensure_tailscale
    fi
    sleep 10
done
