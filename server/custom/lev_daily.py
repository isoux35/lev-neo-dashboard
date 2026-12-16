"""Custom daily-practical weather dashboard skin for the Lev Neo."""

from __future__ import annotations

import os
from datetime import datetime
from typing import ClassVar

from PIL import Image, ImageDraw

from paperwhite_weather.config import Settings
from paperwhite_weather.fonts import load_font
from paperwhite_weather.icons import draw_drop, draw_icon, draw_sun, draw_wind
from paperwhite_weather.models import Condition, HourlyForecast, WeatherSnapshot
from paperwhite_weather.skins.base import (
    BLACK,
    CONDITION_LABELS,
    DARK_GRAY,
    LIGHT_GRAY,
    PALE_GRAY,
    WHITE,
    Skin,
    fit_font,
    format_clock,
    format_temperature,
)


def _is_night(moment: datetime, snapshot: WeatherSnapshot) -> bool:
    if snapshot.sun is None:
        return moment.hour < 6 or moment.hour >= 20
    return moment < snapshot.sun.sunrise or moment > snapshot.sun.sunset


def _greeting(hour: int) -> str:
    if 5 <= hour < 12:
        base = "Good morning"
    elif 12 <= hour < 17:
        base = "Good afternoon"
    else:
        base = "Good evening"
    name = os.environ.get("DASHBOARD_GREETING_NAME", "").strip()
    return f"{base}, {name}" if name else base


def _wardrobe_tip(snapshot: WeatherSnapshot, settings: Settings) -> str:
    cur = snapshot.current
    feels = cur.feels_like if cur.feels_like is not None else cur.temperature
    feels_c = (feels - 32.0) * 5.0 / 9.0 if settings.units.temperature == "fahrenheit" else feels

    if feels_c <= -10:
        base = "Heavy parka, gloves & hat"
    elif feels_c <= 0:
        base = "Winter coat, scarf & gloves"
    elif feels_c <= 8:
        base = "Warm coat & cozy layers"
    elif feels_c <= 15:
        base = "Light jacket or sweater"
    elif feels_c <= 22:
        base = "Light layers, comfy outside"
    else:
        base = "Light breathable clothes"

    extras: list[str] = []
    rain_prob = cur.precipitation_probability or 0.0
    if snapshot.daily:
        rain_prob = max(rain_prob, snapshot.daily[0].precipitation_probability or 0.0)

    if cur.condition == Condition.SNOW or (
        snapshot.daily and snapshot.daily[0].condition == Condition.SNOW and rain_prob >= 30
    ):
        extras.append("Watch for snow")
    elif cur.condition in (Condition.RAIN, Condition.DRIZZLE, Condition.THUNDERSTORM) or rain_prob >= 40:
        extras.append("Bring umbrella")

    wind = cur.wind_speed or 0.0
    wind_kmh = wind * 1.60934 if settings.units.wind == "mph" else (wind * 3.6 if settings.units.wind == "ms" else wind)
    if wind_kmh >= 30:
        extras.append("Gusty wind")

    return base if not extras else f"{base} · {extras[0]}"


def _next_slots(snapshot: WeatherSnapshot, now: datetime, count: int = 5) -> list[HourlyForecast]:
    future = [h for h in snapshot.hourly if h.time >= now.replace(minute=0, second=0, microsecond=0)]
    if not future:
        future = list(snapshot.hourly)
    step3 = future[::3]
    if len(step3) >= count:
        return step3[:count]
    step2 = future[::2]
    if len(step2) >= count:
        return step2[:count]
    return future[:count]


