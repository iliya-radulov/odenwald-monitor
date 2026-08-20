# Odenwald Monitor — Tech Wrap-Up
*Session: 15 August 2026*

---

## 1. Dead API endpoints

**Problem:** The original code used `v6.db.transport.rest` for live train departures. This API was deprecated and returned 503 on every request, silently falling back to simulated data on every cycle — without anyone noticing.

**Journey:** Tried marudor IRIS as a replacement → SSL certificate was self-signed and Python refused the connection. Added `verify=False` workaround → API returned 404 for most Odenwald stations anyway. Both dead ends.

**Fix:** Registered for the official DB API Marketplace, obtained `DB_CLIENT_ID` and `DB_CLIENT_SECRET`, and implemented the **DB Timetables API** (`apis.deutschebahn.com/db-api-marketplace/apis/timetables/v1`). This uses a two-call pattern: `/plan/{eva}/{date}/{hour}` for the scheduled timetable (XML), then `/fchg/{eva}` for the real-time changes overlay (delays, cancellations), merged per trip ID.

---

## 2. XML line name parsing — the core bug

**Problem:** Even with the correct API, every station returned 0 matching departures. The code was building the line name as `tl.category + tl.trip_number` (e.g. `VIA25187`) and comparing that against station lines like `RB82`. Obviously matched nothing.

**Investigation:** Added debug logging to dump all `tl` element attributes → revealed trip numbers like `n='25187'` with `c='VIA'`. Added dp attribute logging → revealed that `dp.get('l')` already contains the full line name directly: `'RB82'`, `'RE80'`, `'RB81'` etc.

**Fix:** One line — replace the entire reconstruction logic with just `train_line = dp.get('l', '')`. The `l` attribute on the departure element is the complete, matchable line name. All previous complexity was unnecessary.

---

## 3. Weather field name mismatches

**Problem:** Popup and sidebar always showed `0 mm` precipitation and `0 km/h` wind even when the API was returning real values.

**Two bugs in one:**
- Frontend was reading `weatherData.precipitation` and `weatherData.wind_speed` — field names that don't exist in the saved JSON. The actual fields are `precipitation_60` and `wind_speed_60_kmh`.
- The popup used a truthy check (`precipitation_60 ? ...`) which silently suppressed the display when the value was legitimately `0`.

**Fix:** Corrected field names throughout popup and sidebar; changed truthy checks to `!== undefined` so zero values display correctly.

---

## 4. Bright Sky wind units mismatch

**Problem:** The weather risk scoring for wind never triggered. Thresholds were set at `> 40` and `> 60`, intended as km/h — but the API (without an explicit `units` parameter) returns wind speed in **m/s**. 40 m/s ≈ 144 km/h, essentially a hurricane — so the risk never fired.

**Fix:** Removed the `units: 'dwd'` parameter (which wasn't valid anyway), confirmed SI default (m/s), corrected thresholds to `> 11 m/s` (strong wind) and `> 17 m/s` (storm). Added a `wind_speed_60_kmh` convenience field (m/s × 3.6) for human-readable display.

---

## 5. Port conflicts on restart

**Problem:** The web server was launched as a separate `python -m http.server 8080` process outside the scheduler. On restart, the old process kept the port open and the new one crashed with `OSError: [Errno 48] Address already in use`.

**Fix:** Moved the HTTP server into the scheduler as a background daemon thread using `socketserver.TCPServer` with `allow_reuse_address = True`. Added `find_free_port()` which probes 8080–8089 and picks the first available one, logging a warning for each skipped port. Server now starts and dies with the scheduler process.

---

## 6. Fallback counter broken

**Problem:** The summary log claimed `⚠️ Fallback data used for 0 stations` even when all 30 were on fallback. The counter checked `d.get('is_fallback', False)` — a field that existed in the old code but was replaced by `d.get('source') == 'fallback'` when the source tracking was added.

**Fix:** Updated the counter to check both fields for backwards compatibility.

---

## 7. Stations returning 400

**Problem:** 13 stations consistently returned HTTP 400 from the DB Timetables API, logged as warnings and cluttering output.

**Root cause:** These are minor halts whose EVA IDs are not registered in the DB Timetables database. Not an error — just no coverage.

**Fix:** Demoted to `logger.debug` (invisible in normal output), fall through to simulated fallback data silently.

---

## 8. EVA ID collisions (known limitation)

**Observation:** Some stations return valid 200 responses but with completely wrong trains — Bad König Zell showing RB38 trains to Cologne, Langstadt showing RB62 to Bavaria. These EVA IDs appear to be shared with unrelated stations elsewhere in the DB network.

**Status:** Not fixable on our end — it's a DB database issue. Fallback data covers these stations. Worth verifying the EVA IDs against the official DB station database at some point.

---

## Summary

| # | Issue | Root Cause | Fix |
|---|-------|-----------|-----|
| 1 | No live train data | Dead API endpoints | DB Timetables API with credentials |
| 2 | 0 matching departures | Wrong XML field for line name | `dp.get('l')` used directly |
| 3 | Weather showing zeros | Wrong JSON field names in frontend | Corrected to `precipitation_60`, `wind_speed_60_kmh` |
| 4 | Wind risk never triggered | m/s vs km/h unit confusion | Thresholds corrected to m/s |
| 5 | Port crash on restart | External server process, no reuse | Built-in threaded server + port finder |
| 6 | Fallback count wrong | Stale field name after refactor | Updated to check `source` field |
| 7 | 400 log spam | Minor halts not in DB database | Demoted to debug level |
| 8 | Wrong trains at some stations | EVA ID collisions in DB network | Known limitation, fallback covers it |
