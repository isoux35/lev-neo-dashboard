# Lev Neo 4-Page E-Ink Dashboard

Turns a **Saraiva Lev Neo / Bookeen Cybook Muse** (`CYBME2F-SA`, Allwinner A13, Linux `3.0.8+`, `1024×758` E-Ink) into an always-on, touch- and button-navigable **4-page Weather, Calendar & Daily News display** with **live minute-by-minute partial clock updates**, an **interactive news article reader**, and **keep-awake Wi-Fi + Tailscale SSH** (`--tun=userspace-networking`)—while keeping the stock e-reader library and settings intact.

Built on [`estcarisimo/paperwhite-weather`](https://github.com/estcarisimo/paperwhite-weather) + Open-Meteo + iCalendar (ICS) + RSS.

## Pages

| Page 1 — Today Detailed Weather | Page 2 — Monthly Calendar & Events | Page 3 — 5-Day Forecast | Page 4 — Daily Briefing (News) |
|---|---|---|---|
| ![Page 1](docs/page1-today.png) | ![Page 2](docs/page2-calendar.png) | ![Page 3](docs/page3-forecast.png) | ![Page 4](docs/page4-news.png) |

## Controls
- **Power on / Reboot:** Auto-boots into Page 1 (shows cached `/mnt/fat/lev-weather/last.bmp` immediately while Wi-Fi + Tailscale connect).
- **Side buttons (`Next ▶` / `◀ Back`):** Flip between `Today` → `Calendar` → `5-Day Forecast` → `Daily Briefing (News)` (or turn pages inside an open news article). Auto-returns to Page 1 on the next scheduled refresh.
- **Touchscreen (`lev-helper`):**
  - **Top bar:** Tap the center page dots to jump directly to Pages 1–4, or tap the top-right to refresh.
  - **Bottom bar:** Tap left (previous page), center (next page), or right (refresh).
  - **Page 2 (Calendar):** Tap any date on the monthly grid to inspect events for that day.
  - **Page 4 (News Article Reader):** Tap any headline to open a paginated full-article view; tap left/right (or use side buttons) to turn pages, and tap the top bar (or press `◀ Back` on the first page) to return to the briefing list.
- **Live partial clock (Page 1):** Updates every minute via partial E-Ink GC16 framebuffer refresh (`lev-helper` + `clock-font.bin`) without a full-screen flash or server fetch.
- **Home button:** Exits weather mode and launches the stock book library (`ebrmain`) while keeping Wi-Fi + Tailscale running in the background.
- **`Weather Display` book in library:** Tapping it returns to Weather Display mode.
- **Power-aware refresh & frontlight:**
  - **Plugged in:** Refreshes every **15 min**, gentle frontlight between **8 PM–7 AM** (off during the day).
  - **On battery:** Refreshes every **30 min**, frontlight **off**.

## Setup Overview

### 1. Server (`server/`)
1. Clone [`estcarisimo/paperwhite-weather`](https://github.com/estcarisimo/paperwhite-weather) to `/opt/paperwhite-weather` and install into a Python 3.11+ venv (plus `icalendar` and `recurring-ical-events` for the Calendar page).
2. Copy `server/custom/pages.py`, `lev_daily.py`, and `lev_calm.py` into `src/paperwhite_weather/` and register the skins and routes in `service.py`:
   - `/dashboard/lev-neo-p{1,2,3,4}.{bmp,png}` (with `?tap_y=...&tap_col=...` on Page 2 for calendar day selection)
   - `/dashboard/lev-neo-news-item.bmp?idx=...&p=...` and `/dashboard/lev-neo-news-pages?idx=...` for the paginated news article reader.
3. Generate the LVF1 clock glyph pack (`clock-font.bin`) with `server/custom/gen_clock_font.py` for partial clock updates on the device.
4. Copy `server/config.example.yaml` → `config.yaml` and `server/.env.example` → `.env` (optionally set `CALENDAR_ICS_URL` and `DASHBOARD_GREETING_NAME`), then enable `server/paperwhite-weather.service`.

### 2. Device (`device/`)
1. **Enable built-in root ADB** (no firmware flashing): create an empty `adb_debug` file in the Lev Neo USB root, unplug, plug back in, tap **No** on the USB popup, then **Menu → Advanced → Open ADB**. Optionally symlink `/etc/init.d/S98adb.sh -> adb.sh`.
2. **Stage Tailscale (`v1.76.6` static ARMv7, Go 1.23)** in `/mnt/fat/tailscale/` (with `ca-certificates.crt` and `state/`), since Linux `3.0.8+` lacks `/dev/net/tun` and Go 1.24+ requires kernel ≥ 3.2.
3. **Build & stage `lev-helper` + clock font:**
   - Run `device/src/build-lev-helper.sh` (builds `device/src/lev-helper.c` as a static ARMv5TE musl binary via Docker) and copy `lev-helper` and `clock-font.bin` to `/mnt/fat/lev-weather/`.
4. **Install scripts & keep-awake:**
   - Copy `device/lev-weather/*.sh` to `/mnt/fat/lev-weather/` (and optionally `weather.conf` / `wifi.conf` from the `.example` files).
   - `touch /mnt/fat/lev-weather/autoboot` to boot straight into Weather Display.
   - Install `device/init.d/wlan` to `/etc/init.d/wlan` and `touch /mnt/fat/lev-weather/keep-wifi` to prevent suspend and Wi-Fi power-save sleep. `net-keepalive.sh` also handles `iwconfig wlan0 power off`, gateway ping & hard Wi-Fi reset, Tailscale health checks, periodic `rdate` clock sync, and log capping.
   - Install `device/init.d/S97lev-weather.sh` to `/etc/init.d/` (waits for `/mnt/fat` mount, starts `net-keepalive.sh` and `book-watcher.sh` via `setsid`).
   - `book-watcher.sh` automatically backs up `/mnt/fat/system/user/config.dat` to `/mnt/fat/lev-weather/config.dat.bak` and restores it if truncated on reboot, so language and reader settings persist.
   - Generate `Weather Display.epub` with `device/make_trigger_epub.py` and place it in `/mnt/fat/Digital Editions/`.
5. **Deploy updates:** Run `device/deploy.sh [user@host]` to syntax-check, upload, and restart `net-keepalive.sh` and `weather-display.sh` over SSH.

## Credits & References
- **Esteban Carisimo — [`estcarisimo/paperwhite-weather`](https://github.com/estcarisimo/paperwhite-weather)** (MIT License, 2026) — Core E-Ink weather dashboard engine, Open-Meteo provider, fonts, icons, sun arc, and HTTP service.
- **Bookeen / Saraiva Lev Neo community:**
  - [`br-lemes/lev-jailbreak`](https://github.com/br-lemes/lev-jailbreak) — Lev / Cybook Muse hardware & firmware research.
  - [`blog.soutade.fr`](https://blog.soutade.fr) & MobileRead contributors — Documenting the AWA13 / Boo Reader Linux stack and the built-in `adb_debug` root ADB trigger.
- **[Tailscale](https://github.com/tailscale/tailscale)** — Static ARMv7 userspace networking (`--tun=userspace-networking`) and Tailscale SSH for Linux `3.0.8+`.
- **[Open-Meteo](https://open-meteo.com/)**, **[Pillow](https://python-pillow.org/)**, **[icalendar](https://github.com/collective/icalendar)**, and **[recurring-ical-events](https://github.com/niccokunzmann/open-web-calendar-recurring-ical-events)** — Weather data, image rendering, and ICS calendar parsing.
