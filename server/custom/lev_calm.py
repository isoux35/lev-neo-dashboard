"""High-contrast, zero-clutter 6-inch E-Ink weather appliance skin."""

from __future__ import annotations

import os
from datetime import datetime
from typing import ClassVar

from PIL import Image, ImageDraw

from paperwhite_weather.config import Settings
from paperwhite_weather.fonts import load_font
from paperwhite_weather.icons import draw_drop, draw_icon, draw_sun, draw_wind
from paperwhite_weather.models import Condition, WeatherSnapshot
from paperwhite_weather.skins.base import (
    BLACK,
    CONDITION_LABELS,
    DARK_GRAY,
    LIGHT_GRAY,
    WHITE,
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


def _door_advice(snapshot: WeatherSnapshot, settings: Settings) -> tuple[str, str]:
    cur = snapshot.current
    feels = cur.feels_like if cur.feels_like is not None else cur.temperature
    feels_c = (feels - 32.0) * 5.0 / 9.0 if settings.units.temperature == "fahrenheit" else feels

    if feels_c <= -10:
        wear = "HEAVY PARKA & HAT"
    elif feels_c <= 0:
        wear = "WINTER COAT & SCARF"
    elif feels_c <= 8:
        wear = "WARM COAT & LAYERS"
    elif feels_c <= 15:
        wear = "LIGHT JACKET"
    elif feels_c <= 22:
        wear = "LIGHT LAYERS"
    else:
        wear = "LIGHT & BREATHABLE"

    rain_prob = cur.precipitation_probability or 0.0
    if snapshot.daily:
        rain_prob = max(rain_prob, snapshot.daily[0].precipitation_probability or 0.0)

    if cur.condition == Condition.SNOW or (
        snapshot.daily and snapshot.daily[0].condition == Condition.SNOW and rain_prob >= 25
    ):
        alert = "Watch for snow & slush"
    elif cur.condition in (Condition.RAIN, Condition.DRIZZLE, Condition.THUNDERSTORM) or rain_prob >= 40:
        alert = "Bring an umbrella today"
    else:
        wind = cur.wind_speed or 0.0
        wind_kmh = wind * 1.60934 if settings.units.wind == "mph" else (wind * 3.6 if settings.units.wind == "ms" else wind)
        if wind_kmh >= 30:
            alert = "Gusty winds outside"
        else:
            alert = "Clear to head out"
    return wear, alert


class LevCalmSkin:
    """TRMNL / Calm-Tech inspired high-contrast 1024x758 landscape skin."""

    name: ClassVar[str] = "lev-calm"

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

        # --- INVERTED BLACK HEADER BAR (y: 0..64) ---
        draw.rectangle([0, 0, cw, 64], fill=BLACK)
        f_hdr_l = load_font("bold", 26)
        f_hdr_r = load_font("medium", 20)
        draw.text((28, 16), _greeting(now.hour), fill=WHITE, font=f_hdr_l)
        right_hdr = f"{settings.location.name}  ·  {now:%a, %b %-d}"
        rhb = draw.textbbox((0, 0), right_hdr, font=f_hdr_r)
        draw.text((cw - 28 - (rhb[2] - rhb[0]), 20), right_hdr, fill=WHITE, font=f_hdr_r)

        # --- VERTICAL DIVIDER ---
        draw.line([(570, 82), (570, 462)], fill=BLACK, width=2)

        # --- LEFT HERO (x: 28..552, y: 80..464) ---
        draw_icon(draw, cur.condition, (32, 108, 168, 244), night=_is_night(now, snapshot))

        f_temp = load_font("display", 168)
        temp_str = format_temperature(cur.temperature)
        draw.text((192, 68), temp_str, fill=BLACK, font=f_temp)

        f_cond = load_font("bold", 34)
        draw.text((32, 276), CONDITION_LABELS.get(cur.condition, "—"), fill=BLACK, font=f_cond)

        f_meta = load_font("bold", 24)
        parts: list[str] = []
        if cur.feels_like is not None:
            parts.append(f"Feels like {format_temperature(cur.feels_like)}")
        if today is not None:
            parts.append(f"H {format_temperature(today.temperature_high)} / L {format_temperature(today.temperature_low)}")
        draw.text((32, 326), "   ·   ".join(parts), fill=45, font=f_meta)

        # Extra-large single-line key metrics at bottom of left hero
        f_stat = load_font("bold", 22)
        wind_unit = "km/h" if settings.units.wind == "kmh" else settings.units.wind
        wind_val = f"{round(cur.wind_speed)} {wind_unit}" if cur.wind_speed is not None else "—"
        pop_val = f"{round(cur.precipitation_probability)}%" if cur.precipitation_probability is not None else "0%"

        draw_wind(draw, (32, 396, 62, 426), ink=BLACK)
        draw.text((72, 396), wind_val, fill=BLACK, font=f_stat)

        draw_drop(draw, (226, 396, 250, 426), ink=BLACK)
        draw.text((260, 396), f"Rain {pop_val}", fill=BLACK, font=f_stat)

        if snapshot.sun is not None:
            sr_dt = snapshot.sun.sunrise.astimezone(now.tzinfo)
            ss_dt = snapshot.sun.sunset.astimezone(now.tzinfo)
            sun_val = format_clock(sr_dt if now >= ss_dt else ss_dt, settings.display.time_format)
            draw_sun(draw, (396, 396, 424, 424), ink=BLACK)
            draw.text((434, 396), sun_val, fill=BLACK, font=f_stat)

        # --- RIGHT PANEL: CLOCK + DOOR ADVICE (x: 594..996, y: 80..464) ---
        f_clock = load_font("display", 68)
        clock_str = format_clock(now, settings.display.time_format)
        cb = draw.textbbox((0, 0), clock_str, font=f_clock)
        draw.text((594 + (402 - (cb[2] - cb[0])) // 2, 86), clock_str, fill=BLACK, font=f_clock)

        wear, alert = _door_advice(snapshot, settings)
        # Solid black badge + alert card
        draw.rounded_rectangle([594, 188, 996, 338], radius=12, fill=WHITE, outline=BLACK, width=3)
        draw.rounded_rectangle([594, 188, 996, 254], radius=12, fill=BLACK)
        draw.rectangle([594, 240, 996, 254], fill=BLACK)

        f_wear = fit_font(draw, wear, "bold", 22, 372, min_size=15)
        wb = draw.textbbox((0, 0), wear, font=f_wear)
        draw.text((594 + (402 - (wb[2] - wb[0])) // 2, 206), wear, fill=WHITE, font=f_wear)

        f_alert = fit_font(draw, alert, "bold", 21, 372, min_size=15)
        ab = draw.textbbox((0, 0), alert, font=f_alert)
        draw.text((594 + (402 - (ab[2] - ab[0])) // 2, 282), alert, fill=BLACK, font=f_alert)

        hum_val = f"Humidity {round(cur.humidity_percent)}%" if cur.humidity_percent is not None else "Humidity —"
        uv_val = f"UV {round(cur.uv_index)}" if cur.uv_index is not None else "UV —"
        f_substat = load_font("bold", 20)
        sub_line = f"{hum_val}   ·   {uv_val}"
        sb = draw.textbbox((0, 0), sub_line, font=f_substat)
        draw.text((594 + (402 - (sb[2] - sb[0])) // 2, 396), sub_line, fill=45, font=f_substat)

        # --- BOTTOM 40%: 4 GIANT FORECAST CARDS (y: 478..714) ---
        draw.line([(28, 474), (cw - 28, 474)], fill=BLACK, width=2)

        days = snapshot.daily[1:5] if len(snapshot.daily) > 1 else snapshot.daily[:4]
        if days:
            card_gap = 16
            card_w = (cw - 56 - card_gap * (len(days) - 1)) / len(days)
            f_day = load_font("bold", 24)
            f_hi = load_font("bold", 32)
            f_lo = load_font("medium", 24)
            f_dpop = load_font("bold", 20)

            for i, day in enumerate(days):
                x0 = int(28 + i * (card_w + card_gap))
                x1 = int(x0 + card_w)
                cx = (x0 + x1) / 2
                y0, y1 = 490, 712

                draw.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=WHITE, outline=BLACK if i == 0 else LIGHT_GRAY, width=2)
                day_lbl = "Tomorrow" if (len(snapshot.daily) > 1 and i == 0) else day.date.strftime("%a %-d")
                db = draw.textbbox((0, 0), day_lbl, font=f_day)
                draw.text((cx - (db[2] - db[0]) / 2, y0 + 14), day_lbl, fill=BLACK, font=f_day)

                draw_icon(draw, day.condition, (int(cx - 30), y0 + 50, int(cx + 30), y0 + 110))

                hi_s = format_temperature(day.temperature_high)
                lo_s = format_temperature(day.temperature_low)
                hib = draw.textbbox((0, 0), hi_s, font=f_hi)
                lob = draw.textbbox((0, 0), lo_s, font=f_lo)
                gap_t = 14
                tot_w = (hib[2] - hib[0]) + gap_t + (lob[2] - lob[0])
                tx = cx - tot_w / 2
                draw.text((tx, y0 + 124), hi_s, fill=BLACK, font=f_hi)
                draw.text((tx + (hib[2] - hib[0]) + gap_t, y0 + 131), lo_s, fill=50, font=f_lo)

                dpop = day.precipitation_probability or 0.0
                dp_s = f"{round(dpop)}%"
                dpb = draw.textbbox((0, 0), dp_s, font=f_dpop)
                total_pw = 20 + 6 + (dpb[2] - dpb[0])
                px_start = int(cx - total_pw / 2)
                draw_drop(draw, (px_start, y0 + 177, px_start + 18, y0 + 199), ink=BLACK)
                draw.text((px_start + 24, y0 + 176), dp_s, fill=BLACK, font=f_dpop)

        # --- FOOTER (y: 722..754) ---
        f_foot = load_font("medium", 18)
        draw.text((28, 725), "Side: refresh  ·  Home: books", fill=50, font=f_foot)
        fetched_local = snapshot.fetched_at.astimezone(now.tzinfo)
        right_foot = f"Updated {format_clock(fetched_local, settings.display.time_format)}"
        rfb = draw.textbbox((0, 0), right_foot, font=f_foot)
        draw.text((cw - 28 - (rfb[2] - rfb[0]), 725), right_foot, fill=50, font=f_foot)

        if (w, h) != (cw, ch):
            return work.resize((w, h), Image.Resampling.LANCZOS)
        return work
