#!/usr/bin/env python3
"""Introvert Index: a Perth-focused, transparent *estimate* of outdoor peopleyness.

Runs on Python 3.10+ with the standard library only. No API keys or paid services.
The output is one self-contained HTML file. See README.md for installation.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
import webbrowser
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AWST = timezone(timedelta(hours=8), name="AWST")
PERTH = (-31.9523, 115.8613)
PERTH_FEED = "https://headliner.guide/api/feeds/v1/headliner-perth/events.json"
WEATHER_API = "https://api.open-meteo.com/v1/forecast"
GEOCODE_API = "https://geocoding-api.open-meteo.com/v1/search"
HOLIDAYS_API = "https://nagerholidays.com/api/v4/Holidays/AU/{year}"

# Published term dates for WA PUBLIC schools, inclusive. Source:
# https://www.education.wa.edu.au/future-term-dates (checked 23 Dec 2026)
# Holidays are days outside term dates; school development days vary by school.
SCHOOL_TERMS = {
    2026: [("2026-02-02", "2026-04-02"), ("2026-04-20", "2026-07-03"),
           ("2026-07-20", "2026-09-25"), ("2026-10-12", "2026-12-17")],
    2027: [("2027-02-01", "2027-04-09"), ("2027-04-27", "2027-07-02"),
           ("2027-07-19", "2027-09-24"), ("2027-10-11", "2027-12-16")],
    2028: [("2028-02-02", "2028-04-07"), ("2028-04-24", "2028-06-30"),
           ("2028-07-17", "2028-09-22"), ("2028-10-09", "2028-12-14")],
    2029: [("2029-01-31", "2029-03-29"), ("2029-04-16", "2029-06-29"),
           ("2029-07-16", "2029-09-21"), ("2029-10-08", "2029-12-19")],
    2030: [("2030-02-04", "2030-04-12"), ("2030-04-29", "2030-07-05"),
           ("2030-07-22", "2030-09-27"), ("2030-10-14", "2030-12-19")],
}
CONTEXTS = ("general", "shopping", "outdoors", "nightlife")
CONTEXT_TITLES = {
    "general": "General public", "shopping": "Shopping & errands",
    "outdoors": "Parks & beaches", "nightlife": "Pubs & nightlife",
}
# Shape of activity curve by hour, not measured crowd-density data.
WEEKDAY_CURVES = {
    "general":  [9,6,4,3,3,7,22,48,60,47,44,53,64,61,55,58,65,74,68,54,41,27,18,12],
    "shopping": [3,2,2,2,2,4,8,14,24,38,47,58,69,66,58,62,72,70,54,37,20,11,6,4],
    "outdoors": [3,2,2,2,3,8,21,33,32,31,36,41,45,46,45,50,56,62,54,39,25,14,7,4],
    "nightlife": [10,7,5,3,2,2,3,6,7,9,11,14,17,18,18,20,26,33,43,49,51,45,29,18],
}
WEEKEND_CURVES = {
    "general": [20,13,8,5,4,5,9,19,32,46,60,70,74,77,73,69,64,61,59,50,38,30,27,23],
    "shopping": [9,5,3,3,3,3,5,11,25,46,66,79,82,84,82,78,71,56,38,27,17,10,6,4],
    "outdoors": [11,7,5,3,3,6,14,30,46,57,68,72,72,69,68,72,71,63,51,38,27,19,13,11],
    "nightlife": [36,26,17,10,5,4,4,5,6,9,13,17,20,24,28,35,43,55,66,78,86,85,72,54],
}


def get_json(url: str, params: dict | None = None) -> object:
    if params:
        url += "?" + urlencode(params)
    req = Request(url, headers={"User-Agent": "IntrovertIndex/1.0 personal-project", "Accept": "application/json"})
    with urlopen(req, timeout=12) as response:
        return json.load(response)


def geocode(place: str) -> tuple[str, float, float]:
    result = get_json(GEOCODE_API, {"name": place, "count": 20, "countryCode": "AU", "language": "en"})
    candidates = result.get("results", []) if isinstance(result, dict) else []
    wa = [x for x in candidates if "western australia" in str(x.get("admin1", "")).lower()]
    if not wa:
        raise ValueError(f"No WA location found for {place!r}; try --lat and --lon instead.")
    location = wa[0]
    return str(location.get("name", place)), float(location["latitude"]), float(location["longitude"])


def demo_weather(start: date, days: int) -> dict:
    """Obvious mock data; NEVER used in a live report."""
    hourly = {"time": [], "temperature_2m": [], "precipitation_probability": [],
              "precipitation": [], "weather_code": [], "cloud_cover": []}
    for d in range(days):
        current = start + timedelta(days=d)
        for hour in range(24):
            hourly["time"].append(f"{current.isoformat()}T{hour:02}:00")
            hourly["temperature_2m"].append(round(24 + 7 * math.sin((hour - 8) / 24 * 2 * math.pi) + d, 1))
            hourly["precipitation_probability"].append(8 if hour < 14 else 22)
            hourly["precipitation"].append(0.0)
            hourly["weather_code"].append(1)
            hourly["cloud_cover"].append(10)
    return {"hourly": hourly}


def fetch_weather(lat: float, lon: float, days: int) -> dict:
    data = get_json(WEATHER_API, {
        "latitude": lat, "longitude": lon, "timezone": "Australia/Perth",
        "forecast_days": days,
        "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code,cloud_cover",
    })
    if not isinstance(data, dict) or not data.get("hourly", {}).get("time"):
        raise ValueError("Weather provider returned no hourly forecast")
    return data


def fetch_holidays(years: set[int]) -> dict[str, str]:
    found = {}
    for year in sorted(years):
        data = get_json(HOLIDAYS_API.format(year=year))
        if not isinstance(data, list):
            raise ValueError("Holiday provider returned an unexpected response")
        for item in data:
            if not isinstance(item, dict):
                continue
            regions = item.get("subdivisionCodes") or item.get("counties") or []
            if not (item.get("nationalHoliday", item.get("global", False)) or "AU-WA" in regions):
                continue
            types = item.get("holidayTypes") or item.get("types") or []
            # Observances alone are not assumed to create a day off.
            if types and "Public" not in types:
                continue
            when = str(item.get("date", ""))[:10]
            if when:
                found[when] = str(item.get("name") or "Public holiday")
    return found


def extract_event_list(response: object) -> list:
    if isinstance(response, list):
        return response
    if isinstance(response, dict):
        for key in ("events", "results", "items", "data"):
            value = response.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict) and isinstance(value.get("events"), list):
                return value["events"]
    raise ValueError("Events feed returned an unexpected response")


def event_time(event: dict) -> tuple[str, int | None]:
    raw = str(event.get("start") or "")
    if raw:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.tzinfo:
                parsed = parsed.astimezone(AWST)
            return parsed.date().isoformat(), parsed.hour
        except ValueError:
            pass
    day = str(event.get("starts_on") or "")[:10]
    hour = None
    time_string = str(event.get("start_time") or "")
    if time_string:
        try:
            hour = int(time_string.split(":", 1)[0])
            if hour < 0 or hour > 23:
                hour = None
        except ValueError:
            pass
    return day, hour


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r1, r2 = math.radians(lat1), math.radians(lat2)
    dr, dl = r2-r1, math.radians(lon2-lon1)
    a = math.sin(dr/2)**2 + math.cos(r1)*math.cos(r2)*math.sin(dl/2)**2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def event_nearby(item: dict, lat: float, lon: float, radius: float) -> bool:
    venue = item.get("venue") or {}
    if not isinstance(venue, dict):
        return True  # unknown location, assume metro; use a smaller index effect
    point = venue.get("location") or venue.get("coordinates") or {}
    if not isinstance(point, dict):
        point = {}
    y = venue.get("latitude", venue.get("lat", point.get("latitude", point.get("lat"))))
    x = venue.get("longitude", venue.get("lon", venue.get("lng", point.get("longitude", point.get("lon", point.get("lng"))))))
    if y is None or x is None:
        return True
    try:
        return distance_km(lat, lon, float(y), float(x)) <= radius
    except (TypeError, ValueError):
        return True


def fetch_events(start: date, end: date, lat: float, lon: float, radius: float) -> list[dict]:
    response = get_json(PERTH_FEED, {"from": start.isoformat(), "to": end.isoformat(), "limit": 200})
    raw = extract_event_list(response)
    events = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict) or not event_nearby(item, lat, lon, radius):
            continue
        day, hour = event_time(item)
        if not day or not (start.isoformat() <= day <= end.isoformat()):
            continue
        uid = str(item.get("id") or (item.get("title"), day, hour))
        if uid in seen:
            continue
        seen.add(uid)
        venue = item.get("venue") or {}
        types = item.get("types") or []
        if isinstance(types, str):
            types = [types]
        url = str(item.get("url") or "")
        if not url.startswith("https://headliner.guide/"):
            url = "https://headliner.guide/perth"
        events.append({"date": day, "hour": hour,
                       "title": str(item.get("title") or "Perth event")[:130],
                       "venue": str(venue.get("name") or "Perth area")[:90] if isinstance(venue, dict) else "Perth area",
                       "types": [str(t) for t in types], "url": url})
    return events


def is_school_break(day: date) -> bool | None:
    terms = SCHOOL_TERMS.get(day.year)
    if terms is None:
        return None
    return not any(date.fromisoformat(a) <= day <= date.fromisoformat(b) for a, b in terms)


def seasonal_boost(day: date, hour: int, context: str) -> int:
    if not 9 <= hour <= 19:
        return 0
    if day.month == 12 and 19 <= day.day <= 24:
        return {"general": 7, "shopping": 17, "outdoors": 1, "nightlife": 2}[context]
    if day.month == 12 and 26 <= day.day <= 29:
        return {"general": 5, "shopping": 11, "outdoors": 0, "nightlife": 0}[context]
    return 0


def weather_adjust(context: str, temp: float | None, pop: float | None,
                   rain: float | None, cloud: float | None) -> tuple[int, list[str]]:
    if temp is None:
        return 0, ["Weather unavailable: no weather adjustment"]
    diff = 0
    reasons = []
    wet = (pop is not None and pop >= 65) or (rain is not None and rain >= 0.6)
    if context == "outdoors":
        if 18 <= temp <= 30:
            diff += 9
            reasons.append("Comfortable weather draws people outdoors +9")
        elif temp >= 37:
            diff -= 18
            reasons.append("Extreme heat discourages outdoor crowds −18")
        elif temp >= 33:
            diff -= 9
            reasons.append("Hot weather discourages outdoor crowds −9")
        elif temp <= 13:
            diff -= 8
            reasons.append("Cold weather discourages outdoor crowds −8")
        if wet:
            diff -= 19
            reasons.append("Rain risk discourages outdoor crowds −19")
        if cloud is not None and cloud >= 85 and not wet:
            diff -= 3
    elif context == "shopping":
        if temp >= 35:
            diff += 5
            reasons.append("Hot weather may push errands indoors +5")
        if wet:
            diff += 3
            reasons.append("Wet weather may favour indoor venues +3")
    elif context == "nightlife":
        if wet:
            diff -= 5
            reasons.append("Rain may reduce late-night activity −5")
    else:
        if wet:
            diff -= 7
            reasons.append("Rain risk discourages casual outings −7")
        elif 19 <= temp <= 29:
            diff += 4
            reasons.append("Pleasant weather encourages outings +4")
        elif temp >= 37:
            diff -= 7
            reasons.append("Extreme heat discourages outings −7")
    return diff, reasons


def event_adjust(context: str, day: date, hour: int, events: list[dict]) -> tuple[int, list[str]]:
    active = []
    for event in events:
        if event["date"] != day.isoformat() or event["hour"] is None:
            continue
        # Conservatively model a four-hour local effect, 1 hour before start.
        if hour not in range(max(0, event["hour"] - 1), min(24, event["hour"] + 3)):
            continue
        active.append(event)
    if not active:
        return 0, []
    if context == "outdoors":
        strength = 2
    elif context == "nightlife":
        strength = 8
    else:
        strength = 4
    boost = min(16, strength * len(active))
    return boost, [f"{len(active)} listed Perth event(s) near this time +{boost}"]


def score_hour(day: date, hour: int, context: str, weather: dict,
               holiday: str | None, school_break: bool | None,
               events: list[dict]) -> dict:
    weekend = day.weekday() >= 5
    base = (WEEKEND_CURVES if weekend else WEEKDAY_CURVES)[context][hour]
    score = base
    reasons = [f"{'Weekend' if weekend else 'Weekday'} {CONTEXT_TITLES[context].lower()} pattern: {base}"]
    if holiday:
        adjustment = {"general": -9, "shopping": -14, "outdoors": 7, "nightlife": 0}[context]
        score += adjustment
        if adjustment:
            reasons.append(f"{holiday} ({adjustment:+d})")
    if school_break:
        adjustment = {"general": 6, "shopping": 9, "outdoors": 7, "nightlife": 1}[context]
        score += adjustment
        reasons.append(f"WA school holidays +{adjustment}")
    extra = seasonal_boost(day, hour, context)
    if extra:
        score += extra
        reasons.append(f"Christmas/Boxing Day seasonal shopping +{extra} (heuristic)")
    weather_delta, notes = weather_adjust(context, weather.get("temp"), weather.get("pop"),
                                          weather.get("rain"), weather.get("cloud"))
    score += weather_delta
    reasons.extend(notes)
    event_delta, notes = event_adjust(context, day, hour, events)
    score += event_delta
    reasons.extend(notes)
    return {"score": min(100, max(0, round(score))), "reasons": reasons}


def rows_from_weather(data: dict, start: date, days: int) -> dict[str, dict[int, dict]]:
    result = {(start + timedelta(days=d)).isoformat(): {} for d in range(days)}
    hourly = data.get("hourly") or {}
    keys = {"temp": "temperature_2m", "pop": "precipitation_probability",
            "rain": "precipitation", "cloud": "cloud_cover"}
    for i, ts in enumerate(hourly.get("time", [])):
        try:
            day_string, hour_string = str(ts).split("T", 1)
            hour = int(hour_string[:2])
        except (ValueError, IndexError):
            continue
        if day_string not in result or not 0 <= hour <= 23:
            continue
        record = {}
        for field, key in keys.items():
            values = hourly.get(key, [])
            try:
                record[field] = float(values[i]) if values[i] is not None else None
            except (IndexError, ValueError, TypeError):
                record[field] = None
        result[day_string][hour] = record
    return result


def build_report(now: datetime, label: str, lat: float, lon: float, days: int,
                 weather: dict, holidays: dict[str, str], events: list[dict],
                 warnings: list[str], demo: bool) -> dict:
    first = now.date()
    weather_rows = rows_from_weather(weather, first, days)
    result_days = []
    for offset in range(days):
        day = first + timedelta(days=offset)
        day_name = day.isoformat()
        school_break = is_school_break(day)
        holiday = holidays.get(day_name)
        records = []
        for hour in range(24):
            met = weather_rows[day_name].get(hour, {"temp": None, "pop": None, "rain": None, "cloud": None})
            scores = {context: score_hour(day, hour, context, met, holiday, school_break, events)
                      for context in CONTEXTS}
            records.append({"hour": hour, "weather": met, "scores": scores})
        result_days.append({"date": day_name, "label": day.strftime("%A %d %B"),
                            "holiday": holiday, "schoolBreak": school_break,
                            "hours": records, "events": [e for e in events if e["date"] == day_name]})
    return {"location": label, "lat": round(lat, 4), "lon": round(lon, 4),
            "updated": now.strftime("%a %d %b %Y, %I:%M %p AWST"),
            "generatedHour": now.hour, "demo": demo,
            "warnings": warnings, "contexts": CONTEXT_TITLES, "days": result_days}


HTML_TEMPLATE = r'''<!doctype html>
<html lang="en-AU"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Introvert Index</title>
<style>
:root{color-scheme:dark;font-family:Inter,Segoe UI,system-ui,Arial,sans-serif;--bg:#0b101b;--card:#131c2a;--muted:#99a9bc;--accent:#8df1be;--line:#283549}
*{box-sizing:border-box}body{margin:0;color:#edf4fb;background:radial-gradient(ellipse at 88% -15%,#23395c 0,transparent 42%),var(--bg)}
main{max-width:1110px;margin:auto;padding:34px 22px 65px}header{display:flex;justify-content:space-between;gap:14px;align-items:start;flex-wrap:wrap}
.eyebrow{font-size:12px;letter-spacing:.20em;font-weight:750;color:#8df1be}.title{font-size:clamp(32px,5vw,55px);margin:8px 0 3px;letter-spacing:-.06em;line-height:1.08}
.subtitle,.muted{color:var(--muted)}.subtitle{max-width:650px;line-height:1.6;margin:10px 0 17px}.metadata{text-align:right;font-size:12px;color:var(--muted);line-height:1.8}
.controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:20px 0 24px}.controls>div{display:flex;gap:7px;flex-wrap:wrap}
button{font:inherit;cursor:pointer}.pill{padding:9px 13px;border:1px solid #344257;border-radius:22px;background:#172337;color:#b6c7d8;font-size:13px}
.pill.active{background:#e0fff0;color:#11251c;border-color:#e0fff0;font-weight:750}.space{flex:1}.heading{font-size:13px;color:#a3b4c7;font-weight:650;letter-spacing:.02em}
.hero{display:grid;grid-template-columns:1.05fr 1.95fr;gap:16px}.panel{border:1px solid #28374d;background:linear-gradient(150deg,#172337,#111b29);border-radius:19px;padding:22px;box-shadow:0 12px 32px #03060b38}
.gauge{display:flex;align-items:center;justify-content:center;flex-direction:column;width:192px;height:192px;border-radius:50%;margin:18px auto 12px;position:relative;background:conic-gradient(var(--dynamic) 0% var(--percent),#2c394b var(--percent) 100%)}
.gauge:before{content:"";position:absolute;inset:14px;border-radius:50%;background:#162234}.number{position:relative;font-size:65px;font-weight:800;letter-spacing:-.07em;line-height:1}.unit{position:relative;font-size:13px;color:#a9b8ca}
.level{text-align:center;font-size:21px;font-weight:750}.caption{text-align:center;color:var(--muted);font-size:13px;margin-top:8px;line-height:1.5}
.chart-head{display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;justify-content:space-between;margin-bottom:17px}.chart-title{margin:0;font-size:23px;letter-spacing:-.03em}.small{font-size:12px;color:var(--muted)}
.chart{display:flex;align-items:end;gap:5px;border-bottom:1px solid #3d4b60;min-height:246px;padding:18px 0 0}
.bar-slot{height:224px;min-width:0;flex:1;position:relative;display:flex;align-items:end;justify-content:center;padding:0;border:0;background:transparent}
.bar{width:min(100%,24px);min-height:4px;border-radius:5px 5px 0 0;transition:height .25s;opacity:.88;background:var(--bar)}.bar-slot:hover .bar,.bar-slot.chosen .bar{opacity:1;filter:brightness(1.28)}
.bar-slot.chosen:after{content:"";position:absolute;top:-9px;width:6px;height:6px;background:#fff;border-radius:50%}
.chart-axis{display:flex;gap:5px;justify-content:space-between;margin:9px 0 12px;color:#94a5b9;font-size:11px}.chart-axis span{flex:1;text-align:center;min-width:0}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:11px;margin-top:20px}.metric{border-radius:13px;border:1px solid #344259;padding:12px;background:#0c1522}.metric strong{display:block;font-size:23px;margin:4px 0}.metric span{font-size:12px;color:var(--muted)}
.below{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:16px}.below h2{margin:0 0 12px;font-size:20px}.reason{border-top:1px solid #2c3a4e;padding:10px 0;color:#c9d5e5;font-size:13px;line-height:1.5}
.status{display:inline-block;border-radius:7px;background:#273448;padding:6px 10px;color:#c0d1df;font-size:12px;margin:0 5px 7px 0}
.event{border-top:1px solid #2c3a4e;padding:12px 0}.event a{color:#9edbff;text-decoration:none}.event .small{margin-top:5px}a{color:#a6d7ff}
.note{margin-top:18px;padding:13px 16px;background:#152238;border:1px solid #304363;border-radius:13px;color:#d2dfed;font-size:13px;line-height:1.6}
footer{padding-top:22px;color:#98aabb;font-size:12px;line-height:1.8}.legend{display:flex;gap:15px;flex-wrap:wrap;margin-top:12px;font-size:12px;color:#9faec2}.legend i{display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:5px}
@media(max-width:770px){.hero,.below{grid-template-columns:1fr}.metadata{text-align:left}.metrics{gap:6px}.metric{padding:10px}.metric strong{font-size:20px}.chart{gap:3px}.chart-axis{gap:3px}}
</style></head><body>
<main><header><div><div class="eyebrow">THE SOCIAL EXPOSURE FORECAST</div><h1 class="title">The Introvert Index <span aria-hidden="true">🛋️</span></h1>
<p class="subtitle">A scientific-looking estimate of how many humans might be outside. You have been warned.</p></div>
<div class="metadata" id="metadata"></div></header>
<div id="notice"></div><div class="controls"><div id="days" aria-label="Day"></div><div class="space"></div><div id="contexts" aria-label="Environment"></div></div>
<section class="hero"><article class="panel"><div class="heading" id="gauge-heading">PEOPLEYNESS</div><div class="gauge" id="gauge"><span class="number" id="main-score">—</span><span class="unit">/ 100</span></div>
<div class="level" id="level">Calculating social risk…</div><div class="caption" id="gauge-caption"></div></article>
<article class="panel"><div class="chart-head"><h2 class="chart-title" id="chart-title">Hourly human exposure</h2><span class="small">Click a bar for a tactical briefing</span></div>
<div class="chart" id="chart" role="group" aria-label="Hourly peopleyness"></div><div class="chart-axis" id="axis"></div>
<div class="legend"><span><i style="background:#58d5ab"></i> Quiet</span><span><i style="background:#f3c665"></i> Peopley</span><span><i style="background:#fc777d"></i> Dangerously social</span></div>
<div class="metrics"><div class="metric"><span>Best 2-hour escape window</span><strong id="quiet-time">—</strong><span id="quiet-score"></span></div>
<div class="metric"><span>Peak predicted activity</span><strong id="peak-time">—</strong><span id="peak-score"></span></div>
<div class="metric"><span>Daytime average (8–20)</span><strong id="average">—</strong><span>Estimated index / 100</span></div></div>
</article></section>
<section class="below"><article class="panel"><h2 id="detail-title">Why this score?</h2><div id="weather"></div><div id="reasons"></div></article>
<article class="panel"><h2>Social hazard intelligence</h2><div id="statuses"></div><div id="events"></div></article></section>
<div class="note">⚠️ <b>Model, not measurement.</b> This index uses assumed hourly activity patterns adjusted for forecast weather, WA school holidays, public holidays and some listed Perth events. It is not real pedestrian data, GPS tracking, venue occupancy or a validated prediction. Your local shops and suburb may be very different.</div>
<footer><div><a href="https://open-meteo.com/">Weather by Open-Meteo</a> · <a href="https://nagerholidays.com/">Public holidays by Nager.Holidays</a> · <a href="https://www.education.wa.edu.au/future-term-dates">WA public school term dates</a> · Events provided by <a href="https://headliner.guide/perth">Headliner.guide</a></div>
<div>Run the Python script again to refresh the file. School-term dates are embedded for 2026–2030 and should be checked annually. No personal tracking is used.</div></footer>
</main><script id="report-data" type="application/json">__DATA__</script><script>
'use strict';
const data=JSON.parse(document.getElementById('report-data').textContent);
let selectedDay=0, selectedContext='general', selectedHour=(data.generatedHour>=0&&data.generatedHour<24)?data.generatedHour:12;
const $=id=>document.getElementById(id);
function el(tag, text, cls){const item=document.createElement(tag); if(text!==undefined)item.textContent=text; if(cls)item.className=cls; return item;}
function hrs(n){return String(n).padStart(2,'0')+':00';}
function colour(score){return score<=25?'#58d5ab':score<=45?'#a5e2a4':score<=65?'#f3c665':score<=80?'#f29a65':'#fc777d';}
function level(score){if(score<=20)return 'Hermit heaven'; if(score<=40)return 'Socially survivable';if(score<=60)return 'Moderately peopley';if(score<=80)return 'Excessive humans';return 'ABORT MISSION';}
function createPills(){const days=$('days'),contexts=$('contexts');days.replaceChildren();contexts.replaceChildren();
  data.days.forEach((d,i)=>{const b=el('button',i===0?'Today':i===1?'Tomorrow':d.label.split(' ').slice(0,2).join(' '),'pill'+(i===selectedDay?' active':''));b.type='button';b.onclick=()=>{selectedDay=i;selectedHour=i===0?data.generatedHour:12;render()};days.append(b)});
  Object.entries(data.contexts).forEach(([key,value])=>{const b=el('button',value,'pill'+(key===selectedContext?' active':''));b.type='button';b.onclick=()=>{selectedContext=key;render()};contexts.append(b)});
}
function render(){createPills();const day=data.days[selectedDay], rows=day.hours, field=r=>r.scores[selectedContext].score;
  const practical=rows.filter(r=>r.hour>=8&&r.hour<=20);
  const quietWindows=practical.filter(r=>r.hour<=18).map(r=>({hour:r.hour,avg:(field(r)+field(rows[r.hour+1]))/2})).sort((a,b)=>a.avg-b.avg);
  const peak=practical.reduce((a,b)=>field(a)>field(b)?a:b);
  const avg=Math.round(practical.reduce((sum,r)=>sum+field(r),0)/practical.length);
  const chosen=rows[Math.max(0,Math.min(23,selectedHour))]; const score=field(chosen);
  $('main-score').textContent=score;$('gauge').style.setProperty('--percent',score+'%');$('gauge').style.setProperty('--dynamic',colour(score));
  $('level').textContent=level(score);$('gauge-heading').textContent='PEOPLEYNESS AT '+hrs(selectedHour);
  $('gauge-caption').textContent=`${day.label} · ${data.contexts[selectedContext]}`;
  $('chart-title').textContent='Hourly human exposure';
  $('quiet-time').textContent=hrs(quietWindows[0].hour)+'–'+hrs(quietWindows[0].hour+2);
  $('quiet-score').textContent='Avg '+Math.round(quietWindows[0].avg)+'/100 · 8am–8pm search';
  $('peak-time').textContent=hrs(peak.hour);$('peak-score').textContent='Index '+field(peak)+'/100';$('average').textContent=avg+'/100';
  const chart=$('chart'),axis=$('axis');chart.replaceChildren();axis.replaceChildren();
  rows.forEach(r=>{const b=el('button',undefined,'bar-slot'+(r.hour===selectedHour?' chosen':''));b.type='button';b.setAttribute('aria-label',hrs(r.hour)+' peopleyness '+field(r));b.title=hrs(r.hour)+' • '+field(r)+'/100';
    const bar=el('span',undefined,'bar');bar.style.height=Math.max(4,field(r)*2.14)+'px';bar.style.setProperty('--bar',colour(field(r)));b.append(bar);b.onclick=()=>{selectedHour=r.hour;render()};chart.append(b);
    axis.append(el('span',r.hour%3===0?String(r.hour).padStart(2,'0'):'',undefined));});
  $('detail-title').textContent='Why '+hrs(selectedHour)+' scores '+score;
  const w=chosen.weather;let weather='';if(w.temp!==null)weather+=Math.round(w.temp)+'°C';if(w.pop!==null)weather+=(weather?' · ':'')+Math.round(w.pop)+'% rain chance';
  $('weather').textContent=weather||'Hourly weather unavailable';
  $('weather').className='status'; const reasons=$('reasons');reasons.replaceChildren();chosen.scores[selectedContext].reasons.forEach(r=>reasons.append(el('div',r,'reason')));
  const status=$('statuses');status.replaceChildren();
  if(day.holiday)status.append(el('span','🎉 '+day.holiday,'status'));
  if(day.schoolBreak===true)status.append(el('span','🏫 WA public school holidays','status'));
  if(day.schoolBreak===null)status.append(el('span','⚠ School dates not available','status'));
  if(selectedDay===0)status.append(el('span','🕓 '+data.updated,'status'));
  const eventArea=$('events');eventArea.replaceChildren();eventArea.append(el('p',day.events.length?day.events.length+' listed metro event(s) in feed':'No events in the available feed (not a guarantee of an empty city)','small'));
  day.events.slice(0,7).forEach(e=>{const box=el('div',undefined,'event');const a=el('a',e.title);a.href=e.url;a.target='_blank';a.rel='noopener noreferrer';box.append(a);box.append(el('div',(e.hour===null?'Time unlisted':hrs(e.hour))+' · '+e.venue,'small'));eventArea.append(box)});
}
$('metadata').textContent=data.location+' · '+data.lat.toFixed(3)+', '+data.lon.toFixed(3)+'\nGenerated '+data.updated;
$('metadata').style.whiteSpace='pre-line';
if(data.demo||data.warnings.length){const box=$('notice');box.className='note';box.style.marginTop='16px';box.textContent=(data.demo?'DEMO DATA — weather is simulated. This is a design preview, not a live forecast. ':'')+data.warnings.join(' · ');}
render();
</script></body></html>'''


def generate_html(report: dict) -> str:
    # Do not allow the serialized data to terminate its HTML <script> element.
    payload = json.dumps(report, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return HTML_TEMPLATE.replace("__DATA__", payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a graphical Introvert Index for Perth / WA")
    parser.add_argument("--location", default="Perth", help="WA suburb or town (default: Perth)")
    parser.add_argument("--lat", type=float, help="Latitude, e.g. -32.15 (use with --lon)")
    parser.add_argument("--lon", type=float, help="Longitude, e.g. 116.02 (use with --lat)")
    parser.add_argument("--days", type=int, default=3, choices=range(1, 8), metavar="1-7", help="Forecast days, 1–7")
    parser.add_argument("--radius", type=float, default=25, help="Event radius in km, where coordinates are provided")
    parser.add_argument("--output", default="introvert_index.html", help="HTML output path")
    parser.add_argument("--no-open", action="store_true", help="Don't open browser automatically")
    parser.add_argument("--demo", action="store_true", help="Use sample weather and omit network requests")
    args = parser.parse_args(argv)
    if (args.lat is None) != (args.lon is None):
        parser.error("--lat and --lon must be supplied together")
    if args.radius <= 0:
        parser.error("--radius must be positive")
    now = datetime.now(AWST)
    label = args.location
    lat, lon = PERTH
    warnings = []
    if args.lat is not None:
        lat, lon = args.lat, args.lon
        if args.location == "Perth":
            label = "Custom coordinates"
    elif args.location.strip().lower() not in ("perth", "perth wa", "perth, wa") and not args.demo:
        try:
            label, lat, lon = geocode(args.location)
        except (ValueError, OSError, TimeoutError) as e:
            print(f"Location error: {e}", file=sys.stderr)
            return 2
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        parser.error("Invalid latitude / longitude")
    in_perth = distance_km(lat, lon, *PERTH) <= 85
    if args.demo:
        weather = demo_weather(now.date(), args.days)
        holidays = {}
        events = []
    else:
        try:
            weather = fetch_weather(lat, lon, args.days)
            print("Weather: live forecast loaded")
        except (OSError, TimeoutError, ValueError, KeyError) as e:
            weather = {}
            warnings.append(f"Live weather unavailable ({type(e).__name__}); showing time-based estimates only")
        try:
            years = {(now.date() + timedelta(days=x)).year for x in range(args.days)}
            holidays = fetch_holidays(years)
            print(f"Holidays: fetched for {sorted(years)}")
        except (OSError, TimeoutError, ValueError) as e:
            holidays = {}
            warnings.append("WA public holiday feed unavailable; holiday adjustments omitted")
        if in_perth:
            try:
                events = fetch_events(now.date(), now.date() + timedelta(days=args.days-1), lat, lon, args.radius)
                print(f"Events: {len(events)} in public Perth events feed")
            except (OSError, TimeoutError, ValueError) as e:
                events = []
                warnings.append("Perth event feed unavailable; event adjustments omitted")
        else:
            events = []
            warnings.append("Outside metro Perth: no city events feed applied")
    if any((now.date() + timedelta(days=x)).year not in SCHOOL_TERMS for x in range(args.days)):
        warnings.append("WA school term dates not included for this year")
    report = build_report(now, label, lat, lon, args.days, weather, holidays, events, warnings, args.demo)
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(generate_html(report), encoding="utf-8")
    print(f"Dashboard saved to {output}")
    for warning in warnings:
        print("WARNING:", warning)
    if not args.no_open:
        webbrowser.open(output.as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
