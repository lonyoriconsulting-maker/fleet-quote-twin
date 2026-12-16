import sqlite3
from pathlib import Path
from typing import List, Dict, Any

TELEMATICS_DB = Path(__file__).resolve().parent.parent / "telematics-safety-engine" / "db.sqlite3"
QUOTE_DB = Path(__file__).resolve().parent / "quote_twin.db"

VIOLATION_WEIGHTS = {"SPEEDING": 10, "FUEL_ANOMALY": 15}

def get_available_vehicles_with_risk(operator_id: str, start_date: str, end_date: str) -> List[Dict[str, Any]]:
    """Read-only join of telematics-safety-engine vehicles/trips/violations + quote_twin vehicle_rates."""
    vehicles = []
    if TELEMATICS_DB.exists():
        t_conn = sqlite3.connect(f"file:{TELEMATICS_DB}?mode=ro", uri=True)
        t_conn.row_factory = sqlite3.Row
        rows = t_conn.execute("SELECT id, plate_number, make_model FROM engine_vehicle").fetchall()
        for r in rows:
            # Check overlapping trips (availability)
            busy = t_conn.execute(
                """SELECT 1 FROM engine_triplog
                   WHERE vehicle_id = ? AND date(start_time) <= ? AND (end_time IS NULL OR date(end_time) >= ?)""",
                (r["id"], end_date, start_date),
            ).fetchone()
            if busy:
                continue

            # Exact risk scoring logic from telematics-safety-engine/engine/scoring.py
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
            })
        t_conn.close()

    # Fallback if telematics DB is empty or unmigrated
    if not vehicles:
        vehicles = [
            {"plate_number": "T 412 DQR", "make_model": "Toyota Land Cruiser 76 Extended", "risk_score": 10, "risk_level": "LOW", "violations": 1, "seats": 7, "daily_rate_usd": 250.0},
            {"plate_number": "T 889 EKL", "make_model": "Toyota Land Cruiser 78 Pop-Top", "risk_score": 35, "risk_level": "MEDIUM", "violations": 3, "seats": 7, "daily_rate_usd": 220.0},
        ]

    # Label where the rating came from, so sample data is never shown as measured
    source = "sample data" if vehicles[0]["plate_number"] == "T 412 DQR" else "from logged trips"
    for v in vehicles:
        v.setdefault("risk_source", source)

    # Overlay operator-specific rates from quote_twin.db if configured
    with sqlite3.connect(QUOTE_DB) as q_conn:
        q_conn.row_factory = sqlite3.Row
        rates = {row["plate_number"]: row for row in q_conn.execute("SELECT * FROM vehicle_rates WHERE operator_id = ?", (operator_id,)).fetchall()}
        for v in vehicles:
            if v["plate_number"] in rates:
                v["seats"] = rates[v["plate_number"]]["seats"]
                v["daily_rate_usd"] = rates[v["plate_number"]]["daily_rate_usd"]

    return sorted(vehicles, key=lambda x: x["risk_score"])
