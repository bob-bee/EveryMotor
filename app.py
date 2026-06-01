#!/usr/bin/env python3
"""
@file app.py
@brief Everybike local background worker and offline web service.

Functions:
1. Synchronizes SQLite database on startup
2. Spins up a lightweight local REST API server for the Vue.js app to browse history & metrics
3. Launches a background worker to connect to the ESP32 Edge Gateway, streaming and saving raw telemetry logs offline
"""

import asyncio
import json
import http.server
import socketserver
import threading
import time
import urllib.parse
import os
import database

# Local API Server Config
API_PORT = 8000
# ESP32 Access Point Target
ESP32_WS_URL = "ws://192.168.4.1:81"

class LocalAPIRequestHandler(http.server.SimpleHTTPRequestHandler):
    """
    Lightweight REST endpoint controller serving SQLite calculations and history logs
    """
    def end_headers(self):
        # Enable CORS for local cross-origin Vue web bundles
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        parsed_url = urllib.parse.urlparse(self.path)
        
        if parsed_url.path == "/api/metrics":
            metrics = database.get_trip_metrics()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(metrics).encode("utf-8"))
            
        elif parsed_url.path == "/api/history":
            # Extract query limit parameter
            query_params = urllib.parse.parse_qs(parsed_url.query)
            limit = int(query_params.get("limit", [50])[0])
            
            logs = database.get_recent_logs(limit)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(logs).encode("utf-8"))
            
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"{\"error\": \"Endpoint not found\"}")

def run_http_server():
    """
    Runs the HTTP server in a separate thread
    """
    # Allow port reuse to avoid 'Address already in use' errors during rapid updates
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("", API_PORT), LocalAPIRequestHandler) as httpd:
        print(f"[BACKEND API] Local offline server online at http://localhost:{API_PORT}")
        httpd.serve_forever()

async def read_telemetry_loop():
    """
    Asynchronous runner to read ESP32 Wi-Fi broadcast data.
    Falls back to a high-fidelity simulation loop if SIMULATE_ESP32=1 is 
    passed via the environment or if the websockets library is missing.
    """
    print("[BACKEND WORKER] Connecting to ESP32 Telemetry stream...")
    
    # Check if simulation mode is explicitly requested
    SIMULATE_HARDWARE = os.environ.get("SIMULATE_ESP32", "0") == "1"
    
    try:
        import websockets 
        async_websockets_available = True
    except ImportError:
        async_websockets_available = False

    # Force the simulator if the flag is active OR if the library isn't there
    if SIMULATE_HARDWARE or not async_websockets_available:
        print("[BACKEND WORKER] Running high-fidelity connection simulator...")
        dummy_voltage = 52.8
        dummy_assist = 2
        while True:
            # Simulate logs when offline
            dummy_speed = 22.4 + (time.time() % 3)
            dummy_current = dummy_assist * 4.2
            database.log_telemetry(
                speed=round(dummy_speed, 2),
                voltage=round(dummy_voltage, 1),
                assist=dummy_assist,
                current=round(dummy_current, 2),
                brake=False
            )
            # Log every 2 seconds
            await asyncio.sleep(2)
            
    else:
        # Standard live production hardware loop
        while True:
            try:
                async with websockets.connect(ESP32_WS_URL) as ws:
                    print(f"[BACKEND WORKER] Connected to ESP32 stream at {ESP32_WS_URL}")
                    while True:
                        message = await ws.recv()
                        data = json.loads(message)
                        
                        # Process and log directly into SQLite
                        database.log_telemetry(
                            speed=float(data.get("speed", 0.0)),
                            voltage=float(data.get("voltage", 0.0)),
                            assist=int(data.get("assist", 0)),
                            current=float(data.get("current", 0.0)),
                            brake=bool(data.get("brake", False))
                        )
            except Exception as e:
                print(f"[BACKEND WORKER] Disconnected from ESP32 gateway. Reconnecting in 5s... ({e})")
                await asyncio.sleep(5)

def main():
    # 1. Prepare SQLite Local Schema
    database.initialize_database()

    # 2. Launch HTTP server in background thread
    api_thread = threading.Thread(target=run_http_server, daemon=True)
    api_thread.start()

    # 3. Enter Async Telemetry loop on main thread
    try:
        asyncio.run(read_telemetry_loop())
    except KeyboardInterrupt:
        print("\n[BACKEND] Stopping background worker gracefully...")

if __name__ == "__main__":
    main()