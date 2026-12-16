#!/bin/sh
echo $$ > /tmp/weather-display.pid
[ -f /mnt/fat/lev-weather/weather.conf ] && . /mnt/fat/lev-weather/weather.conf
SERVER_ROOT="${WEATHER_SERVER:-http://YOUR_SERVER_IP:8765}"
BASE_URL="${SERVER_ROOT}/dashboard/lev-neo-p"
BMP="/tmp/weather.bmp"
CACHE="/mnt/fat/lev-weather/last.bmp"
EXIT_FLAG="/tmp/weather.exit"
NEXT_FLAG="/tmp/weather.next"
PREV_FLAG="/tmp/weather.prev"
REFRESH_FLAG="/tmp/weather.refresh"
TAP_FILE="/tmp/weather.tap"
CLOCK_FONT="/mnt/fat/lev-weather/clock-font.bin"
HELPER="/tmp/lev-weather/lev-helper"
TOUCH_TRANSFORM="${TOUCH_TRANSFORM:-auto}"

rm -f "$EXIT_FLAG" "$NEXT_FLAG" "$PREV_FLAG" "$REFRESH_FLAG" "$TAP_FILE" /tmp/weather.tap.log
touch /tmp/weather.active

if [ -f /mnt/fat/lev-weather/lev-helper ]; then
    mkdir -p /tmp/lev-weather
    cp /mnt/fat/lev-weather/lev-helper "$HELPER"
    chmod +x "$HELPER"
fi

PAGE=1
ARTICLE_IDX=-1
ARTICLE_PAGE=0
ARTICLE_TOTAL=1
LAST_MIN=""
TOUCH_PID=""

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
    [ -n "$TOUCH_PID" ] && kill "$TOUCH_PID" 2>/dev/null || true
    for p in $(ps | grep -E "dd if[ =]/dev/input/event0" | grep -v grep | grep -v tailscaled | awk '{print $1}'); do
        kill "$p" 2>/dev/null || true
    done
    killall lev-helper 2>/dev/null || true
    /bin/frontlight 255 >/dev/null 2>&1
    rm -f "$EXIT_FLAG" "$NEXT_FLAG" "$PREV_FLAG" "$REFRESH_FLAG" "$TAP_FILE" /tmp/weather.active /tmp/weather-display.pid
    if [ ! -f /tmp/weather.relaunch ]; then
        pidof ebrmain >/dev/null 2>&1 || setsid /etc/init.d/ebrmain.sh start </dev/null >/dev/null 2>&1 &
    fi
    exit 0
}

fetch_url_and_show() {
    URL="$1"
    CACHE_P1="${2:-0}"
    TRY=0
    while [ "$TRY" -lt 8 ]; do
        [ -f "$EXIT_FLAG" ] && cleanup_and_exit
        if http_proxy=http://127.0.0.1:1055 wget -q -T 15 -O "$BMP.new" "$URL"; then
            SZ=$(wc -c < "$BMP.new" 2>/dev/null || echo 0)
            if [ "$SZ" -gt 700000 ]; then
                mv "$BMP.new" "$BMP"
                [ "$CACHE_P1" = "1" ] && cp "$BMP" "$CACHE" 2>/dev/null || true
                /bin/epd-display d "$BMP" >/dev/null 2>&1
                update_frontlight
                LAST_MIN=$(TZ=EST5EDT,M3.2.0,M11.1.0 date +%H%M)
                return 0
            fi
        fi
        rm -f "$BMP.new"
        TRY=$((TRY + 1))
        sleep 3
    done
    update_frontlight
    return 1
}

fetch_and_show() {
    PG="${1:-1}"
    QUERY="${2:-}"
    CACHE_P1=0
    [ "$PG" = "1" ] && [ -z "$QUERY" ] && CACHE_P1=1
    fetch_url_and_show "${BASE_URL}${PG}.bmp${QUERY}" "$CACHE_P1"
}

fetch_article() {
    IDX="${1:-0}"
    AP="${2:-0}"
    fetch_url_and_show "${SERVER_ROOT}/dashboard/lev-neo-news-item.bmp?idx=${IDX}&p=${AP}" 0
}

