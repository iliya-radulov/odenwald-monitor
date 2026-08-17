#!/usr/bin/env python3
"""
EVA ID Fix — second pass for missing stations
"""

import json, os, time, requests
from dotenv import load_dotenv
load_dotenv()

DB_CLIENT_ID     = os.getenv('DB_CLIENT_ID', '')
DB_CLIENT_SECRET = os.getenv('DB_CLIENT_SECRET', '')
TIMETABLE_BASE   = 'https://apis.deutschebahn.com/db-api-marketplace/apis/timetables/v1'

def db_headers():
    return {'DB-Client-Id': DB_CLIENT_ID, 'DB-Api-Key': DB_CLIENT_SECRET, 'Accept': 'application/xml'}

def search_station(name):
    import xml.etree.ElementTree as ET
    url = f"{TIMETABLE_BASE}/station/{requests.utils.quote(name)}"
    try:
        r = requests.get(url, headers=db_headers(), timeout=15)
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}"
        root = ET.fromstring(r.content)
        return [{'name': s.get('name',''), 'eva': s.get('eva','')} for s in root.findall('.//station')], None
    except Exception as e:
        return None, str(e)

# Second pass — different search terms for the ones that failed
SEARCHES = [
    ('Ober-Ramstadt',           'Ober Ramstadt'),
    ('Babenhausen (Hess)',      'Babenhausen'),
    ('Hanau Klein-Auheim',     'Auheim'),
    ('Höchst Hetschbach',      'Hetschbach'),
    ('Höchst Mümling-Grumbach','Höchst Mümling'),
    ('Erbach (Odenw)',         'Erbach Odenw'),
    ('Beerfelden Hetzbach',    'Oberzent Hetzbach'),
    ('Hesseneck Schöllenbach', 'Oberzent Schöllenbach'),
    ('Hesseneck Kailbach',     'Oberzent Kailbach'),
    ('Seligenstadt (Hess)',    'Seligenstadt Hess'),
]

for our_name, term in SEARCHES:
    print(f"\n🔍 '{our_name}' → '{term}'")
    results, err = search_station(term)
    time.sleep(0.3)
    if err: print(f"   ❌ {err}"); continue
    if not results: print(f"   ⚠️  No results"); continue
    for r in results[:5]:
        print(f"   → EVA {r['eva']:12s}  {r['name']}")
