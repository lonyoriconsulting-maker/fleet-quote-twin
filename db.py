import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "quote_twin.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS lodge_rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    operator_id TEXT NOT NULL,
    lodge_name TEXT NOT NULL,
    park_zone TEXT NOT NULL,
    season TEXT NOT NULL,          -- 'high', 'mid', 'low'
    room_type TEXT NOT NULL,       -- 'double', 'single', 'triple'
    meal_plan TEXT NOT NULL,       -- 'FB', 'HB', 'AI'
    rate_usd REAL NOT NULL,
    valid_from TEXT NOT NULL,      -- YYYY-MM-DD
    valid_to TEXT NOT NULL         -- YYYY-MM-DD
);

CREATE TABLE IF NOT EXISTS vehicle_rates (
    plate_number TEXT PRIMARY KEY,
    operator_id TEXT NOT NULL,
    vehicle_class TEXT NOT NULL,   -- '4x4_extended', '4x4_standard'
    seats INTEGER NOT NULL,
    daily_rate_usd REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS prompt_cache (
    cache_key TEXT PRIMARY KEY,    -- SHA256(inquiry + operator_id)
    parsed_json TEXT NOT NULL,
    parser_used TEXT NOT NULL,     -- 'llm' or 'regex'
    created_at INTEGER NOT NULL,
    ttl_seconds INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS quota_log (
    operator_id TEXT NOT NULL,
    log_date TEXT NOT NULL,        -- YYYY-MM-DD
    calls_used INTEGER DEFAULT 0,
    PRIMARY KEY (operator_id, log_date)
);
"""

def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(SCHEMA_SQL)

if __name__ == "__main__":
    init_db()
    print("OK: quote_twin.db initialized")
