#!/bin/sh
CFG="/mnt/fat/system/user/config.dat"
PREV="/tmp/config.dat.prev"
BAK="/mnt/fat/lev-weather/config.dat.bak"
RELAUNCH="/tmp/weather.relaunch"

has_weather_cfg() {
    [ -f "$CFG" ] && tr -d "\000" < "$CFG" | grep -q "Weather Display" 2>/dev/null
}

cfg_size() {
    wc -c < "$1" 2>/dev/null || echo 0
}

backup_cfg() {
    if [ -f "$CFG" ] && [ "$(cfg_size "$CFG")" -gt 100 ] && ! has_weather_cfg; then
        cp "$CFG" "$PREV"
        if [ ! -f "$BAK" ] || ! cmp -s "$CFG" "$BAK" >/dev/null 2>&1; then
            cp "$CFG" "$BAK"
            sync
        fi
    fi
}

run_weather() {
    while true; do
        rm -f "$RELAUNCH"
        /tmp/lev-weather/weather-display.sh
        [ -f "$RELAUNCH" ] || break
    done
}

if [ ! -f "$CFG" ] || [ "$(cfg_size "$CFG")" -le 100 ]; then
    if [ -f "$BAK" ] && [ "$(cfg_size "$BAK")" -gt 100 ]; then
        cp "$BAK" "$CFG"
        sync
    fi
fi

backup_cfg

if [ -f /mnt/fat/lev-weather/autoboot ] && [ ! -f /tmp/autoboot.done ]; then
    touch /tmp/autoboot.done
    sleep 3
    killall boordr ebrmain >/dev/null 2>&1
    w=0
    while [ "$w" -lt 3 ] && pidof boordr >/dev/null 2>&1; do
        sleep 1
        w=$((w + 1))
    done
    /etc/init.d/ebrmain.sh stop >/dev/null 2>&1
    run_weather
    sleep 2
    pidof ebrmain >/dev/null 2>&1 || setsid /etc/init.d/ebrmain.sh start </dev/null >/dev/null 2>&1 &
    sleep 3
fi

while true; do
    BPID=$(pidof boordr 2>/dev/null)
    if [ -n "$BPID" ]; then
        TRIGGER=0
        if ls -l /proc/"$BPID"/fd 2>/dev/null | grep -q "Weather Display"; then
            TRIGGER=1
        elif has_weather_cfg && [ -f "$PREV" ]; then
            TRIGGER=1
        fi
        if [ "$TRIGGER" = "1" ]; then
            killall boordr ebrmain >/dev/null 2>&1
            w=0
            while [ "$w" -lt 3 ] && pidof boordr >/dev/null 2>&1; do
                sleep 1
                w=$((w + 1))
            done
            /etc/init.d/ebrmain.sh stop >/dev/null 2>&1
            sleep 1
            if has_weather_cfg && [ -f "$PREV" ]; then
                cp "$PREV" "$CFG"
                sync
            fi
            run_weather
            sleep 2
            pidof ebrmain >/dev/null 2>&1 || setsid /etc/init.d/ebrmain.sh start </dev/null >/dev/null 2>&1 &
            sleep 3
        else
            backup_cfg
        fi
    fi
    sleep 2
done
