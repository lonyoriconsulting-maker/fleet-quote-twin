import csv
import io
import sqlite3
from pathlib import Path
from typing import Union

DB_PATH = Path(__file__).parent / "quote_twin.db"

REQUIRED_COLS = {"lodge_name", "park_zone", "season", "room_type", "meal_plan", "rate_usd", "valid_from", "valid_to"}

SAMPLE_CSV = """lodge_name,park_zone,season,room_type,meal_plan,rate_usd,valid_from,valid_to
Serengeti Serena Safari Lodge,Serengeti,high,double,FB,420.0,2026-06-01,2026-10-31
Serengeti Serena Safari Lodge,Serengeti,high,single,FB,310.0,2026-06-01,2026-10-31
Serengeti Serena Safari Lodge,Serengeti,low,double,FB,290.0,2026-11-01,2027-05-31
Ngorongoro Sopa Lodge,Ngorongoro,high,double,FB,380.0,2026-06-01,2026-10-31
Ngorongoro Sopa Lodge,Ngorongoro,low,double,FB,260.0,2026-11-01,2027-05-31
Tarangire Safari Lodge,Tarangire,high,double,FB,310.0,2026-06-01,2026-10-31
Tarangire Safari Lodge,Tarangire,low,double,FB,220.0,2026-11-01,2027-05-31
Lake Manyara Kilimamoja Lodge,Manyara,high,double,FB,340.0,2026-06-01,2026-10-31
Lake Manyara Kilimamoja Lodge,Manyara,low,double,FB,240.0,2026-11-01,2027-05-31
"""

def load_rates_csv(operator_id: str, csv_source: Union[str, io.StringIO]) -> int:
    """Replaces operator lodge rates from CSV text/stream. Returns row count inserted."""
    stream = io.StringIO(csv_source) if isinstance(csv_source, str) else csv_source
    reader = csv.DictReader(stream)
    if not reader.fieldnames or not REQUIRED_COLS.issubset({c.strip() for c in reader.fieldnames}):
        raise ValueError(f"CSV missing required columns: {REQUIRED_COLS}")

    rows = []
    for r in reader:
        rows.append((
            operator_id,
            r["lodge_name"].strip(),
            r["park_zone"].strip(),
            r["season"].strip().lower(),
            r["room_type"].strip().lower(),
            r["meal_plan"].strip().upper(),
            float(r["rate_usd"]),
            r["valid_from"].strip(),
            r["valid_to"].strip(),
        ))

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM lodge_rates WHERE operator_id = ?", (operator_id,))
        conn.executemany(
            """INSERT INTO lodge_rates
               (operator_id, lodge_name, park_zone, season, room_type, meal_plan, rate_usd, valid_from, valid_to)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
    return len(rows)

if __name__ == "__main__":
    count = load_rates_csv("op_demo", SAMPLE_CSV)
    print(f"OK: Loaded {count} lodge rates for op_demo")
