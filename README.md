# 🚂 Odenwald Monitor

Real-time train delay and weather monitoring for the Odenwaldbahn (Hessische Odenwaldbahn), operated by VIAS GmbH on behalf of RMV. Covers all 30 stations on the RE80, RB81, RB82, RE85 and RB86 lines between Frankfurt/Darmstadt, Hanau and Eberbach.

Built as a personal home-server project. Live map with departure times, delay indicators, weather conditions and risk scoring per station.

---

## Screenshot
![ Map view with station markers coloured by delay status, popup with next departures and weather sidebar](odenwald-monitor.jpg)

---

## Stack

- **Backend:** Python 3 — `scheduler.py` fetches train and weather data every 10 minutes and writes JSON to `data/`
- **Frontend:** Single-file `index.html` — Leaflet.js map, no framework, no build step
- **Weather:** [Bright Sky API](https://brightsky.dev/) (free, DWD data, no credentials needed)
- **Train data:** [DB Timetables API](https://developers.deutschebahn.com/db-api-marketplace/apis/product/timetables) (free tier, requires registration)
- **Server:** Runs as a `screen` session on a home Ubuntu server, serves the frontend via Python's built-in HTTP server

---

## Setup

### 1. Clone and install

```bash
git clone https://github.com/iliya-radulov/odenwald-monitor
cd odenwald-monitor
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
mkdir logs
```

### 2. Get DB API credentials

Register at [DB API Marketplace](https://developers.deutschebahn.com/db-api-marketplace/) and subscribe to the **Timetables** API (free). Save your credentials:

```bash
# .env
DB_CLIENT_ID=your_client_id
DB_CLIENT_SECRET=your_client_secret
RUN_MODE=scheduled
PORT=8080
# HOST=0.0.0.0   # only if other devices must reach the dashboard; default 127.0.0.1 (this computer only)
```

`.env` is in `.gitignore` — never commit it. The built-in web server only hands out the dashboard files
(`index.html`, `status.html`, `stations.json`, `data/*.json`); `.env`, the source and the logs are never served.

### 3. Run

```bash
source venv/bin/activate
python3 scheduler.py
```

The scheduler starts a built-in HTTP server (default port 8080, auto-increments if in use) and fetches data immediately, then every 10 minutes. Open `http://localhost:8080` in your browser.

### To run persistently on a server

```bash
screen -dmS odenwald bash -c 'cd /path/to/odenwald-monitor && source venv/bin/activate && python3 scheduler.py'
```

Reattach with `screen -r odenwald`. Detach with `Ctrl+A` then `D`.

---

## Data sources

### Train data — DB Timetables API

The DB Timetables API uses a two-call pattern per station per hour:

1. `GET /plan/{eva}/{YYMMDD}/{HH}` — planned timetable as XML
2. `GET /fchg/{eva}` — real-time changes overlay (delays, cancellations) as XML

These are merged by trip ID to compute actual delay in minutes. Auth is via `DB-Client-Id` and `DB-Api-Key` headers.

**Critical XML parsing note** (learned the hard way):

```python
# WRONG — matches <s> elements anywhere in the document tree
for s in plan_root.findall('//s'):

# CORRECT — direct children of root only
for s in plan_root.findall('./s'):
```

**Line name location:** The line name (e.g. `RB82`, `RE80`) is in `dp.get('l')` on the departure element — **not** in `tl.get('n')` which is a trip number (e.g. `25187`). VIAS trains appear with `c='VIA'` in the `tl` element but `dp.get('l')` correctly returns `RB82` etc.

### Weather data — Bright Sky API

```
GET https://api.brightsky.dev/current_weather?lat={lat}&lon={lon}
```

No credentials needed. Without a `units` parameter Bright Sky answers in its default (DWD) units: temperature in
**°C**, wind and gusts in **km/h**, precipitation in mm, visibility in m. (An earlier version of this README
claimed SI units with wind in m/s; that was wrong. A request on 28 Nov 2026 returned `temperature: -1.3`, which an
SI answer would give in Kelvin.)

Wind risk thresholds in km/h (`WIND_STRONG_KMH`, `WIND_STORM_KMH` in `scheduler.py`):
- `> 40 km/h` — strong wind
- `> 60 km/h` — storm force

---

## Weather risk (the coloured ring around a station)

The ring around a station marker shows a **weather risk for the current conditions at the nearest DWD weather
station** (green = low, orange = medium, red and dashed = high). It is **not a forecast**: Bright Sky's
`current_weather` returns what was measured, and `precipitation_60` is the rain that fell in the **last 60 minutes**.

`scheduler.py` adds points for each condition (see `fetch_weather`):

| Condition at the weather station | Points |
|---|---|
| More than 0.5 mm of rain in the last 60 min | +2 |
| More than 2 mm in the last 60 min (in addition) | +2 |
| Condition contains "snow" or "ice" | +3 |
| Mean wind of the last 60 min above 40 km/h | +2 |
| Above 60 km/h (in addition) | +2 |
| Condition contains "fog" or "mist" | +1 |
| Temperature below −5 °C | +2 |

**low** = 0–2 points, **medium** = 3–4, **high** = 5 or more. So light rain alone (0.5–2 mm/h) stays *low*,
heavy rain (> 2 mm/h) is *medium*, and *high* needs a combination, for example heavy rain with strong wind, or snow
with frost. The score and the level are written to `data/weather.json` (`risk_score`, `risk_level`).

---

## Known issues and dead ends

This section documents what was tried so others don't repeat the same work.

### Dead API endpoints

**`v6.db.transport.rest`** — this community HAFAS proxy was the original data source. It is deprecated and returns 503 on most requests. Do not use.

**marudor.de IRIS API** (`https://marudor.de/api/iris/v2/abfahrten/{eva}`) — returns real IRIS data but uses a self-signed SSL certificate that Python rejects. Worked around with `verify=False`, but returned 404 for most Odenwaldbahn stations anyway. Not worth pursuing.

### EVA ID collisions — the biggest headache

The DB Timetables API identifies stations by **EVA number** (a numeric station ID). Many EVA IDs in commonly referenced lists (including Google results and various open datasets) are **wrong for Odenwaldbahn stations** — they collide with entirely different stations elsewhere in Germany.

Examples of what wrong EVA IDs return:
- `8006659` (intended: Bad König Zell) → trains for Zieverich near Cologne
- `8004128` (intended: Höchst Mümling-Grumbach) → München Donnersbergerbrücke
- `8003290` (intended: Groß-Umstadt Klein-Umstadt) → Kirchseeon in Bavaria
- `8003554` (intended: Langstadt) → Langlau in Bavaria

**Root cause:** EVA IDs are not globally unique — they can be reused or reassigned. The IDs that circulate in open datasets and even Google results appear to be outdated or from a different DB system version.

**What was tried to fix this:**

1. **DB StaDa (Station Data) API** — queried by EVA ID to verify name and coordinates. Confirmed which IDs are wrong (names and coords 100–300 km off). However, the API's coordinate search parameters (`latitude`/`longitude`) return 400 errors, and it only covers staffed stations — 13 of 30 Odenwaldbahn stations are unstaffed halts not in StaDa at all. Also limited to 1 call/day per key.

2. **DB Timetables `/station/{name}` search** — works for some stations but not all. Many smaller halts return no results. Found correct EVA IDs for about half the broken stations this way.

3. **DBF finalrewind JSON API** — `https://dbf.finalrewind.org/{name}.json` — useful for verifying station names but does not return EVA IDs in a stable field in the JSON response.

4. **Google / open datasets** — provided a reference list but some IDs in that list are also wrong. Cross-referencing multiple sources was necessary.

**Municipality renames (2018):** Several stations were renamed when smaller municipalities merged into the city of Oberzent:
- `Beerfelden Hetzbach` → `Oberzent-Hetzbach`
- `Hesseneck Schöllenbach` → `Oberzent-Schöllenbach`
- `Hesseneck Kailbach` → `Oberzent-Kailbach`

Old names may still work in some APIs but not others.

**Current state:** `stations.json` uses the IDs from the table below (the corrected set; the earlier, partly wrong
list was removed). The map marker coordinates were always correct. If a station still shows `⚠️ Fallback (simulated)`
in the sidebar after a scheduler run, its ID is probably still wrong for the DB Timetables API: the log then says
`Using fallback data for <station>`. The fallback to simulated data keeps the UI filled in that case.

**Verified correct EVA IDs** (as of August 2026, cross-referenced across DB Timetables API, StaDa, and DBF):

| Station | EVA |
|---|---|
| Frankfurt (Main) Hbf | 8000105 |
| Darmstadt Hbf | 8000068 |
| Darmstadt Nord | 8001375 |
| Darmstadt Ost | 8001362 |
| Darmstadt TU-Lichtwiese | 8001351 |
| Mühltal | 8004350 |
| Ober-Ramstadt | 8004497 |
| Reinheim (Odenw) | 8004975 |
| Otzberg Lengfeld | 8003641 |
| Groß-Umstadt Wiebelsbach | 8000384 |
| Groß-Umstadt Mitte | 8002447 |
| Groß-Umstadt Klein-Umstadt | 8003290 |
| Babenhausen Langstadt | 8003554 |
| Babenhausen (Hess) | 8000018 |
| Mainhausen Zellhausen | 8003831 |
| Seligenstadt (Hess) | 8000340 |
| Hainburg Hainstadt | 8002531 |
| Hanau Klein-Auheim | 8003281 |
| Hanau Hbf | 8000150 |
| Höchst Hetschbach | 8002778 |
| Höchst (Odenw) | 8000288 |
| Höchst Mümling-Grumbach | 8004125 |
| Bad König Zell | 8006643 |
| Bad König | 8000742 |
| Michelstadt | 8004017 |
| Erbach (Odenw) | 8001804 |
| Oberzent-Hetzbach | 8002781 |
| Oberzent-Schöllenbach | 8005417 |
| Oberzent-Kailbach | 8003159 |
| Eberbach | 8001715 |

> ⚠️ If you find these are still wrong for some stations, please open an issue. DB data quality on minor regional halts is inconsistent across their own APIs.

### Fallback data

When the API fails or returns 0 matching departures, `scheduler.py` generates realistic simulated delay data based on statistical patterns (70% on time, 20% slight delay, 10% moderate). This is clearly flagged in the UI with `⚠️ Fallback (simulated)` in the station sidebar.

---

## Project structure

```
odenwald-monitor/
├── scheduler.py      # Backend: data fetching, weather, HTTP server
├── index.html        # Frontend: Leaflet map, popups, sidebar
├── stations.json     # Station list with EVA IDs, coordinates, lines
├── requirements.txt  # Python dependencies
├── LICENSE           # MIT
├── run.sh            # Optional startup script
├── .env              # Credentials (not in repo)
├── data/
│   ├── delays.json   # Generated: current delay data per station
│   ├── weather.json  # Generated: current weather per station
│   └── lines.json    # Generated: aggregated line data
└── logs/
    └── scheduler.log # Runtime log
```

---

## Lines covered

| Line | Route | Operator |
|---|---|---|
| RE80 | Frankfurt Hbf – Darmstadt – Erbach | VIAS |
| RB81 | Darmstadt Hbf – Eberbach | VIAS |
| RB82 | Frankfurt Hbf – Eberbach (via Darmstadt Nord) | VIAS |
| RE85 | Frankfurt Hbf – Erbach (via Hanau) | VIAS |
| RB86 | Hanau Hbf – Groß-Umstadt Wiebelsbach | VIAS |

---

## License

MIT — do whatever you want with it. If you fix the EVA IDs, please share!
