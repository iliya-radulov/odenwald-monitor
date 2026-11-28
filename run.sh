#!/bin/bash
# Odenwald Monitor Runner

# virtualenv folder: 'venv' as in the README, or the older 'bahn'
if [ -d venv ]; then VENV=venv; else VENV=bahn; fi

case "$1" in
    start)
        echo "🚂 Starting Odenwald Monitor..."
        source "$VENV/bin/activate"
        python scheduler.py
        ;;
    once)
        echo "🔄 Running one-time update..."
        source "$VENV/bin/activate"
        RUN_MODE=once python scheduler.py
        ;;
    stop)
        echo "🛑 Stopping Odenwald Monitor..."
        pkill -f "python scheduler.py" || echo "No process found"
        ;;
    status)
        echo "📊 Status:"
        ls -lh data/
        echo ""
        echo "📈 Data summary:"
        source "$VENV/bin/activate"
        python -c "
import json
from datetime import datetime

try:
    with open('data/delays.json', 'r', encoding='utf-8') as f:
        delays = json.load(f)
    
    total_stations = len(delays)
    total_delays = sum(d.get('total_departures', 0) for d in delays.values())
    max_delay = max((d.get('max_delay', 0) for d in delays.values()), default=0)
    cancelled = sum(d.get('cancelled_count', 0) for d in delays.values())
    fallback = sum(1 for d in delays.values() if d.get('is_fallback', False))
    
    print(f'Stations: {total_stations}')
    print(f'Total departures: {total_delays}')
    print(f'Max delay: {max_delay} min')
    print(f'Cancelled: {cancelled}')
    if fallback > 0:
        print(f'⚠️ Fallback data: {fallback} stations')
    
    # Weather data
    with open('data/weather.json', 'r', encoding='utf-8') as f:
        weather = json.load(f)
    print(f'Weather stations: {len(weather)}')
    
except FileNotFoundError:
    print('No data files found yet. Run ./run.sh once first.')
except Exception as e:
    print(f'Error: {e}')
"
        ;;
    serve)
        echo "🌐 Starting web server on http://localhost:8080 (dashboard files only, this computer only)"
        echo "Press Ctrl+C to stop"
        source "$VENV/bin/activate"
        RUN_MODE=serve PORT=8080 python3 scheduler.py
        ;;
    *)
        echo "Usage: ./run.sh {start|once|stop|status|serve}"
        echo ""
        echo "  start  - Start the scheduler (runs every 10 min)"
        echo "  once   - Run one-time update"
        echo "  stop   - Stop the scheduler"
        echo "  status - Show status and data summary"
        echo "  serve  - Start web server for dashboard"
        echo ""
        echo "Dashboard: http://localhost:8080"
        ;;
esac