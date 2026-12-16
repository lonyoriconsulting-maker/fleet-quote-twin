import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "quote_twin.db"

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS lodge_rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operator_id TEXT NOT NULL,
    lodge_name TEXT NOT NULL,
    park_zone TEXT NOT NULL,
    season TEXT NOT NULL,
    room_type TEXT NOT NULL,
    meal_plan TEXT NOT NULL,
    rate_usd REAL NOT NULL,
    valid_from TEXT NOT NULL,
    valid_to TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicle_rates (
    plate_number TEXT PRIMARY KEY,
    operator_id TEXT NOT NULL,
    vehicle_class TEXT NOT NULL,
    seats INTEGER NOT NULL,
    daily_rate_usd REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fleet_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operator_id TEXT NOT NULL,
    plate_number TEXT NOT NULL,
    make_model TEXT NOT NULL,
    driver_name TEXT NOT NULL,
    trip_date TEXT NOT NULL,
    distance_km TEXT NOT NULL,
    fuel_liters TEXT NOT NULL,
    speeding_events INTEGER DEFAULT 0,
    stationary_drop_liters TEXT DEFAULT '0',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prompt_cache (
    cache_key TEXT PRIMARY KEY,
    parsed_json TEXT NOT NULL,
    parser_used TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    ttl_seconds INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS quota_log (
    operator_id TEXT NOT NULL,
    log_date TEXT NOT NULL,
    calls_used INTEGER DEFAULT 0,
    PRIMARY KEY (operator_id, log_date)
);
"""

def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(SCHEMA_SQL)

if __name__ == "__main__":
    init_db()
    print("OK: standalone quote_twin.db (WAL mode) initialized")
