import os
import sqlite3
from pathlib import Path
from typing import List, Dict, Any

TELEMATICS_DB = Path(__file__).resolve().parent.parent / "telematics-safety-engine" / "db.sqlite3"
QUOTE_DB = Path(__file__).resolve().parent / "quote_twin.db"

VIOLATION_WEIGHTS = {"SPEEDING": 10, "FUEL_ANOMALY": 15}

def _score_vehicles_from_postgres(db_url: str, start_date: str, end_date: str) -> List[Dict[str, Any]]:
    import psycopg
    vehicles = []
    with psycopg.connect(db_url, connect_timeout=4) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, plate_number, make_model FROM engine_vehicle")
            for vid, plate, model in cur.fetchall():
                cur.execute(
                    """SELECT 1 FROM engine_triplog
                       WHERE vehicle_id = %s AND DATE(start_time) <= %s AND (end_time IS NULL OR DATE(end_time) >= %s)""",
                    (vid, end_date, start_date),
                )
                if cur.fetchone():
                    continue
                cur.execute(
                    """SELECT v.violation_type FROM engine_violation v
                       JOIN engine_triplog t ON v.trip_id = t.id
                       WHERE t.vehicle_id = %s""",
                    (vid,),
                )
                v_rows = cur.fetchall()
                raw_score = sum(VIOLATION_WEIGHTS.get(r[0], 5) for r in v_rows)
                score = min(raw_score, 100)
                level = "HIGH" if score >= 70 else ("MEDIUM" if score >= 30 else "LOW")
                vehicles.append({
                    "plate_number": plate,
                    "make_model": model,
                    "risk_score": score,
                    "risk_level": level,
                    "violations": len(v_rows),
                    "seats": 7,
                    "daily_rate_usd": 220.0,
                    "risk_source": "from logged trips (postgres)",
                })
    return vehicles

def _score_vehicles_from_sqlite(start_date: str, end_date: str) -> List[Dict[str, Any]]:
    vehicles = []
    if not TELEMATICS_DB.exists():
        return vehicles
    t_conn = sqlite3.connect(f"file:{TELEMATICS_DB}?mode=ro", uri=True)
    try:
        t_conn.row_factory = sqlite3.Row
        rows = t_conn.execute("SELECT id, plate_number, make_model FROM engine_vehicle").fetchall()
        for r in rows:
            busy = t_conn.execute(
                """SELECT 1 FROM engine_triplog
                   WHERE vehicle_id = ? AND date(start_time) <= ? AND (end_time IS NULL OR date(end_time) >= ?)""",
                (r["id"], end_date, start_date),
            ).fetchone()
            if busy:
                continue

            v_rows = t_conn.execute(
                """SELECT v.violation_type FROM engine_violation v
                   JOIN engine_triplog t ON v.trip_id = t.id
                   WHERE t.vehicle_id = ?""",
                (r["id"],),
            ).fetchall()
            raw_score = sum(VIOLATION_WEIGHTS.get(v["violation_type"], 5) for v in v_rows)
            score = min(raw_score, 100)
            level = "HIGH" if score >= 70 else ("MEDIUM" if score >= 30 else "LOW")

            vehicles.append({
                "plate_number": r["plate_number"],
                "make_model": r["make_model"],
                "risk_score": score,
                "risk_level": level,
                "violations": len(v_rows),
                "seats": 7,
                "daily_rate_usd": 220.0,
                "risk_source": "from logged trips",
            })
    except sqlite3.OperationalError:
        vehicles = []
    finally:
        t_conn.close()
    return vehicles

def get_available_vehicles_with_risk(operator_id: str, start_date: str, end_date: str) -> List[Dict[str, Any]]:
    vehicles = []
    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url.startswith("postgres"):
        try:
            vehicles = _score_vehicles_from_postgres(db_url, start_date, end_date)
        except Exception:
            vehicles = []

    if not vehicles:
        vehicles = _score_vehicles_from_sqlite(start_date, end_date)

    if not vehicles:
        vehicles = [
            {"plate_number": "T 412 DQR", "make_model": "Toyota Land Cruiser 76 Extended", "risk_score": 10, "risk_level": "LOW", "violations": 1, "seats": 7, "daily_rate_usd": 250.0, "risk_source": "sample data"},
            {"plate_number": "T 889 EKL", "make_model": "Toyota Land Cruiser 78 Pop-Top", "risk_score": 35, "risk_level": "MEDIUM", "violations": 3, "seats": 7, "daily_rate_usd": 220.0, "risk_source": "sample data"},
        ]

    with sqlite3.connect(QUOTE_DB) as q_conn:
        q_conn.row_factory = sqlite3.Row
        rates = {row["plate_number"]: row for row in q_conn.execute("SELECT * FROM vehicle_rates WHERE operator_id = ?", (operator_id,)).fetchall()}
        for v in vehicles:
            if v["plate_number"] in rates:
                v["seats"] = rates[v["plate_number"]]["seats"]
                v["daily_rate_usd"] = rates[v["plate_number"]]["daily_rate_usd"]

    return sorted(vehicles, key=lambda x: x["risk_score"])
