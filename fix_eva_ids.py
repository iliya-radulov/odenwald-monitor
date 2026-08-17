#!/usr/bin/env python3
"""
EVA ID Fix — queries DB Timetables station search API by name
to find correct EVA IDs for broken stations.
"""

import json
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

DB_CLIENT_ID     = os.getenv('DB_CLIENT_ID', '')
DB_CLIENT_SECRET = os.getenv('DB_CLIENT_SECRET', '')
TIMETABLE_BASE   = 'https://apis.deutschebahn.com/db-api-marketplace/apis/timetables/v1'
STATIONS_FILE    = 'stations.json'


def db_headers():
    return {
        'DB-Client-Id': DB_CLIENT_ID,
        'DB-Api-Key':   DB_CLIENT_SECRET,
        'Accept':       'application/xml',
    }


def search_station(name):
    """Search for station by name using DB Timetables station endpoint"""
    import xml.etree.ElementTree as ET
    url = f"{TIMETABLE_BASE}/station/{requests.utils.quote(name)}"
    try:
        r = requests.get(url, headers=db_headers(), timeout=15)
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}: {r.text[:100]}"
        root = ET.fromstring(r.content)
        stations = []
        for s in root.findall('.//station'):
            stations.append({
                'name': s.get('name', ''),
                'eva':  s.get('eva', ''),
                'ds100': s.get('ds100', ''),
                'p':    s.get('p', ''),  # platforms
            })
        return stations, None
    except Exception as e:
        return None, str(e)


# Stations to fix: name in our JSON → search term for DB API
TO_FIX = {
    'Darmstadt TU-Lichtwiese':     'Darmstadt TU',
    'Mühltal':                      'Mühltal',
    'Ober-Ramstadt':                'Ober-Ramstadt',
    'Otzberg Lengfeld':             'Otzberg',
    'Groß-Umstadt Wiebelsbach':    'Groß-Umstadt Wiebelsbach',
    'Groß-Umstadt Mitte':          'Groß-Umstadt Mitte',
    'Groß-Umstadt Klein-Umstadt':  'Groß-Umstadt Klein',
    'Langstadt':                    'Babenhausen Langstadt',
    'Babenhausen (Hess)':          'Babenhausen Hess',
    'Mainhausen Zellhausen':        'Mainhausen',
    'Seligenstadt (Hess)':         'Seligenstadt',
    'Hainburg Hainstadt':          'Hainburg',
    'Hanau Klein-Auheim':          'Klein-Auheim',
    'Höchst Hetschbach':           'Hetschbach',
    'Höchst Mümling-Grumbach':    'Mümling-Grumbach',
    'Bad König Zell':               'Bad König Zell',
    'Michelstadt':                  'Michelstadt',
    'Erbach (Odenw)':              'Erbach Odenw',
    'Beerfelden Hetzbach':          'Hetzbach',
    'Hesseneck Schöllenbach':      'Schöllenbach',
    'Hesseneck Kailbach':          'Kailbach',
}


def main():
    if not DB_CLIENT_ID or not DB_CLIENT_SECRET:
        print("❌ DB credentials missing — check .env")
        return

    with open(STATIONS_FILE, encoding='utf-8') as f:
        stations = json.load(f)

    print("🔍 Searching DB Timetables API for correct EVA IDs...\n")
    print("=" * 65)

    for our_name, search_term in TO_FIX.items():
        print(f"\n🔍 '{our_name}' → searching '{search_term}'")
        results, err = search_station(search_term)
        time.sleep(1)

        if err:
            print(f"   ❌ Error: {err}")
            continue
        if not results:
            print(f"   ⚠️  No results")
            continue

        for r in results[:5]:
            print(f"   → EVA {r['eva']:10s}  {r['name']}")

    print("\n" + "=" * 65)
    print("\nReview the results above and update stations.json manually,")
    print("or paste the correct EVA IDs and I'll generate the patched file.")


if __name__ == '__main__':
    main()
