🗺️ Odenwald Train Delay & Weather Monitor — Project Roadmap

What We Actually Need for Odenwald Monitor
# 1. Data Storage — Simple Flat Files

No S3, no bronze/silver layers, no WebDAV needed.
```text
data/
├── stations.json           # List of 36 Odenwald stations (static)
├── delays.json             # Current delays (updated every 5-15 min)
├── weather.json            # Weather for each station (updated every 15-30 min)
└── history.db              # SQLite for historical tracking (optional)
```
Why this is enough:

    Only 36 stations × 1 data point = tiny dataset

    No need for data versioning or data lakes

    JSON is human-readable and easy to debug

# 2. API Calls — Simple GET Requests

```text
No complex ETL pipeline needed.
Just poll two APIs:
```

```text
1. DB Transport: GET https://v6.db.transport.rest/stops/{station_id}/departures
2. Weather:      GET https://brightsky.dev/api/current_weather?lat={lat}&lon={lon}
```

Why this is enough:

    Both are REST endpoints

    No authentication needed

    Just parse JSON and display

3. Map — Static HTML + JavaScript

### No React, no Vue, no build tools needed.

Just a single HTML file with:

    Leaflet.js (CDN) for the map

    Vanilla JavaScript for data fetching and rendering

    OpenStreetMap tiles for the base layer

Why this is enough:

    No build step, no framework complexity

    Works directly in the browser

    Easy to debug and modify

4. Backend — Optional Python Script

### You might not even need a backend.

Two options:

    Option A (Simpler): Python script runs on a schedule, writes delays.json and weather.json. HTML page reads these files directly.

    Option B (Real-time): HTML page makes API calls directly from the browser (CORS is enabled on both APIs).

Preferred Option A because:

    You can control the polling frequency

    You can cache data and avoid hitting rate limits

    It's the same pattern as your electricity project (Python scheduler)

The Minimal Architecture
```text

┌─────────────────────────────────────────────────────────────┐
│                    Odenwald Monitor (Minimal)               │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              Python Scheduler (scheduler.py)        │    │
│  │  • Runs every 5 minutes                             │    │
│  │  • Fetches delays for all 36 stations               │    │
│  │  • Fetches weather for each station location        │    │
│  │  • Writes data/delays.json and data/weather.json    │    │
│  └─────────────────────────────────────────────────────┘    │
│                         │                                   │
│                         ▼                                   │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              Static HTML Map (index.html)           │    │
│  │  • Reads data/*.json files                          │    │
│  │  • Renders Leaflet map with markers                 │    │
│  │  • Color-coded by delay severity                    │    │
│  │  • Click popups show details                        │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

Minimal Project Structure
```text

