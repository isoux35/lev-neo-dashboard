#!/bin/sh
(
    i=0
    while [ $i -lt 30 ] && [ ! -f /mnt/fat/lev-weather/net-keepalive.sh ]; do
        sleep 2
        i=$((i + 1))
    done
    [ -f /mnt/fat/lev-weather/net-keepalive.sh ] || exit 0
    mkdir -p /tmp/lev-weather
    cp /mnt/fat/lev-weather/*.sh /tmp/lev-weather/
    chmod +x /tmp/lev-weather/*.sh
    setsid /tmp/lev-weather/net-keepalive.sh </dev/null >/tmp/net-keepalive.log 2>&1 &
    setsid /tmp/lev-weather/book-watcher.sh </dev/null >/tmp/book-watcher.log 2>&1 &
) </dev/null >/dev/null 2>&1 &
