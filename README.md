# The Introvert Index — Perth edition

A tongue-in-cheek, **transparent forecast estimate** of how "peopley" a day is likely to be. It is not a crowd-counting system.

## Run on Windows

1. Unzip the package into a folder and double-click **`Run_Introvert_Index.cmd`**. Keep the files together.
2. The launcher looks for a **working Python 3.10+ installation** (including the `py` launcher). It ignores a nonfunctional Microsoft Store `python` alias.
3. **If no suitable Python is found**, it asks permission to install the current stable Python **3.15** via Windows Package Manager (`winget`). WinGet automatically obtains the latest patch release in that branch (3.15.3 as of 23 December 2026). This is a per-user installation, with no admin rights normally required. Internet access is necessary.
4. Once Python is available, the script fetches fresh public data, writes `introvert_index.html` and opens it in your default web browser.
5. Run the CMD file again whenever you want to refresh the forecast. No `pip` installs, accounts, API keys or paid data are required.

**Already have Python?** The launcher reuses any functioning Python 3.10 or newer and does **not** silently replace or upgrade your existing Python. If you specifically want to upgrade Python, use Windows Package Manager separately. For a manual install, see [official Python Windows downloads](https://www.python.org/downloads/windows/).

**If installation fails:** Check that `winget` is available (Windows 11's App Installer includes it), that your network allows the downloads, and that user installs are not blocked by policy. The launcher reports the failure rather than pretending it worked. You can install Python manually and rerun the CMD file. Corporate-managed PCs may restrict software installation.

The initial location is **Perth, WA**; it **does not detect your exact location** or use GPS.

## Custom location / options

From Command Prompt in the unpacked folder:

```bat
Run_Introvert_Index.cmd --location "Armadale" --days 5

REM If Python is already installed, direct invocation is also supported:
py -3 introvert_index.py --location "Armadale" --days 5
py -3 introvert_index.py --lat -32.15 --lon 116.02 --location "My suburb"
py -3 introvert_index.py --days 3 --no-open
py -3 introvert_index.py --demo
```

Or drag arguments onto the CMD shortcut (or add them to a shortcut's Target field). `--location` uses Open-Meteo geocoding restricted to Western Australia; if your suburb is missing, use `--lat` and `--lon`. Events are only included in the Perth metro area and event distance filtering is applied where venue coordinates exist.

## Sources

- [Open-Meteo Forecast API](https://open-meteo.com/en/docs): Hourly weather for the selected coordinates, free for personal/non-commercial use. [Geocoding](https://open-meteo.com/en/docs/geocoding-api).
- [Nager.Holidays v4](https://nagerholidays.com/): Public holidays, filtered to Australia-wide / Western Australian days where provided. Regional caveats apply.
- [WA Department of Education](https://www.education.wa.edu.au/future-term-dates): Public school terms for 2026–2030, embedded from published dates. Check before using beyond these years, or for individual schools.
- [Headliner.guide Perth JSON feed](https://headliner.guide/perth/feeds): Some Perth venue events; coverage is incomplete. **Events provided by [Headliner.guide](https://headliner.guide/perth).** Their terms require attribution and links to their event pages, included in the dashboard.

## What the 0–100 index means

`0–20` Hermit heaven; `21–40` Socially survivable; `41–60` Moderately peopley; `61–80` Excessive humans; `81–100` ABORT MISSION.

Separate curves are estimated for general activity, shops, outdoor spaces and nightlife. A weekday/weekend baseline is adjusted by forecast weather, public/school holidays, Christmas shopping and listed events. The component values are visible by clicking a chart bar. "Best 2-hour escape window" uses daytime hours between 8 AM and 8 PM. Adjust the constants in `WEEKDAY_CURVES`, `WEEKEND_CURVES` or the scoring functions to tune for your suburb.

**Important limitations:** Actual crowd density is not available from these feeds. The model is intentionally heuristic and not trained or calibrated against pedestrian counts. The Headliner feed is incomplete and an empty result does not mean there are no events. Local roadworks, train cancellations, retail sales, beaches, crowds at a particular shopping centre, etc., are not directly measured. Failed feeds are identified in the dashboard rather than silently faked. The optional `--demo` uses **fabricated weather data**, explicitly labelled as such, for testing the visualisation offline.

The HTML file is self-contained and functions offline after generation; it does not refresh itself. If you keep showing the event listings, **rerun the script at least daily** and discard stale copies, in line with the event feed terms. Python makes the web requests whenever you run it. The script does not track your device or upload your personal data.
