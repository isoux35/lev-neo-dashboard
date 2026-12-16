"""Four-page E-Ink dashboard (Today Detailed Weather, Calendar, 5-Day Forecast, Daily News)."""

from __future__ import annotations

import calendar
import email.utils
import html
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from PIL import Image, ImageDraw

from paperwhite_weather.config import Settings
from paperwhite_weather.fonts import load_font
from paperwhite_weather.icons import draw_drop, draw_icon, draw_wind
from paperwhite_weather.models import Condition, HourlyForecast, WeatherSnapshot
from paperwhite_weather.skins.base import (
    BLACK,
    CONDITION_LABELS,
    DARK_GRAY,
    LIGHT_GRAY,
    PALE_GRAY,
    WHITE,
    fit_font,
    format_clock,
    format_temperature,
)
from paperwhite_weather.skins.sun_arc import draw_sun_arc

CW, CH = 1024, 758

_RSS_FEEDS = [
    ("WORLD", "https://feeds.bbci.co.uk/news/world/rss.xml", 2),
    ("TECH", "https://feeds.bbci.co.uk/news/technology/rss.xml", 2),
    ("SCIENCE", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", 1),
]

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class NewsItem:
    source: str
    title: str
    summary: str
    published: datetime | None


class _NewsCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: list[NewsItem] = []
        self._fetched_at: float = 0.0
        self._fetched_dt: datetime | None = None

    def get(self, ttl_seconds: int = 900) -> tuple[list[NewsItem], datetime | None]:
        now_m = time.monotonic()
        with self._lock:
            if self._items and (now_m - self._fetched_at) < ttl_seconds:
                return list(self._items), self._fetched_dt
        fresh = _fetch_all_feeds()
        with self._lock:
            if fresh:
                self._items = fresh
                self._fetched_at = now_m
                self._fetched_dt = datetime.now(tz=UTC)
            return list(self._items), self._fetched_dt


_NEWS_CACHE = _NewsCache()


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    txt = html.unescape(_TAG_RE.sub(" ", raw))
    return _SPACE_RE.sub(" ", txt).strip()


def _parse_pubdate(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def _fetch_all_feeds() -> list[NewsItem]:
    items: list[NewsItem] = []
    seen: set[str] = set()
    for tag, url, limit in _RSS_FEEDS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "lev-neo-dashboard/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                root = ET.fromstring(resp.read())
            taken = 0
            for el in root.findall(".//item"):
                title = _clean_text(el.findtext("title"))
                if not title or title.lower() in seen:
                    continue
                seen.add(title.lower())
                desc = _clean_text(el.findtext("description"))
                pub = _parse_pubdate(el.findtext("pubDate"))
                items.append(NewsItem(source=tag, title=title, summary=desc, published=pub))
                taken += 1
                if taken >= limit:
                    break
        except Exception:
            continue
    return items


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
        alert = "Watch for snow"
    elif cur.condition in (Condition.RAIN, Condition.DRIZZLE, Condition.THUNDERSTORM) or rain_prob >= 40:
        alert = "Bring umbrella"
    else:
        wind = cur.wind_speed or 0.0
        wind_kmh = wind * 1.60934 if settings.units.wind == "mph" else (wind * 3.6 if settings.units.wind == "ms" else wind)
        alert = "Gusty winds" if wind_kmh >= 30 else "Clear to head out"
    return wear, alert


def _draw_chrome(
    draw: ImageDraw.ImageDraw,
    settings: Settings,
    now: datetime,
    page: int,
    updated_dt: datetime | None,
) -> None:
    draw.rectangle([0, 0, CW, 62], fill=BLACK)
    f_hdr = load_font("bold", 25)
    f_sub = load_font("medium", 19)
    draw.text((24, 15), _greeting(now.hour), fill=WHITE, font=f_hdr)

    dot_x0 = 478
    for idx in range(1, 5):
        cx = dot_x0 + (idx - 1) * 22
        cy = 31
        if idx == page:
            draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=WHITE)
        else:
            draw.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], outline=LIGHT_GRAY, width=2)

    right_hdr = f"{settings.location.name}  ·  {now:%a, %b %-d}"
    rhb = draw.textbbox((0, 0), right_hdr, font=f_sub)
    draw.text((CW - 24 - (rhb[2] - rhb[0]), 19), right_hdr, fill=WHITE, font=f_sub)

    f_foot = load_font("medium", 17)
    labels = {1: "Today", 2: "Calendar", 3: "5-Day", 4: "News"}
    nxt = labels[(page % 4) + 1]
    prv = labels[((page + 2) % 4) + 1]
    draw.text((24, 725), f"◀ {prv}   ·   {nxt} ▶   ·   Home: books", fill=50, font=f_foot)
    if updated_dt is not None:
        upd_local = updated_dt.astimezone(now.tzinfo)
        right_foot = f"Updated {format_clock(upd_local, settings.display.time_format)}"
        rfb = draw.textbbox((0, 0), right_foot, font=f_foot)
        draw.text((CW - 24 - (rfb[2] - rfb[0]), 725), right_foot, fill=50, font=f_foot)