update_clock_partial() {
    [ "$PAGE" = "1" ] || return 0
    [ "$ARTICLE_IDX" = "-1" ] || return 0
    [ -x "$HELPER" ] && [ -f "$CLOCK_FONT" ] || return 0
    CUR_MIN=$(TZ=EST5EDT,M3.2.0,M11.1.0 date +%H%M)
    if [ "$CUR_MIN" != "$LAST_MIN" ]; then
        TSTR=$(TZ=EST5EDT,M3.2.0,M11.1.0 date '+%H:%M')
        "$HELPER" clock "$CLOCK_FONT" 560 76 440 86 "$TSTR" gc16 >/dev/null 2>&1
        LAST_MIN="$CUR_MIN"
    fi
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

touch_listener() {
    [ -x "$HELPER" ] || return 0
    "$HELPER" touch /dev/input/event2 "$TOUCH_TRANSFORM" 2>/dev/null | while read -r TX TY; do
        [ -f "$EXIT_FLAG" ] && break
        echo "$TX $TY" > "$TAP_FILE"
    done
}

button_listener </dev/null >/dev/null 2>&1 &
BTN_PID=$!

if [ -x "$HELPER" ]; then
    touch_listener </dev/null >/dev/null 2>&1 &
    TOUCH_PID=$!
fi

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
            if [ "$ARTICLE_IDX" -ge 0 ]; then
                if [ $((ARTICLE_PAGE + 1)) -lt "$ARTICLE_TOTAL" ]; then
                    ARTICLE_PAGE=$((ARTICLE_PAGE + 1))
                    fetch_article "$ARTICLE_IDX" "$ARTICLE_PAGE"
                fi
            else
                PAGE=$(( (PAGE % 4) + 1 ))
                fetch_and_show "$PAGE"
            fi
            T=0
            continue
        fi
        if [ -f "$PREV_FLAG" ]; then
            rm -f "$PREV_FLAG"
            if [ "$ARTICLE_IDX" -ge 0 ]; then
                if [ "$ARTICLE_PAGE" -gt 0 ]; then
                    ARTICLE_PAGE=$((ARTICLE_PAGE - 1))
                    fetch_article "$ARTICLE_IDX" "$ARTICLE_PAGE"
                else
                    ARTICLE_IDX=-1
                    fetch_and_show 4
                fi
            else
                PAGE=$(( ((PAGE + 2) % 4) + 1 ))
                fetch_and_show "$PAGE"
            fi
            T=0
            continue
        fi
        if [ -f "$REFRESH_FLAG" ]; then
            rm -f "$REFRESH_FLAG"
            if [ "$ARTICLE_IDX" -ge 0 ]; then
                fetch_article "$ARTICLE_IDX" "$ARTICLE_PAGE"
            else
                fetch_and_show "$PAGE"
            fi
            T=0
            continue
        fi
        if [ -f "$TAP_FILE" ]; then
            read -r TX TY < "$TAP_FILE" 2>/dev/null || true
            rm -f "$TAP_FILE"
            if [ -n "$TX" ] && [ -n "$TY" ]; then
                if [ "$ARTICLE_IDX" -ge 0 ]; then
                    if [ "$TY" -lt 72 ]; then
                        ARTICLE_IDX=-1
                        fetch_and_show 4
                    elif [ "$TX" -lt 420 ]; then
                        if [ "$ARTICLE_PAGE" -gt 0 ]; then
                            ARTICLE_PAGE=$((ARTICLE_PAGE - 1))
                            fetch_article "$ARTICLE_IDX" "$ARTICLE_PAGE"
                        else
                            ARTICLE_IDX=-1
                            fetch_and_show 4
                        fi
                    else
                        if [ $((ARTICLE_PAGE + 1)) -lt "$ARTICLE_TOTAL" ]; then
                            ARTICLE_PAGE=$((ARTICLE_PAGE + 1))
                            fetch_article "$ARTICLE_IDX" "$ARTICLE_PAGE"
                        fi
                    fi
                    T=0
                    continue
                fi

                if [ "$TY" -lt 68 ]; then
                    if [ "$TX" -ge 450 ] && [ "$TX" -le 575 ]; then
                        NEW_PG="$PAGE"
                        if [ "$TX" -le 490 ]; then
                            NEW_PG=1
                        elif [ "$TX" -le 512 ]; then
                            NEW_PG=2
                        elif [ "$TX" -le 535 ]; then
                            NEW_PG=3
                        else
                            NEW_PG=4
                        fi
                        if [ "$NEW_PG" != "$PAGE" ]; then
                            PAGE="$NEW_PG"
                            fetch_and_show "$PAGE"
                        fi
                    elif [ "$TX" -gt 760 ]; then
                        fetch_and_show "$PAGE"
                    fi
                    T=0
                    continue
                fi

                if [ "$TY" -gt 712 ]; then
                    if [ "$TX" -lt 340 ]; then
                        PAGE=$(( ((PAGE + 2) % 4) + 1 ))
                        fetch_and_show "$PAGE"
                    elif [ "$TX" -gt 680 ]; then
                        fetch_and_show "$PAGE"
                    else
                        PAGE=$(( (PAGE % 4) + 1 ))
                        fetch_and_show "$PAGE"
                    fi
                    T=0
                    continue
                fi

                if [ "$PAGE" = "4" ] && [ "$TY" -ge 120 ] && [ "$TY" -le 708 ]; then
                    IDX=$(( (TY - 126) / 116 ))
                    [ "$IDX" -lt 0 ] && IDX=0
                    [ "$IDX" -gt 4 ] && IDX=4
                    ARTICLE_IDX="$IDX"
                    ARTICLE_PAGE=0
                    NT=$(http_proxy=http://127.0.0.1:1055 wget -q -T 5 -O - "${SERVER_ROOT}/dashboard/lev-neo-news-pages?idx=${ARTICLE_IDX}" 2>/dev/null)
                    case "$NT" in
                        ''|*[!0-9]*) ARTICLE_TOTAL=1 ;;
                        *) [ "$NT" -gt 0 ] && ARTICLE_TOTAL="$NT" || ARTICLE_TOTAL=1 ;;
                    esac
                    fetch_article "$ARTICLE_IDX" 0
                    T=0
                    continue
                fi

                if [ "$PAGE" = "2" ] && [ "$TX" -ge 24 ] && [ "$TX" -le 374 ] && [ "$TY" -ge 160 ] && [ "$TY" -le 670 ]; then
                    COL=$(( (TX - 24) / 50 ))
                    [ "$COL" -lt 0 ] && COL=0
                    [ "$COL" -gt 6 ] && COL=6
                    fetch_and_show 2 "?tap_y=${TY}&tap_col=${COL}"
                    T=0
                    continue
                fi
            fi
        fi

        update_clock_partial
        sleep 1
        T=$((T + 1))
    done
    ARTICLE_IDX=-1
    PAGE=1
    fetch_and_show 1
done