odenwald-monitor/
├── scheduler.py              # Python script (runs every 5 min)
├── index.html                # Single-page map dashboard
├── stations.json             # Station list (pre-populated)
├── data/
│   ├── delays.json           # Current delays (written by scheduler)
│   └── weather.json          # Current weather (written by scheduler)
└── requirements.txt          # Just `requests` and `schedule`
```

### What We DON'T Need
    Over-engineering	Why We Don't Need It
    Docker Compose	A single Python script and HTML file is simpler
    Bronze/Silver layers	No data transformation needed
    WebDAV	Just serve files with Python's http.server
    Parquet	JSON is fine for 36 stations × 1 data point
    Complex ETL	Just fetch, save, display
    Authentication	Both APIs are open
    Database	JSON files are enough (SQLite optional for history)
    Multiple services	One Python script + one HTML file

### What You Actually Need to Build

1. stations.json — The Station List
json

[
  {
    "name": "Darmstadt Nord",
    "eva_id": "8000081",
    "lat": 49.8781,
    "lon": 8.6508
  },
  {
    "name": "Reinheim (Odenw)",
    "eva_id": "8000514",
    "lat": 49.8294,
    "lon": 8.8361
  }
  // ... 34 more stations
]

2. scheduler.py — The Data Fetcher
python

import requests
import json
import schedule
import time
from datetime import datetime

def fetch_delays():
    """Fetch delays for all stations"""
    with open('stations.json', 'r') as f:
        stations = json.load(f)
    
    results = {}
    for station in stations:
        try:
            url = f"https://v6.db.transport.rest/stops/{station['eva_id']}/departures"
            response = requests.get(url, timeout=10)
            data = response.json()
            
            delays = []
            for dep in data.get('departures', [])[:5]:  # First 5 departures
                delay_seconds = dep.get('delay', 0)
                delays.append({
                    'train': dep.get('line', {}).get('name'),
                    'delay_minutes': delay_seconds // 60 if delay_seconds else 0,
                    'cancelled': dep.get('cancelled', False),
                    'planned_time': dep.get('plannedWhen'),
                    'actual_time': dep.get('when')
                })
            
            results[station['name']] = {
                'timestamp': datetime.now().isoformat(),
                'delays': delays,
                'max_delay': max([d['delay_minutes'] for d in delays]) if delays else 0
            }
        except Exception as e:
            results[station['name']] = {'error': str(e)}
    
    with open('data/delays.json', 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"✅ Delays updated at {datetime.now()}")

def fetch_weather():
    """Fetch weather for all station locations"""
    with open('stations.json', 'r') as f:
        stations = json.load(f)
    
    results = {}
    for station in stations:
        try:
            url = f"https://brightsky.dev/api/current_weather?lat={station['lat']}&lon={station['lon']}"
            response = requests.get(url, timeout=10)
            data = response.json()
            
            weather = data.get('weather', {})
            results[station['name']] = {
                'timestamp': datetime.now().isoformat(),
                'condition': weather.get('condition'),
                'temperature': weather.get('temperature'),
                'precipitation': weather.get('precipitation'),
                'wind_speed': weather.get('wind_speed'),
                'cloud_cover': weather.get('cloud_cover')
            }
        except Exception as e:
            results[station['name']] = {'error': str(e)}
    
    with open('data/weather.json', 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"✅ Weather updated at {datetime.now()}")

def update_all():
    fetch_delays()
    fetch_weather()

if __name__ == "__main__":
    # Run once
    update_all()
    
    # Schedule every 5 minutes
    schedule.every(5).minutes.do(update_all)
    
    while True:
        schedule.run_pending()
        time.sleep(1)

3. index.html — The Map Dashboard
html

<!DOCTYPE html>
<html>
<head>
    <title>🚂 Odenwald Monitor</title>
    <meta charset="UTF-8">
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <style>
        body { margin: 0; padding: 0; font-family: Arial, sans-serif; }
        #map { height: 100vh; width: 100%; }
        .legend { 
            position: absolute; 
            bottom: 20px; 
            right: 20px; 
            background: white; 
            padding: 10px; 
            border-radius: 8px; 
            z-index: 1000;
            box-shadow: 0 2px 4px rgba(0,0,0,0.3);
        }
        .legend-item { margin: 5px 0; }
        .color-box { display: inline-block; width: 20px; height: 20px; border-radius: 50%; margin-right: 8px; }
        .update-time {
            position: absolute;
            top: 10px;
            right: 10px;
            background: white;
            padding: 8px 16px;
            border-radius: 8px;
            z-index: 1000;
            box-shadow: 0 2px 4px rgba(0,0,0,0.3);
            font-size: 14px;
        }
    </style>
</head>
<body>
    <div id="map"></div>
    
    <div class="update-time" id="update-time">
        ⏱️ Loading...
    </div>
    
    <div class="legend">
        <h4>🚂 Delay Status</h4>
        <div class="legend-item"><span class="color-box" style="background: #4CAF50;"></span> On time (0-3 min)</div>
        <div class="legend-item"><span class="color-box" style="background: #FFEB3B;"></span> Slight delay (3-10 min)</div>
        <div class="legend-item"><span class="color-box" style="background: #FF9800;"></span> Moderate delay (10-30 min)</div>
        <div class="legend-item"><span class="color-box" style="background: #f44336;"></span> Severe delay (>30 min)</div>
        <div class="legend-item"><span class="color-box" style="background: #9E9E9E;"></span> Cancelled</div>
    </div>
    
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script>
        // Initialize map
        const map = L.map('map').setView([49.7, 9.0], 9);
        
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap contributors'
        }).addTo(map);
        
        function getDelayColor(delay_minutes, cancelled) {
            if (cancelled) return '#9E9E9E';
            if (delay_minutes <= 3) return '#4CAF50';
            if (delay_minutes <= 10) return '#FFEB3B';
            if (delay_minutes <= 30) return '#FF9800';
            return '#f44336';
        }
        
        function loadData() {
            // Load station data
            fetch('stations.json')
                .then(res => res.json())
                .then(stations => {
                    // Load delays and weather
                    Promise.all([
                        fetch('data/delays.json').then(r => r.json()),
                        fetch('data/weather.json').then(r => r.json())
                    ]).then(([delays, weather]) => {
                        stations.forEach(station => {
                            const delayData = delays[station.name] || { max_delay: 0 };
                            const weatherData = weather[station.name] || {};
                            
                            const color = getDelayColor(
                                delayData.max_delay, 
                                delayData.delays?.some(d => d.cancelled) || false
                            );
                            
                            // Create popup content
                            let popupContent = `
                                <b>${station.name}</b><br>
                                <b>Max delay:</b> ${delayData.max_delay || 0} min<br>
                                <b>Weather:</b> ${weatherData.condition || 'N/A'}<br>
                                <b>Temperature:</b> ${weatherData.temperature || 'N/A'}°C<br>
                                <hr>
                                <b>Next departures:</b><br>
                            `;
                            
                            if (delayData.delays) {
                                delayData.delays.slice(0, 5).forEach(d => {
                                    const status = d.cancelled ? '❌ Cancelled' : `⏱️ ${d.delay_minutes} min`;
                                    popupContent += `${d.train || 'Unknown'}: ${status}<br>`;
                                });
                            }
                            
                            // Add marker
                            const marker = L.circleMarker([station.lat, station.lon], {
                                radius: 10 + Math.min(delayData.max_delay / 5, 15),
                                color: color,
                                fillOpacity: 0.7,
                                weight: 2
                            }).bindPopup(popupContent);
                            
                            marker.addTo(map);
                        });
                        
                        // Update time
                        document.getElementById('update-time').textContent = 
                            `🔄 Updated: ${new Date().toLocaleString()}`;
                    });
                });
        }
        
        // Load data initially
        loadData();
        
        // Refresh every 5 minutes
        setInterval(loadData, 300000);
    </script>
</body>
</html>

Summary: What We Actually Need
Component	What	Why
stations.json	36 station entries	Static data, no API needed
scheduler.py	Fetches delays + weather every 5 min	Simple Python script
index.html	Single-page map dashboard	Open in browser
data/delays.json	Current delays for all stations	Updated by scheduler
data/weather.json	Current weather for all stations	Updated by scheduler
requirements.txt	requests and schedule	Minimal dependencies
What We DON'T Need

    ❌ Docker

    ❌ S3/Cloud storage

    ❌ Bronze/Silver layers

    ❌ WebDAV

    ❌ Parquet

    ❌ Complex ETL

    ❌ Database (unless we want history)

    ❌ Authentication

    ❌ Multiple services

This is 10x simpler than the electricity project and does exactly what we need. The whole thing is just:

    A Python script that runs every 5 minutes

    An HTML file you open in your browser

When you're ready to build, we can start with:

    Getting all 36 station IDs and coordinates

    Writing scheduler.py with both API calls

    Creating the HTML map dashboard

    Running it all with a single command

Let me know when you want to start! 🚂
