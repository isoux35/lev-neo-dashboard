#!/bin/sh
[ -f /mnt/fat/lev-weather/weather.conf ] && . /mnt/fat/lev-weather/weather.conf
BASE_URL="${WEATHER_SERVER:-http://YOUR_SERVER_IP:8765}/dashboard/lev-neo-p"
BMP="/tmp/weather.bmp"
CACHE="/mnt/fat/lev-weather/last.bmp"
EXIT_FLAG="/tmp/weather.exit"
NEXT_FLAG="/tmp/weather.next"
PREV_FLAG="/tmp/weather.prev"
REFRESH_FLAG="/tmp/weather.refresh"
rm -f "$EXIT_FLAG" "$NEXT_FLAG" "$PREV_FLAG" "$REFRESH_FLAG"
touch /tmp/weather.active
PAGE=1

is_plugged() {
    [ "$(cat /sys/class/power_supply/usb/online 2>/dev/null)" = "1" ]
}

update_frontlight() {
    if is_plugged; then
        HR=$(TZ=EST5EDT,M3.2.0,M11.1.0 date +%H)
        case "$HR" in
            20|21|22|23|00|01|02|03|04|05|06)
                /bin/frontlight 225 >/dev/null 2>&1 ;;
            *)
                /bin/frontlight 255 >/dev/null 2>&1 ;;
        esac
    else
        /bin/frontlight 255 >/dev/null 2>&1
    fi
}

cleanup_and_exit() {
    kill "$BTN_PID" 2>/dev/null || true
    /bin/frontlight 255 >/dev/null 2>&1
    rm -f "$EXIT_FLAG" "$NEXT_FLAG" "$PREV_FLAG" "$REFRESH_FLAG" /tmp/weather.active
    pidof ebrmain >/dev/null 2>&1 || setsid /etc/init.d/ebrmain.sh start </dev/null >/dev/null 2>&1 &
    exit 0
}

fetch_and_show() {
    PG="${1:-1}"
    URL="${BASE_URL}${PG}.bmp"
    TRY=0
    while [ "$TRY" -lt 8 ]; do
        [ -f "$EXIT_FLAG" ] && cleanup_and_exit
        if http_proxy=http://127.0.0.1:1055 wget -q -T 15 -O "$BMP.new" "$URL"; then
            SZ=$(wc -c < "$BMP.new" 2>/dev/null || echo 0)
            if [ "$SZ" -gt 700000 ]; then
                mv "$BMP.new" "$BMP"
                [ "$PG" = "1" ] && cp "$BMP" "$CACHE" 2>/dev/null || true
                /bin/epd-display d "$BMP" >/dev/null 2>&1
                update_frontlight
                return 0
            fi
        fi
        rm -f "$BMP.new"
        TRY=$((TRY + 1))
        sleep 3
    done
    update_frontlight
}

button_listener() {
    while [ ! -f "$EXIT_FLAG" ]; do
        LINE=$(dd if=/dev/input/event0 bs=16 count=1 2>/dev/null | hexdump -v -e '8/2 "%04x " "\n"')
        [ -z "$LINE" ] && sleep 1 && continue
        set -- $LINE
        TYPE=$5
        CODE=$6
        VAL=$7
        if [ "$TYPE" = "0001" ] && [ "$VAL" = "0001" ]; then
            case "$CODE" in
                008b) touch "$EXIT_FLAG"; break ;;
                0197) touch "$NEXT_FLAG" ;;
                009e) touch "$PREV_FLAG" ;;
            esac
        fi
    done
}

button_listener </dev/null >/dev/null 2>&1 &
BTN_PID=$!

if [ -f "$CACHE" ]; then
    cp "$CACHE" "$BMP"
    /bin/epd-display d "$BMP" >/dev/null 2>&1
    update_frontlight
fi

W=0
while [ "$W" -lt 60 ] && [ ! -f /tmp/ts.up.done ]; do
    [ -f "$EXIT_FLAG" ] && cleanup_and_exit
    sleep 1
    W=$((W + 1))
done

fetch_and_show 1

while true; do
    if is_plugged; then
        INTERVAL=900
    else
        INTERVAL=1800
    fi
    T=0
    while [ "$T" -lt "$INTERVAL" ]; do
        [ -f "$EXIT_FLAG" ] && cleanup_and_exit
        if [ -f "$NEXT_FLAG" ]; then
            rm -f "$NEXT_FLAG"
            PAGE=$(( (PAGE % 4) + 1 ))
            fetch_and_show "$PAGE"
            T=0
            continue
        fi
        if [ -f "$PREV_FLAG" ]; then
            rm -f "$PREV_FLAG"
            PAGE=$(( ((PAGE + 2) % 4) + 1 ))
            fetch_and_show "$PAGE"
            T=0
            continue
        fi
        if [ -f "$REFRESH_FLAG" ]; then
            rm -f "$REFRESH_FLAG"
            fetch_and_show "$PAGE"
            T=0
            continue
        fi
        sleep 1
        T=$((T + 1))
    done
    PAGE=1
    fetch_and_show 1
done
