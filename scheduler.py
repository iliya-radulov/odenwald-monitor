#!/usr/bin/env python3
"""
Odenwald Train Delay & Weather Monitor
Fetches real-time delays from DB API and weather from Bright Sky
"""

import os
import json
import time
import logging
import sys
import random
from datetime import datetime
from pathlib import Path

import requests
import schedule
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging (logs/ is not in the repository, so create it)
Path('logs').mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/scheduler.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Constants
WIND_STRONG_KMH = 40     # wind risk: strong wind (mean wind of the last 60 min, km/h)
WIND_STORM_KMH = 60      # wind risk: storm force
STATIONS_FILE = 'stations.json'
DATA_DIR = Path('data')
DELAYS_FILE = DATA_DIR / 'delays.json'
WEATHER_FILE = DATA_DIR / 'weather.json'
LINES_FILE = DATA_DIR / 'lines.json'

# Ensure data directory exists
DATA_DIR.mkdir(exist_ok=True)

# DB Timetables API credentials (loaded from .env)
DB_CLIENT_ID     = os.getenv('DB_CLIENT_ID', '')
DB_CLIENT_SECRET = os.getenv('DB_CLIENT_SECRET', '')  # used as DB-Api-Key header
DB_API_BASE      = 'https://apis.deutschebahn.com/db-api-marketplace/apis/timetables/v1'

if not DB_CLIENT_ID or not DB_CLIENT_SECRET:
    # Will log a warning at startup but still run with fallback data
    _DB_CREDS_MISSING = True
else:
    _DB_CREDS_MISSING = False