def _next_slots(snapshot: WeatherSnapshot, now: datetime, count: int = 6) -> list[HourlyForecast]:
    future = [h for h in snapshot.hourly if h.time >= now.replace(minute=0, second=0, microsecond=0)]
    if not future:
        future = list(snapshot.hourly)
    step2 = future[::2]
    if len(step2) >= count:
        return step2[:count]
    return future[:count]


def render_page_today(snapshot: WeatherSnapshot, settings: Settings, now: datetime) -> Image.Image:
    """Page 1: Today Detailed Weather."""
    img = Image.new("L", (CW, CH), WHITE)
    draw = ImageDraw.Draw(img)
    _draw_chrome(draw, settings, now, page=1, updated_dt=snapshot.fetched_at)

    cur = snapshot.current
    today = snapshot.daily[0] if snapshot.daily else None

    draw.line([(542, 76), (542, 404)], fill=LIGHT_GRAY, width=2)

    draw_icon(draw, cur.condition, (24, 82, 140, 198), night=_is_night(now, snapshot))
    f_temp = load_font("display", 110)
    draw.text((156, 66), format_temperature(cur.temperature), fill=BLACK, font=f_temp)

    f_cond = load_font("bold", 30)
    draw.text((158, 200), CONDITION_LABELS.get(cur.condition, "—"), fill=BLACK, font=f_cond)

    f_meta = load_font("bold", 22)
    parts: list[str] = []
    if cur.feels_like is not None:
        parts.append(f"Feels {format_temperature(cur.feels_like)}")
    if today is not None:
        parts.append(f"H {format_temperature(today.temperature_high)} / L {format_temperature(today.temperature_low)}")
    draw.text((24, 244), "   ·   ".join(parts), fill=45, font=f_meta)

    wear, alert = _door_advice(snapshot, settings)
    draw.rounded_rectangle([24, 286, 524, 396], radius=10, fill=WHITE, outline=BLACK, width=2)
    draw.rounded_rectangle([24, 286, 524, 336], radius=10, fill=BLACK)
    draw.rectangle([24, 322, 524, 336], fill=BLACK)
    f_wear = fit_font(draw, wear, "bold", 22, 470, min_size=15)
    wb = draw.textbbox((0, 0), wear, font=f_wear)
    draw.text((24 + (500 - (wb[2] - wb[0])) // 2, 298), wear, fill=WHITE, font=f_wear)
    f_alert = fit_font(draw, alert, "bold", 21, 470, min_size=15)
    ab = draw.textbbox((0, 0), alert, font=f_alert)
    draw.text((24 + (500 - (ab[2] - ab[0])) // 2, 353), alert, fill=BLACK, font=f_alert)

    f_clock = load_font("display", 58)
    clock_str = format_clock(now, settings.display.time_format)
    cb = draw.textbbox((0, 0), clock_str, font=f_clock)
    draw.text((CW - 24 - (cb[2] - cb[0]), 70), clock_str, fill=BLACK, font=f_clock)

    f_lbl = load_font("medium", 16)
    f_val = load_font("bold", 22)
    wind_unit = "km/h" if settings.units.wind == "kmh" else settings.units.wind
    wind_val = f"{round(cur.wind_speed)} {wind_unit}" if cur.wind_speed is not None else "—"
    pop_val = f"{round(cur.precipitation_probability)}%" if cur.precipitation_probability is not None else "0%"
    hum_val = f"{round(cur.humidity_percent)}%" if cur.humidity_percent is not None else "—"
    uv_val = f"{round(cur.uv_index)}" if cur.uv_index is not None else "—"

    draw_wind(draw, (562, 150, 588, 176), ink=BLACK)
    draw.text((596, 140), "Wind", fill=DARK_GRAY, font=f_lbl)
    draw.text((596, 159), wind_val, fill=BLACK, font=f_val)

    draw_drop(draw, (782, 150, 804, 176), ink=BLACK)
    draw.text((812, 140), "Rain", fill=DARK_GRAY, font=f_lbl)
    draw.text((812, 159), pop_val, fill=BLACK, font=f_val)

    draw.text((596, 198), "Humidity", fill=DARK_GRAY, font=f_lbl)
    draw.text((596, 217), hum_val, fill=BLACK, font=f_val)

    draw.text((812, 198), "UV Index", fill=DARK_GRAY, font=f_lbl)
    draw.text((812, 217), uv_val, fill=BLACK, font=f_val)

    if snapshot.sun is not None:
        draw_sun_arc(
            draw,
            (562, 254, 1000, 402),
            snapshot.sun,
            now,
            settings.location.tzinfo,
            settings.display.time_format,
            scale=0.55,
        )

    # Bottom half: HOURLY OUTLOOK (y: 416..714)
    draw.line([(24, 412), (CW - 24, 412)], fill=BLACK, width=2)
    f_sec = load_font("bold", 16)
    draw.text((24, 422), "TODAY\u2019S HOURLY OUTLOOK", fill=50, font=f_sec)

    slots = _next_slots(snapshot, now, count=6)
    if slots:
        col_left, col_right = 24, CW - 24
        col_w = (col_right - col_left) / len(slots)
        f_hr = load_font("bold", 20)
        f_ht = load_font("bold", 25)
        f_hp = load_font("bold", 18)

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
            draw.text((cx - (hb[2] - hb[0]) / 2, 448), hr_lbl, fill=40, font=f_hr)

            draw_icon(draw, slot.condition, (int(cx - 24), 476, int(cx + 24), 524), night=_is_night(slot.time, snapshot))

            t_str = format_temperature(slot.temperature)
            tb = draw.textbbox((0, 0), t_str, font=f_ht)
            draw.text((cx - (tb[2] - tb[0]) / 2, 530), t_str, fill=BLACK, font=f_ht)

            py = 626 - ((slot.temperature - tmin) / span) * 52
            pts.append((cx, py))

            pop = slot.precipitation_probability or 0.0
            bar_h = round((pop / 100.0) * 34)
            bx0, bx1 = int(cx - 12), int(cx + 12)
            draw.rectangle([bx0, 648, bx1, 682], outline=LIGHT_GRAY, width=2)
            if bar_h > 0:
                draw.rectangle([bx0, 682 - bar_h, bx1, 682], fill=BLACK)
            p_str = f"{round(pop)}%"
            pb = draw.textbbox((0, 0), p_str, font=f_hp)
            draw.text((cx - (pb[2] - pb[0]) / 2, 688), p_str, fill=40, font=f_hp)

        if len(pts) >= 2:
            draw.line(pts, fill=BLACK, width=3)
        for px, py in pts:
            draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=BLACK, outline=WHITE, width=2)

    return img


def render_page_forecast(snapshot: WeatherSnapshot, settings: Settings, now: datetime) -> Image.Image:
    """Page 2: Dedicated 5-Day Forecast."""
    img = Image.new("L", (CW, CH), WHITE)
    draw = ImageDraw.Draw(img)
    _draw_chrome(draw, settings, now, page=3, updated_dt=snapshot.fetched_at)

    f_title = load_font("bold", 26)
    draw.text((24, 78), "5-DAY FORECAST", fill=BLACK, font=f_title)

    days = snapshot.daily[:5]
    if days:
        w_min = min(d.temperature_low for d in days)
        w_max = max(d.temperature_high for d in days)
        w_span = max(w_max - w_min, 1.0)
        card_gap = 16
        card_w = (CW - 48 - card_gap * (len(days) - 1)) / len(days)

        f_day = load_font("bold", 25)
        f_cond = load_font("medium", 18)
        f_hi = load_font("bold", 34)
        f_lo = load_font("medium", 25)
        f_pop = load_font("bold", 21)

        for i, day in enumerate(days):
            x0 = int(24 + i * (card_w + card_gap))
            x1 = int(x0 + card_w)
            cx = (x0 + x1) / 2
            y0, y1 = 124, 706

            if i == 0:
                draw.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=246, outline=BLACK, width=3)
                draw.rectangle([x0 + 1, y0 + 1, x1 - 1, y0 + 10], fill=BLACK)
                day_lbl = "Today"
            else:
                draw.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=WHITE, outline=LIGHT_GRAY, width=2)
                day_lbl = day.date.strftime("%a %-d")

            db = draw.textbbox((0, 0), day_lbl, font=f_day)
            draw.text((cx - (db[2] - db[0]) / 2, y0 + 28), day_lbl, fill=BLACK, font=f_day)

            draw_icon(draw, day.condition, (int(cx - 40), y0 + 88, int(cx + 40), y0 + 168))

            c_lbl = CONDITION_LABELS.get(day.condition, "—")
            cb = draw.textbbox((0, 0), c_lbl, font=f_cond)
            draw.text((cx - (cb[2] - cb[0]) / 2, y0 + 188), c_lbl, fill=50, font=f_cond)

            hi_s = format_temperature(day.temperature_high)
            lo_s = format_temperature(day.temperature_low)
            hib = draw.textbbox((0, 0), hi_s, font=f_hi)
            lob = draw.textbbox((0, 0), lo_s, font=f_lo)
            gap_t = 12
            tot_w = (hib[2] - hib[0]) + gap_t + (lob[2] - lob[0])
            tx = cx - tot_w / 2
            draw.text((tx, y0 + 244), hi_s, fill=BLACK, font=f_hi)
            draw.text((tx + (hib[2] - hib[0]) + gap_t, y0 + 252), lo_s, fill=50, font=f_lo)

            bar_x0, bar_x1 = x0 + 22, x1 - 22
            bar_y = y0 + 324
            draw.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 12], radius=6, fill=PALE_GRAY)
            rx0 = bar_x0 + ((day.temperature_low - w_min) / w_span) * (bar_x1 - bar_x0)
            rx1 = bar_x0 + ((day.temperature_high - w_min) / w_span) * (bar_x1 - bar_x0)
            draw.rounded_rectangle([int(rx0), bar_y, max(int(rx1), int(rx0) + 10), bar_y + 12], radius=6, fill=BLACK)

            dpop = day.precipitation_probability or 0.0
            dp_s = f"{round(dpop)}%"
            dpb = draw.textbbox((0, 0), dp_s, font=f_pop)
            total_pw = 20 + 6 + (dpb[2] - dpb[0])
            px_start = int(cx - total_pw / 2)
            draw_drop(draw, (px_start, y0 + 388, px_start + 18, y0 + 410), ink=BLACK)
            draw.text((px_start + 24, y0 + 387), dp_s, fill=BLACK, font=f_pop)

    return img


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = w if not cur else f"{cur} {w}"
        bb = draw.textbbox((0, 0), cand, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
                if len(lines) >= max_lines:
                    break
            cur = w
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and words:
        last = lines[-1]
        while len(last) > 4:
            bb = draw.textbbox((0, 0), f"{last}…", font=font)
            if (bb[2] - bb[0]) <= max_w:
                break
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        if len(" ".join(lines)) < len(text):
            lines[-1] = f"{last}…"
    return lines


def _rel_age(pub: datetime | None, now: datetime) -> str:
    if pub is None:
        return ""
    mins = max(0, int((now.astimezone(UTC) - pub).total_seconds() // 60))
    if mins < 60:
        return f"{mins}m ago"
    hrs = mins // 60
    if hrs < 24:
        return f"{hrs}h ago"
    return f"{hrs // 24}d ago"


def render_page_news(settings: Settings, now: datetime) -> Image.Image:
    """Page 4: Daily News (BBC World + Technology + Science)."""
    items, fetched_dt = _NEWS_CACHE.get()
    img = Image.new("L", (CW, CH), WHITE)
    draw = ImageDraw.Draw(img)
    _draw_chrome(draw, settings, now, page=4, updated_dt=fetched_dt or now)

    f_title = load_font("bold", 26)
    draw.text((24, 76), "DAILY BRIEFING", fill=BLACK, font=f_title)
    f_sub = load_font("medium", 17)
    sub_r = "BBC World · Technology · Science"
    srb = draw.textbbox((0, 0), sub_r, font=f_sub)
    draw.text((CW - 24 - (srb[2] - srb[0]), 82), sub_r, fill=50, font=f_sub)
    draw.line([(24, 114), (CW - 24, 114)], fill=BLACK, width=2)

    if not items:
        f_empty = load_font("bold", 24)
        draw.text((24, 160), "News feeds temporarily unavailable.", fill=50, font=f_empty)
        return img

    f_tag = load_font("bold", 14)
    f_age = load_font("medium", 15)
    f_head = load_font("bold", 23)
    f_desc = load_font("regular", 17)

    y = 126
    row_h = 116
    for idx, item in enumerate(items[:5]):
        tb = draw.textbbox((0, 0), item.source, font=f_tag)
        tw = (tb[2] - tb[0]) + 18
        draw.rounded_rectangle([24, y, 24 + tw, y + 24], radius=5, fill=BLACK)
        draw.text((33, y + 4), item.source, fill=WHITE, font=f_tag)

        age = _rel_age(item.published, now)
        if age:
            draw.text((24 + tw + 12, y + 4), age, fill=50, font=f_age)

        hlines = _wrap_lines(draw, item.title, f_head, CW - 48, max_lines=2)
        hy = y + 30
        for ln in hlines:
            draw.text((24, hy), ln, fill=BLACK, font=f_head)
            hy += 27

        if item.summary and len(hlines) == 1:
            slines = _wrap_lines(draw, item.summary, f_desc, CW - 48, max_lines=1)
            if slines:
                draw.text((24, hy + 2), slines[0], fill=50, font=f_desc)

        if idx < min(len(items), 5) - 1:
            draw.line([(24, y + row_h - 8), (CW - 24, y + row_h - 8)], fill=LIGHT_GRAY, width=1)
        y += row_h

    return img


@dataclass(frozen=True)
class CalEvent:
    day: date
    start_dt: datetime | None
    all_day: bool
    title: str


class _CalendarCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: list[CalEvent] = []
        self._event_days: set[date] = set()
        self._fetched_at: float = 0.0
        self._fetched_dt: datetime | None = None

    def get(self, now: datetime, ttl_seconds: int = 900) -> tuple[list[CalEvent], set[date], datetime | None]:
        now_m = time.monotonic()
        with self._lock:
            if self._fetched_dt is not None and (now_m - self._fetched_at) < ttl_seconds:
                return list(self._events), set(self._event_days), self._fetched_dt
        events, days = _fetch_calendar(now)
        with self._lock:
            if days or events or self._fetched_dt is None:
                self._events = events
                self._event_days = days
                self._fetched_at = now_m
                self._fetched_dt = datetime.now(tz=UTC)
            return list(self._events), set(self._event_days), self._fetched_dt


_CAL_CACHE = _CalendarCache()


def _fetch_calendar(now: datetime) -> tuple[list[CalEvent], set[date]]:
    url = os.environ.get("CALENDAR_ICS_URL", "").strip()
    if not url:
        return [], set()
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    try:
        import icalendar
        import recurring_ical_events

        req = urllib.request.Request(url, headers={"User-Agent": "lev-neo-dashboard/1.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            cal = icalendar.Calendar.from_ical(resp.read())

        tz = now.tzinfo
        month_start = now.date().replace(day=1)
        last_dom = calendar.monthrange(month_start.year, month_start.month)[1]
        month_end = month_start.replace(day=last_dom)
        agenda_end = now.date() + timedelta(days=21)
        range_start = min(month_start, now.date())
        range_end = max(month_end, agenda_end)

        raw_events = recurring_ical_events.of(cal).between(range_start, range_end)
        events: list[CalEvent] = []
        event_days: set[date] = set()

        for ev in raw_events:
            summary = _clean_text(str(ev.get("SUMMARY", "")))
            if not summary:
                continue
            dtstart = ev.get("DTSTART")
            if dtstart is None:
                continue
            val = dtstart.dt
            if isinstance(val, datetime):
                if val.tzinfo is None:
                    val = val.replace(tzinfo=tz)
                else:
                    val = val.astimezone(tz)
                ev_day = val.date()
                all_day = False
                start_dt: datetime | None = val
            else:
                ev_day = val
                all_day = True
                start_dt = None

            event_days.add(ev_day)
            if ev_day >= now.date():
                events.append(CalEvent(day=ev_day, start_dt=start_dt, all_day=all_day, title=summary))

        events.sort(key=lambda e: (e.day, 0 if e.all_day else 1, e.start_dt or now))
        return events, event_days
    except Exception:
        return [], set()


def render_page_calendar(settings: Settings, now: datetime) -> Image.Image:
    """Page 2: Month Calendar + Upcoming Schedule."""
    events, event_days, fetched_dt = _CAL_CACHE.get(now)
    img = Image.new("L", (CW, CH), WHITE)
    draw = ImageDraw.Draw(img)
    _draw_chrome(draw, settings, now, page=2, updated_dt=fetched_dt or now)

    draw.line([(390, 74), (390, 712)], fill=LIGHT_GRAY, width=2)

    month_title = now.strftime("%B %Y")
    f_mtitle = load_font("bold", 26)
    draw.text((24, 78), month_title, fill=BLACK, font=f_mtitle)

    cal_obj = calendar.Calendar(firstweekday=6)
    weeks = cal_obj.monthdatescalendar(now.year, now.month)
    f_wd = load_font("bold", 15)
    f_dom = load_font("bold", 20)

    col_w = 350 / 7
    wd_names = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"]
    for ci, wd in enumerate(wd_names):
        cx = 24 + col_w * (ci + 0.5)
        wb = draw.textbbox((0, 0), wd, font=f_wd)
        draw.text((cx - (wb[2] - wb[0]) / 2, 124), wd, fill=50, font=f_wd)
    draw.line([(24, 150), (374, 150)], fill=BLACK, width=1)

    row_h = 84 if len(weeks) <= 5 else 72
    today_d = now.date()
    for ri, wk in enumerate(weeks):
        ry = 166 + ri * row_h
        for ci, d_obj in enumerate(wk):
            cx = 24 + col_w * (ci + 0.5)
            in_month = d_obj.month == now.month
            d_str = str(d_obj.day)
            db = draw.textbbox((0, 0), d_str, font=f_dom)
            dw = db[2] - db[0]

            if d_obj == today_d:
                draw.ellipse([cx - 19, ry - 4, cx + 19, ry + 34], fill=BLACK)
                draw.text((cx - dw / 2, ry + 4), d_str, fill=WHITE, font=f_dom)
            else:
                ink = BLACK if in_month else LIGHT_GRAY
                draw.text((cx - dw / 2, ry + 4), d_str, fill=ink, font=f_dom)

            if d_obj in event_days and in_month and d_obj != today_d:
                draw.ellipse([cx - 3, ry + 32, cx + 3, ry + 38], fill=BLACK)

    f_stitle = load_font("bold", 26)
    draw.text((412, 78), "UPCOMING SCHEDULE", fill=BLACK, font=f_stitle)
    draw.line([(412, 114), (CW - 24, 114)], fill=BLACK, width=2)

    if not events:
        f_empty = load_font("bold", 22)
        draw.text((412, 150), "No upcoming events in the next 3 weeks.", fill=50, font=f_empty)
        return img

    f_dgrp = load_font("bold", 16)
    f_time = load_font("bold", 17)
    f_ev = load_font("bold", 21)

    y = 128
    max_y = 694
    last_day: date | None = None
    for ev in events:
        if ev.day != last_day:
            if last_day is not None:
                y += 8
            if y + 66 > max_y:
                break
            if ev.day == today_d:
                d_hdr = f"TODAY  ·  {ev.day:%a, %b %-d}"
            elif ev.day == today_d + timedelta(days=1):
                d_hdr = f"TOMORROW  ·  {ev.day:%a, %b %-d}"
            else:
                d_hdr = ev.day.strftime("%A, %b %-d").upper()
            draw.text((412, y), d_hdr, fill=50, font=f_dgrp)
            y += 26
            last_day = ev.day

        if y + 34 > max_y:
            break

        if ev.all_day or ev.start_dt is None:
            t_str = "All day"
        else:
            t_str = format_clock(ev.start_dt, settings.display.time_format)

        draw.rounded_rectangle([412, y, 514, y + 28], radius=5, fill=242, outline=BLACK, width=1)
        tb = draw.textbbox((0, 0), t_str, font=f_time)
        draw.text((412 + (102 - (tb[2] - tb[0])) // 2, y + 5), t_str, fill=BLACK, font=f_time)

        title_lines = _wrap_lines(draw, ev.title, f_ev, CW - 24 - 528, max_lines=1)
        draw.text((528, y + 2), title_lines[0] if title_lines else ev.title, fill=BLACK, font=f_ev)
        y += 38

    return img