class LevDailySkin:
    """Practical daily weather dashboard (large-type 1024x758 landscape)."""

    name: ClassVar[str] = "lev-daily"

    def compose(
        self,
        snapshot: WeatherSnapshot,
        settings: Settings,
        now: datetime,
        size: tuple[int, int],
    ) -> Image.Image:
        w, h = size
        canvas = Image.new("L", (w, h), WHITE)
        cw, ch = 1024, 758
        work = canvas if (w, h) == (cw, ch) else Image.new("L", (cw, ch), WHITE)
        draw = ImageDraw.Draw(work)

        cur = snapshot.current
        today = snapshot.daily[0] if snapshot.daily else None

        # --- HEADER (y: 0..84) ---
        f_greet = load_font("serif-display", 38)
        f_sub = load_font("medium", 20)
        f_clock = load_font("display", 54)

        draw.text((24, 6), _greeting(now.hour), fill=BLACK, font=f_greet)
        sub_text = f"{now:%A, %b %-d}  ·  {settings.location.name}"
        draw.text((24, 52), sub_text, fill=50, font=f_sub)

        clock_str = format_clock(now, settings.display.time_format)
        cb = draw.textbbox((0, 0), clock_str, font=f_clock)
        draw.text((cw - 24 - (cb[2] - cb[0]), 12), clock_str, fill=BLACK, font=f_clock)
        draw.line([(24, 84), (cw - 24, 84)], fill=BLACK, width=2)

        # --- VERTICAL DIVIDER ---
        draw.line([(458, 96), (458, 466)], fill=LIGHT_GRAY, width=2)

        # --- LEFT HERO COLUMN (x: 24..446, y: 94..468) ---
        draw_icon(draw, cur.condition, (24, 98, 136, 210), night=_is_night(now, snapshot))

        f_temp = load_font("display", 104)
        temp_str = format_temperature(cur.temperature)
        draw.text((152, 82), temp_str, fill=BLACK, font=f_temp)

        f_cond = load_font("bold", 28)
        draw.text((154, 196), CONDITION_LABELS.get(cur.condition, "—"), fill=40, font=f_cond)

        # Feels like + High/Low
        f_meta = load_font("bold", 21)
        parts: list[str] = []
        if cur.feels_like is not None:
            parts.append(f"Feels {format_temperature(cur.feels_like)}")
        if today is not None:
            parts.append(f"H {format_temperature(today.temperature_high)} / L {format_temperature(today.temperature_low)}")
        draw.text((24, 240), "   ·   ".join(parts), fill=40, font=f_meta)

        # Smart tip card (y: 278..358)
        tip_box = (24, 278, 444, 358)
        draw.rounded_rectangle(tip_box, radius=10, fill=242, outline=BLACK, width=2)
        f_tip_lbl = load_font("bold", 15)
        draw.text((38, 288), "TODAY\u2019S TIP", fill=50, font=f_tip_lbl)
        tip = _wardrobe_tip(snapshot, settings)
        f_tip = fit_font(draw, tip, "bold", 20, 392, min_size=14)
        draw.text((38, 314), tip, fill=BLACK, font=f_tip)

        # 2x2 Large Stats (y: 372..464)
        f_stat_lbl = load_font("medium", 16)
        f_stat_val = load_font("bold", 24)

        wind_unit = "km/h" if settings.units.wind == "kmh" else settings.units.wind
        wind_val = f"{round(cur.wind_speed)} {wind_unit}" if cur.wind_speed is not None else "—"
        hum_val = f"{round(cur.humidity_percent)}%" if cur.humidity_percent is not None else "—"
        pop_val = f"{round(cur.precipitation_probability)}%" if cur.precipitation_probability is not None else "0%"

        if snapshot.sun is not None:
            sr_dt = snapshot.sun.sunrise.astimezone(now.tzinfo)
            ss_dt = snapshot.sun.sunset.astimezone(now.tzinfo)
            if now >= ss_dt:
                sun_lbl = "Sunrise"
                sun_val = format_clock(sr_dt, settings.display.time_format)
            else:
                sun_lbl = "Sunset"
                sun_val = format_clock(ss_dt, settings.display.time_format)
        else:
            sun_lbl = "Sunset"
            sun_val = "—"

        draw_wind(draw, (24, 380, 52, 408), ink=BLACK)
        draw.text((60, 370), "Wind", fill=DARK_GRAY, font=f_stat_lbl)
        draw.text((60, 389), wind_val, fill=BLACK, font=f_stat_val)

        draw_drop(draw, (242, 380, 266, 408), ink=BLACK)
        draw.text((274, 370), "Rain", fill=DARK_GRAY, font=f_stat_lbl)
        draw.text((274, 389), pop_val, fill=BLACK, font=f_stat_val)

        draw.text((60, 424), "Humidity", fill=DARK_GRAY, font=f_stat_lbl)
        draw.text((60, 443), hum_val, fill=BLACK, font=f_stat_val)

        draw_sun(draw, (240, 434, 268, 462), ink=BLACK)
        draw.text((274, 424), sun_lbl, fill=DARK_GRAY, font=f_stat_lbl)
        draw.text((274, 443), sun_val, fill=BLACK, font=f_stat_val)

        # --- RIGHT COLUMN: NEXT 12 HOURS (5 spacious columns, x: 472..1000) ---
        f_sec = load_font("bold", 16)
        draw.text((474, 94), "NEXT 12 HOURS", fill=50, font=f_sec)

        slots = _next_slots(snapshot, now, count=5)
        if slots:
            col_left = 474
            col_right = 1000
            col_w = (col_right - col_left) / len(slots)
            f_hr = load_font("bold", 20)
            f_htemp = load_font("bold", 26)
            f_hpop = load_font("bold", 18)

            temps = [s.temperature for s in slots]
            tmin, tmax = min(temps), max(temps)
            span = max(tmax - tmin, 1.0)
            pts: list[tuple[float, float]] = []

            for idx, slot in enumerate(slots):
                cx = col_left + col_w * (idx + 0.5)
                hr_lbl = format_clock(slot.time.astimezone(now.tzinfo), settings.display.time_format)
                if settings.display.time_format == "12h":
                    hr_lbl = hr_lbl.replace(":00 ", "").lower()
                hb = draw.textbbox((0, 0), hr_lbl, font=f_hr)
                draw.text((cx - (hb[2] - hb[0]) / 2, 122), hr_lbl, fill=40, font=f_hr)

                draw_icon(
                    draw,
                    slot.condition,
                    (int(cx - 26), 152, int(cx + 26), 204),
                    night=_is_night(slot.time, snapshot),
                )

                t_str = format_temperature(slot.temperature)
                tb2 = draw.textbbox((0, 0), t_str, font=f_htemp)
                draw.text((cx - (tb2[2] - tb2[0]) / 2, 210), t_str, fill=BLACK, font=f_htemp)

                py = 342 - ((slot.temperature - tmin) / span) * 74
                pts.append((cx, py))

                pop = slot.precipitation_probability or 0.0
                bar_h = round((pop / 100.0) * 44)
                bx0, bx1 = int(cx - 12), int(cx + 12)
                draw.rectangle([bx0, 378, bx1, 422], outline=LIGHT_GRAY, width=2)
                if bar_h > 0:
                    draw.rectangle([bx0, 422 - bar_h, bx1, 422], fill=BLACK)
                p_str = f"{round(pop)}%"
                pb = draw.textbbox((0, 0), p_str, font=f_hpop)
                draw.text((cx - (pb[2] - pb[0]) / 2, 430), p_str, fill=40, font=f_hpop)

            if len(pts) >= 2:
                draw.line(pts, fill=BLACK, width=4)
            for px, py in pts:
                draw.ellipse([px - 6, py - 6, px + 6, py + 6], fill=BLACK, outline=WHITE, width=2)

        # --- BOTTOM: 5-DAY FORECAST (x: 24..1000, y: 478..718) ---
        draw.line([(24, 478), (cw - 24, 478)], fill=BLACK, width=2)

        days = snapshot.daily[:5]
        if days:
            w_min = min(d.temperature_low for d in days)
            w_max = max(d.temperature_high for d in days)
            w_span = max(w_max - w_min, 1.0)
            card_gap = 14
            card_w = (cw - 48 - card_gap * (len(days) - 1)) / len(days)

            f_day = load_font("bold", 22)
            f_hi = load_font("bold", 28)
            f_lo = load_font("medium", 22)
            f_dpop = load_font("bold", 18)

            for i, day in enumerate(days):
                x0 = int(24 + i * (card_w + card_gap))
                x1 = int(x0 + card_w)
                cx = (x0 + x1) / 2
                y0, y1 = 492, 714

                if i == 0:
                    draw.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=246, outline=BLACK, width=2)
                    draw.rectangle([x0 + 1, y0 + 1, x1 - 1, y0 + 8], fill=BLACK)
                    day_lbl = "Today"
                else:
                    draw.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=WHITE, outline=LIGHT_GRAY, width=2)
                    day_lbl = day.date.strftime("%a %-d")

                db = draw.textbbox((0, 0), day_lbl, font=f_day)
                draw.text((cx - (db[2] - db[0]) / 2, y0 + 16), day_lbl, fill=BLACK, font=f_day)

                draw_icon(draw, day.condition, (int(cx - 26), y0 + 50, int(cx + 26), y0 + 102))

                hi_s = format_temperature(day.temperature_high)
                lo_s = format_temperature(day.temperature_low)
                hib = draw.textbbox((0, 0), hi_s, font=f_hi)
                lob = draw.textbbox((0, 0), lo_s, font=f_lo)
                gap_t = 12
                tot_w = (hib[2] - hib[0]) + gap_t + (lob[2] - lob[0])
                tx = cx - tot_w / 2
                draw.text((tx, y0 + 112), hi_s, fill=BLACK, font=f_hi)
                draw.text((tx + (hib[2] - hib[0]) + gap_t, y0 + 118), lo_s, fill=50, font=f_lo)

                bar_x0, bar_x1 = x0 + 18, x1 - 18
                bar_y = y0 + 156
                draw.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 10], radius=5, fill=PALE_GRAY)
                rx0 = bar_x0 + ((day.temperature_low - w_min) / w_span) * (bar_x1 - bar_x0)
                rx1 = bar_x0 + ((day.temperature_high - w_min) / w_span) * (bar_x1 - bar_x0)
                draw.rounded_rectangle([int(rx0), bar_y, max(int(rx1), int(rx0) + 8), bar_y + 10], radius=5, fill=BLACK)

                dpop = day.precipitation_probability or 0.0
                dp_s = f"{round(dpop)}%"
                dpb = draw.textbbox((0, 0), dp_s, font=f_dpop)
                dp_w = dpb[2] - dpb[0]
                total_pw = 18 + 6 + dp_w
                px_start = int(cx - total_pw / 2)
                draw_drop(draw, (px_start, y0 + 181, px_start + 16, y0 + 201), ink=50)
                draw.text((px_start + 22, y0 + 180), dp_s, fill=50, font=f_dpop)

        # --- FOOTER (y: 724..754) ---
        f_foot = load_font("medium", 17)
        draw.text((24, 726), "Side: refresh  ·  Home: books", fill=50, font=f_foot)
        fetched_local = snapshot.fetched_at.astimezone(now.tzinfo)
        right_foot = f"Updated {format_clock(fetched_local, settings.display.time_format)}"
        rfb = draw.textbbox((0, 0), right_foot, font=f_foot)
        draw.text((cw - 24 - (rfb[2] - rfb[0]), 726), right_foot, fill=50, font=f_foot)

        if (w, h) != (cw, ch):
            return work.resize((w, h), Image.Resampling.LANCZOS)
        return work