def load_stations():
    """Load station data from JSON file"""
    try:
        with open(STATIONS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error(f"❌ {STATIONS_FILE} not found")
        sys.exit(1)
    except json.JSONDecodeError as e:
        logger.error(f"❌ Invalid JSON in {STATIONS_FILE}: {e}")
        sys.exit(1)


def _db_headers():
    """Auth headers for DB Timetables API"""
    return {
        'DB-Client-Id': DB_CLIENT_ID,
        'DB-Api-Key':   DB_CLIENT_SECRET,
        'Accept':       'application/xml',
    }


def fetch_delays_db_timetables(station):
    """
    Fetch real-time departures from DB Timetables API (primary source).
    The API works in two calls:
      1. GET /plan/{eva}/{date}/{hour}  → planned timetable (XML)
      2. GET /fchg/{eva}               → full changes overlay (delays, cancellations)
    We merge them to get actual delay minutes.
    """
    import xml.etree.ElementTree as ET

    if _DB_CREDS_MISSING:
        logger.warning("⚠️ DB credentials missing — skipping to fallback")
        return fetch_delays_fallback(station)

    try:
        eva   = station['eva_id']
        now   = datetime.now()
        date  = now.strftime('%y%m%d')   # YYMMDD
        hour  = now.strftime('%H')        # HH

        headers = _db_headers()

        # ── Step 1: planned timetable for current hour ──
        plan_url = f"{DB_API_BASE}/plan/{eva}/{date}/{hour}"
        logger.info(f"  🚂 DB Timetables plan for {station['name']} ({hour}h)...")
        r_plan = requests.get(plan_url, headers=headers, timeout=15)

        if r_plan.status_code == 400:
            # Station not in DB Timetables database — not an error, just no coverage
            logger.debug(f"  ℹ️ Station {station['name']} not in DB Timetables (400) — using fallback")
            return fetch_delays_fallback(station)

        if r_plan.status_code == 410:
            # 410 = no data for this station/time — not an error, just no service
            logger.info(f"  ℹ️ No timetable data for {station['name']} at {hour}h")
            return _empty_result(station, source='db_timetables')

        if r_plan.status_code in (401, 403):
            logger.error(f"❌ DB API auth failed ({r_plan.status_code}) — check credentials in .env")
            return fetch_delays_fallback(station)

        if r_plan.status_code not in (200, 206):
            logger.warning(f"⚠️ DB plan returned {r_plan.status_code} for {station['name']}, using fallback")
            return fetch_delays_fallback(station)

        plan_root = ET.fromstring(r_plan.content)

        # ── Step 2: full changes (delays & cancellations) ──
        fchg_url = f"{DB_API_BASE}/fchg/{eva}"
        r_fchg = requests.get(fchg_url, headers=headers, timeout=15)
        fchg_changes = {}

        if r_fchg.status_code == 200:
            fchg_root = ET.fromstring(r_fchg.content)
            # Build dict: trip-id → change element
            for s in fchg_root.findall('./s'):
                tid = s.get('id')
                if tid:
                    fchg_changes[tid] = s
        else:
            logger.debug(f"  fchg returned {r_fchg.status_code} for {station['name']} — continuing with plan only")

        # ── Merge plan + changes ──
        # Operator → category override for non-standard carriers on Odenwald lines
        # VIAS operates as 'VIA' but runs RE/RB services; line number is in dp 'l' attr
        OPERATOR_CATEGORY_MAP = {
            'R4':   None,   # VIAS — use dp 'l' to get line number, category from dp 'l' prefix
            'R4RH': None,   # VIAS Rhein-Main
        }

        delays = []
        for s in plan_root.findall('./s'):
            tid = s.get('id', '')

            tl = s.find('tl')
            if tl is None:
                continue

            # Planned departure
            dp = s.find('dp')
            if dp is None:
                continue

            category = tl.get('c', '')
            operator = tl.get('o', '')

            # dp 'l' contains the full line name directly e.g. 'RB82', 'RE80', 'RB81'
            # No need to combine with category — use it as-is
            train_line = dp.get('l', tl.get('c', ''))
            if not train_line:
                continue

            if train_line not in station.get('lines', []):
                continue

            planned_pt = dp.get('pt', '')
            direction  = dp.get('ppth', '').split('|')[-1]
            platform   = dp.get('pp', '')

            planned_iso = None
            if planned_pt and len(planned_pt) >= 10:
                try:
                    planned_iso = datetime.strptime('20' + planned_pt, '%Y%m%d%H%M').isoformat()
                except ValueError:
                    pass

            delay_minutes = 0
            cancelled     = False
            actual_iso    = planned_iso

            change = fchg_changes.get(tid)
            if change is not None:
                cdp = change.find('dp')
                if cdp is not None:
                    ct = cdp.get('ct')
                    if ct and len(ct) >= 10:
                        try:
                            actual_dt  = datetime.strptime('20' + ct, '%Y%m%d%H%M')
                            planned_dt = datetime.strptime('20' + planned_pt, '%Y%m%d%H%M') if planned_pt else actual_dt
                            delay_minutes = max(0, int((actual_dt - planned_dt).total_seconds() // 60))
                            actual_iso    = actual_dt.isoformat()
                        except ValueError:
                            pass
                    if cdp.get('cs') == 'c':
                        cancelled = True

            delays.append({
                'train':         train_line,
                'delay_minutes': delay_minutes,
                'cancelled':     cancelled,
                'planned_time':  planned_iso,
                'actual_time':   actual_iso,
                'direction':     direction,
                'platform':      platform,
            })

        delays.sort(key=lambda d: d['planned_time'] or '')      # the XML is not in time order
        logger.info(f"  ✅ DB Timetables: {len(delays)} matching departures for {station['name']}")
        if len(delays) == 0:
            logger.debug(f"  ↪️ No line matches — using fallback for {station['name']}")
            return fetch_delays_fallback(station)
        return {
            'station':         station['name'],
            'eva_id':          station['eva_id'],
            'timestamp':       datetime.now().isoformat(),
            'delays':          delays,
            'max_delay':       max((d['delay_minutes'] for d in delays), default=0),
            'total_departures':len(delays),
            'cancelled_count': sum(1 for d in delays if d['cancelled']),
            'source':          'db_timetables',
        }

    except Exception as e:
        logger.error(f"❌ DB Timetables error for {station['name']}: {e}")
        import traceback
        logger.debug(traceback.format_exc())
        return fetch_delays_fallback(station)


def _empty_result(station, source='db_timetables'):
    """Return a valid but empty result (station has no service this hour)"""
    return {
        'station':          station['name'],
        'eva_id':           station['eva_id'],
        'timestamp':        datetime.now().isoformat(),
        'delays':           [],
        'max_delay':        0,
        'total_departures': 0,
        'cancelled_count':  0,
        'source':           source,
    }


def fetch_delays_public(station):
    """Entry point: DB Timetables API → fallback"""
    return fetch_delays_db_timetables(station)


def fetch_delays_fallback(station):
    """Return realistic fallback data when API is unavailable"""
    logger.info(f"📋 Using fallback data for {station['name']}")
    
    delays = []
    for line in station.get('lines', []):
        # Realistic patterns: 70% on time, 20% slight delay, 10% moderate
        rand = random.random()
        if rand < 0.7:
            delay = random.randint(0, 3)
            cancelled = False
        elif rand < 0.9:
            delay = random.randint(4, 10)
            cancelled = False
        else:
            delay = random.randint(11, 25)
            cancelled = random.random() < 0.2
        
        delays.append({
            'train': line,
            'delay_minutes': delay,
            'cancelled': cancelled,
            'planned_time': None,
            'actual_time': None,
            'direction': '',
            'platform': ''
        })
    
    return {
        'station': station['name'],
        'eva_id': station['eva_id'],
        'timestamp': datetime.now().isoformat(),
        'delays': delays,
        'max_delay': max([d['delay_minutes'] for d in delays]) if delays else 0,
        'total_departures': len(delays),
        'cancelled_count': sum(1 for d in delays if d['cancelled']),
        'is_fallback': True
    }


def fetch_weather(station):
    """Fetch current weather for a station location using Bright Sky API"""
    try:
        # Correct Bright Sky endpoint (with /api/)
        url = "https://api.brightsky.dev/current_weather"
        # No 'units' param → Bright Sky's default (DWD units): temperature °C, wind and gusts km/h,
        # precipitation mm, visibility m. (Checked 28 Nov 2026: temperature −1.3 → °C, so not SI.)
        params = {
            'lat': station['lat'],
            'lon': station['lon'],
        }
        
        logger.info(f"  🌤️ Fetching weather for {station['name']}...")
        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        data = response.json()
        
        # Extract weather data from the response
        weather = data.get('weather', {})
        
        # Log what we got for debugging
        logger.debug(f"  Weather data keys: {list(weather.keys())}")
        
        # Calculate weather risk score
        risk_score = 0
        condition = weather.get('condition', '').lower()
        precipitation = weather.get('precipitation_60', 0) or 0
        wind_speed = weather.get('wind_speed_60', 0) or 0
        temperature = weather.get('temperature')
        
        # Rain risk (using precipitation_60 from current weather)
        if precipitation > 0.5:
            risk_score += 2
        if precipitation > 2.0:
            risk_score += 2
            
        # Snow/ice risk
        if 'snow' in condition or 'ice' in condition:
            risk_score += 3
            
        # Wind risk (wind_speed_60 is km/h: 40 km/h ≈ strong wind, 60 km/h ≈ storm force)
        if wind_speed > WIND_STRONG_KMH:
            risk_score += 2
        if wind_speed > WIND_STORM_KMH:
            risk_score += 2
            
        # Fog risk
        if 'fog' in condition or 'mist' in condition:
            risk_score += 1
            
        # Temperature risk
        if temperature is not None and temperature < -5:
            risk_score += 2
        
        # Also get source info
        sources = data.get('sources', [])
        source_info = sources[0] if sources else {}
        
        return {
            'station': station['name'],
            'lat': station['lat'],
            'lon': station['lon'],
            'timestamp': datetime.now().isoformat(),
            'condition': weather.get('condition'),
            'temperature': temperature,
            'precipitation_60': precipitation,
            'precipitation_10': weather.get('precipitation_10'),
            'precipitation_30': weather.get('precipitation_30'),
            'wind_speed_60': wind_speed,                        # km/h (Bright Sky default units)
            'wind_speed_60_kmh': round(wind_speed, 1),         # same value; the page reads this key
            'wind_speed_10': weather.get('wind_speed_10'),
            'wind_speed_30': weather.get('wind_speed_30'),
            'wind_direction_60': weather.get('wind_direction_60'),
            'wind_gust_speed_60': weather.get('wind_gust_speed_60'),
            'cloud_cover': weather.get('cloud_cover'),
            'relative_humidity': weather.get('relative_humidity'),
            'pressure_msl': weather.get('pressure_msl'),
            'visibility': weather.get('visibility'),
            'dew_point': weather.get('dew_point'),
            'icon': weather.get('icon'),
            'source_id': weather.get('source_id'),
            'station_name': source_info.get('station_name'),
            'risk_score': risk_score,
            'risk_level': 'high' if risk_score >= 5 else 'medium' if risk_score >= 3 else 'low'
        }
        
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 404:
            logger.warning(f"⚠️ No weather data found for {station['name']} (404)")
        else:
            logger.error(f"❌ Weather API HTTP error for {station['name']}: {e}")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"❌ Weather API request error for {station['name']}: {e}")
        return None
    except Exception as e:
        logger.error(f"❌ Unexpected weather error for {station['name']}: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return None


def update_station_data(station):
    """Update all data for a single station"""
    logger.info(f"📡 Fetching data for {station['name']}...")
    
    # Fetch delays (with automatic fallback)
    delay_data = fetch_delays_public(station)
    
    # Fetch weather
    weather_data = fetch_weather(station)
    
    return delay_data, weather_data


def update_all():
    """Update all stations"""
    logger.info("=" * 60)
    logger.info("🔄 Starting update cycle")
    logger.info("=" * 60)
    
    stations = load_stations()
    all_delays = {}
    all_weather = {}
    all_lines = {}
    
    for station in stations:
        name = station['name']
        delay_data, weather_data = update_station_data(station)
        
        if delay_data:
            all_delays[name] = delay_data
            
            # Aggregate line data
            for dep in delay_data.get('delays', []):
                line = dep['train']
                if line not in all_lines:
                    all_lines[line] = {
                        'name': line,
                        'stations': [],
                        'total_delays': 0,
                        'max_delay': 0,
                        'cancelled_count': 0
                    }
                all_lines[line]['stations'].append(name)
                if dep['delay_minutes'] > all_lines[line]['max_delay']:
                    all_lines[line]['max_delay'] = dep['delay_minutes']
                if dep['cancelled']:
                    all_lines[line]['cancelled_count'] += 1
                all_lines[line]['total_delays'] += 1
        
        if weather_data:
            all_weather[name] = weather_data
        
        # Small delay between requests to avoid rate limiting
        time.sleep(0.5)
    
    # Save data
    with open(DELAYS_FILE, 'w', encoding='utf-8') as f:
        json.dump(all_delays, f, indent=2, ensure_ascii=False)
    
    with open(WEATHER_FILE, 'w', encoding='utf-8') as f:
        json.dump(all_weather, f, indent=2, ensure_ascii=False)
    
    with open(LINES_FILE, 'w', encoding='utf-8') as f:
        json.dump(all_lines, f, indent=2, ensure_ascii=False)
    
    # Summary
    total_stations = len(all_delays)
    total_delays = sum(d.get('total_departures', 0) for d in all_delays.values())
    max_delay = max((d.get('max_delay', 0) for d in all_delays.values()), default=0)
    cancelled = sum(d.get('cancelled_count', 0) for d in all_delays.values())
    fallback_used = sum(1 for d in all_delays.values() if d.get('source') == 'fallback' or d.get('is_fallback', False))
    weather_count = len(all_weather)
    
    logger.info("=" * 60)
    logger.info(f"✅ Update complete!")
    logger.info(f"📊 Stations: {total_stations}")
    logger.info(f"🚂 Total departures: {total_delays}")
    logger.info(f"⏱️ Max delay: {max_delay} minutes")
    logger.info(f"❌ Cancelled: {cancelled}")
    logger.info(f"🌤️ Weather data: {weather_count} stations")
    if fallback_used > 0:
        logger.info(f"⚠️ Fallback data used for {fallback_used} stations (API unavailable)")
    logger.info("=" * 60)


# Files the web server may hand out. Everything else in the project folder (.env with the API
# credentials, the source code, logs, the git history) is never served.
PUBLIC_FILES = {'/', '/index.html', '/status.html', '/stations.json'}


def is_public_path(url_path):
    """True for the dashboard pages, stations.json and data/*.json; False for anything else."""
    import posixpath
    from urllib.parse import unquote, urlsplit
    path = posixpath.normpath(unquote(urlsplit(url_path).path))      # resolves '..' and %2e%2e
    if path in PUBLIC_FILES:
        return True
    return path.startswith('/data/') and path.endswith('.json') and posixpath.dirname(path) == '/data'


def find_free_port(preferred=8080, max_tries=10, host='127.0.0.1'):
    """Return preferred port if free, otherwise next available one"""
    import socket
    for port in range(preferred, preferred + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                logger.warning(f"⚠️ Port {port} in use, trying {port + 1}...")
    logger.error(f"❌ No free port found in range {preferred}–{preferred + max_tries - 1}")
    sys.exit(1)


def run_server(port=8080):
    """Start a simple HTTP server for the frontend in a background thread.

    It listens on 127.0.0.1 (this computer only); set HOST=0.0.0.0 in .env to reach it from other
    devices. Only the dashboard files are served either way (see PUBLIC_FILES)."""
    import http.server
    import socketserver
    import threading

    host = os.getenv('HOST', '127.0.0.1')
    port = find_free_port(port, host=host)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # silence per-request access logs

        def do_GET(self):
            if is_public_path(self.path):
                super().do_GET()
            else:
                self.send_error(404)

        def do_HEAD(self):
            if is_public_path(self.path):
                super().do_HEAD()
            else:
                self.send_error(404)

    class ReusableTCPServer(socketserver.TCPServer):
        allow_reuse_address = True  # avoids TIME_WAIT conflicts on restart

    def serve():
        with ReusableTCPServer((host, port), Handler) as httpd:
            logger.info(f"🌐 Web server running → http://{'localhost' if host == '127.0.0.1' else host}:{port}")
            httpd.serve_forever()

    thread = threading.Thread(target=serve, daemon=True, name='http-server')
    thread.start()
    logger.info(f"🌐 HTTP server started on port {port} (background thread)")
    return port


def run_once():
    """Run a single update cycle"""
    update_all()
    logger.info("✅ One-time update complete")


def run_scheduled():
    """Run in scheduled mode"""
    update_all()
    schedule.every(10).minutes.do(update_all)
    logger.info("⏰ Scheduler started, running every 10 minutes")
    while True:
        schedule.run_pending()
        time.sleep(1)


if __name__ == "__main__":
    logger.info("🚂 Odenwald Monitor Starting...")
    logger.info(f"📁 Data directory: {DATA_DIR.absolute()}")

    if not Path(STATIONS_FILE).exists():
        logger.error(f"❌ {STATIONS_FILE} not found!")
        sys.exit(1)

    run_mode = os.getenv('RUN_MODE', 'scheduled').lower()
    preferred_port = int(os.getenv('PORT', '8080'))

    try:
        if run_mode == 'once':
            run_once()
        elif run_mode == 'serve':
            # Start server only, no scheduler (useful for testing the frontend)
            run_server(preferred_port)
            logger.info("Press Ctrl+C to stop")
            while True:
                time.sleep(1)
        else:
            # Default: scheduled updates + web server
            run_server(preferred_port)
            run_scheduled()
    except KeyboardInterrupt:
        logger.info("🛑 Shutting down...")
    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)