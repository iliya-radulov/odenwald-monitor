#!/usr/bin/env python3
"""
Test script to verify API connectivity with better error handling
"""

import requests
import json
import sys
from urllib3.exceptions import ReadTimeoutError

def test_station(eva_id, name):
    print(f"\n📡 Testing station: {name}")
    print(f"EVA ID: {eva_id}")
    
    # Test DB API with longer timeout and retries
    print("\n🔍 Testing DB API...")
    try:
        url = f"https://v6.db.transport.rest/stops/{eva_id}/departures"
        params = {'duration': 30, 'results': 5}
        
        # Try with different timeout values
        for timeout in [15, 30, 60]:
            try:
                print(f"   Timeout: {timeout}s")
                r = requests.get(url, params=params, timeout=timeout)
                if r.status_code == 200:
                    data = r.json()
                    print(f"✅ DB API Status: {r.status_code}")
                    print(f"📊 Departures: {len(data.get('departures', []))}")
                    if data.get('departures'):
                        dep = data['departures'][0]
                        print(f"   First: {dep.get('line', {}).get('name')} - {dep.get('when')}")
                        print(f"   Delay: {dep.get('delay', 0)} seconds")
                    return
                else:
                    print(f"⚠️ Status: {r.status_code}")
            except requests.exceptions.Timeout:
                print(f"⏱️ Timeout with {timeout}s, trying again...")
            except Exception as e:
                print(f"❌ Error: {e}")
                continue
        
        # If we get here, all timeouts failed
        print("❌ All timeout attempts failed")
        
    except Exception as e:
        print(f"❌ DB API Error: {e}")
    
    # Test Weather API
    print("\n🔍 Testing Weather API...")
    try:
        url = "https://brightsky.dev/api/current_weather"
        params = {'lat': 49.8298, 'lon': 8.8354}
        
        # Try different timeouts
        for timeout in [15, 30]:
            try:
                print(f"   Timeout: {timeout}s")
                r = requests.get(url, params=params, timeout=timeout)
                if r.status_code == 200:
                    data = r.json()
                    weather = data.get('weather', {})
                    print(f"✅ Weather API Status: {r.status_code}")
                    print(f"   Condition: {weather.get('condition', 'N/A')}")
                    print(f"   Temperature: {weather.get('temperature', 'N/A')}°C")
                    print(f"   Precipitation: {weather.get('precipitation', 0)} mm/h")
                    return
                else:
                    print(f"⚠️ Status: {r.status_code}")
                    if r.text:
                        print(f"   Response: {r.text[:200]}")
            except requests.exceptions.Timeout:
                print(f"⏱️ Timeout with {timeout}s, trying again...")
            except Exception as e:
                print(f"❌ Error: {e}")
                continue
        
        print("❌ All timeout attempts failed")
        
    except Exception as e:
        print(f"❌ Weather API Error: {e}")

def test_brightsky_direct():
    """Test Bright Sky with a different endpoint"""
    print("\n🔍 Testing Bright Sky with different endpoints...")
    
    # Try the observations endpoint instead
    endpoints = [
        "https://brightsky.dev/api/current_weather?lat=49.8298&lon=8.8354",
        "https://brightsky.dev/api/weather?lat=49.8298&lon=8.8354&date=2026-08-15",
        "https://brightsky.dev/api/station?lat=49.8298&lon=8.8354&radius=50"
    ]
    
    for url in endpoints:
        try:
            print(f"\n📡 Testing: {url[:50]}...")
            r = requests.get(url, timeout=10)
            print(f"   Status: {r.status_code}")
            if r.status_code == 200:
                data = r.json()
                if 'weather' in data:
                    print(f"   ✅ Found weather data")
                    print(f"   Keys: {list(data.keys())}")
                elif 'weather' in data.get('data', {}):
                    print(f"   ✅ Found weather data in data.weather")
                else:
                    print(f"   Response: {str(data)[:200]}")
            else:
                print(f"   Response: {r.text[:200]}")
        except Exception as e:
            print(f"   ❌ Error: {e}")

if __name__ == "__main__":
    print("🚂 Odenwald API Test")
    print("=" * 50)
    
    # Test Reinheim
    test_station("8005020", "Reinheim (Odenw)")
    
    # Test Bright Sky directly
    test_brightsky_direct()
    
    print("\n" + "=" * 50)
    print("💡 If APIs are failing, try:")
    print("1. Check your internet connection")
    print("2. Try with curl to see if it's a Python issue")
    print("3. The APIs might be rate-limited or down temporarily")