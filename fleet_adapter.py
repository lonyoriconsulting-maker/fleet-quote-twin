import sqlite3
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import List, Dict, Any

TELEMATICS_DB = Path(__file__).resolve().parent.parent / "telematics-safety-engine" / "db.sqlite3"
QUOTE_DB = Path(__file__).resolve().parent / "quote_twin.db"

VIOLATION_WEIGHTS = {"SPEEDING": 10, "FUEL_ANOMALY": 15}
DIESEL_PRICE_TZS = Decimal("3100")

def score_standalone_fleet(operator_id: str) -> List[Dict[str, Any]]:
    """Compute exact Decimal fuel efficiency (km/L), siphoning loss (TZS), and safety score from standalone quote_twin.db."""
    if not QUOTE_DB.exists():
        return []
    with sqlite3.connect(QUOTE_DB) as conn:
        conn.row_factory = sqlite3.Row
        try:
            logs = conn.execute(
                "SELECT * FROM fleet_logs WHERE operator_id = ? ORDER BY trip_date DESC, id DESC",
                (operator_id,),
            ).fetchall()
        except sqlite3.OperationalError:
            return []

    by_plate: Dict[str, Dict[str, Any]] = {}
    for row in logs:
        plate = row["plate_number"]
        entry = by_plate.setdefault(plate, {
            "plate_number": plate,
            "make_model": row["make_model"],
            "driver_name": row["driver_name"],
            "trips": 0,
            "total_km": Decimal("0"),
            "total_liters": Decimal("0"),
            "speeding_events": 0,
            "siphoned_liters": Decimal("0"),
            "low_kml_trips": 0,
        })
        dist = Decimal(str(row["distance_km"]))
        liters = Decimal(str(row["fuel_liters"]))
        drop = Decimal(str(row["stationary_drop_liters"] or "0"))
        spd = int(row["speeding_events"] or 0)

        entry["trips"] += 1
        entry["total_km"] += dist
        entry["total_liters"] += liters
        entry["speeding_events"] += spd
        if drop >= Decimal("10"):
            entry["siphoned_liters"] += drop
        if liters > Decimal("0") and (dist / liters) < Decimal("4.2"):
            entry["low_kml_trips"] += 1
            expected = dist / Decimal("5.8")
            if liters > expected:
                entry["siphoned_liters"] += (liters - expected)

    scored = []
    for plate, d in by_plate.items():
        kml = (d["total_km"] / d["total_liters"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if d["total_liters"] > 0 else Decimal("0.00")
        fuel_alerts = d["low_kml_trips"] + (1 if d["siphoned_liters"] >= Decimal("10") else 0)
        raw_score = (d["speeding_events"] * 10) + (fuel_alerts * 15)
        score = min(raw_score, 100)
        level = "HIGH" if score >= 70 else ("MEDIUM" if score >= 30 else "LOW")
        loss_tzs = int((d["siphoned_liters"] * DIESEL_PRICE_TZS).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        scored.append({
            "plate_number": plate,
            "make_model": d["make_model"],
            "driver_name": d["driver_name"],
            "trips": d["trips"],
            "avg_kml": float(kml),
            "siphoned_liters": float(d["siphoned_liters"].quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
            "est_loss_tzs": loss_tzs,
            "risk_score": score,
            "risk_level": level,
            "violations": d["speeding_events"] + fuel_alerts,
            "seats": 7,
            "daily_rate_usd": 220.0,
            "risk_source": "standalone fleet log",
        })
    return sorted(scored, key=lambda x: x["risk_score"])

def get_available_vehicles_with_risk(operator_id: str, start_date: str, end_date: str) -> List[Dict[str, Any]]:
    """Standalone-first vehicle & risk lookup from quote_twin.db, with optional fallback to telematics-safety-engine."""
    vehicles = score_standalone_fleet(operator_id)

    if not vehicles and TELEMATICS_DB.exists():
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
