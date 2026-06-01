"""
@file database.py
@brief Offline local SQLite database controller for Everybike
"""

import sqlite3
import os

DB_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "everybike_offline.db")

def get_db_connection():
    """
    Creates and returns a connection to the SQLite database.
    Enables dict-like row parsing for fast JSON serialization.
    """
    conn = sqlite3.connect(DB_FILE_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def initialize_database():
    """
    Initializes database schemas for offline logs and system parameters.
    No-op if the tables already exist.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    # Create telemetry logs table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS telemetry_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            speed REAL NOT NULL,
            voltage REAL NOT NULL,
            assist INTEGER NOT NULL,
            current REAL NOT NULL,
            brake INTEGER DEFAULT 0
        )
    """)

    # Create sessions table for trip analysis indexing
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ride_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_time DATETIME DEFAULT CURRENT_TIMESTAMP,
            end_time DATETIME,
            distance_km REAL DEFAULT 0.0,
            avg_speed REAL DEFAULT 0.0
        )
    """)

    conn.commit()
    conn.close()
    print(f"[DATABASE] SQLite database initialized successfully at: {DB_FILE_PATH}")

def log_telemetry(speed: float, voltage: float, assist: int, current: float, brake: bool):
    """
    Persists a raw telemetry frame directly to the SQLite local database.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO telemetry_logs (speed, voltage, assist, current, brake)
            VALUES (?, ?, ?, ?, ?)
        """, (speed, voltage, assist, current, int(brake)))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DATABASE ERROR] Failed to write log: {e}")

def get_recent_logs(limit: int = 50):
    """
    Fetches the most recent logged frames, perfect for populating real-time charts in the frontend.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM telemetry_logs 
        ORDER BY timestamp DESC 
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()
    
    # Convert sqlite3.Row list to native python dicts
    return [dict(row) for row in rows]

def get_trip_metrics():
    """
    Calculates lifetime statistical metrics directly in the offline SQLite layer.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT 
            COUNT(*) as total_records,
            AVG(speed) as avg_speed,
            MAX(speed) as max_speed,
            AVG(voltage) as avg_voltage,
            AVG(current * voltage) as avg_power_watts
        FROM telemetry_logs
    """)
    row = cursor.fetchone()
    conn.close()
    
    if row and row['total_records'] > 0:
        return dict(row)
    return {
        "total_records": 0,
        "avg_speed": 0.0,
        "max_speed": 0.0,
        "avg_voltage": 0.0,
        "avg_power_watts": 0.0
    }

if __name__ == "__main__":
    initialize_database()
    # Simple self-test
    log_telemetry(24.5, 48.2, 2, 8.5, False)
    print("Self test logged item count:", get_trip_metrics()["total_records"])
