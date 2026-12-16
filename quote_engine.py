import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Any, List
from fleet_adapter import get_available_vehicles_with_risk

DB_PATH = Path(__file__).parent / "quote_twin.db"

# Standard Northern Circuit conservation/park fees (USD per person/day, deterministic)
PARK_FEES_USD = {
    "Serengeti": {"adult": 82.6, "child": 23.6},
    "Ngorongoro": {"adult": 70.8, "child": 23.6},
    "Tarangire": {"adult": 59.0, "child": 17.7},
    "Manyara": {"adult": 59.0, "child": 17.7},
    "Arusha": {"adult": 59.0, "child": 17.7},
    "Kilimanjaro": {"adult": 82.6, "child": 23.6},
    "Ndutu": {"adult": 70.8, "child": 23.6},
    "Mikumi": {"adult": 35.4, "child": 11.8},
    "Ruaha": {"adult": 35.4, "child": 11.8},
    "Nyerere": {"adult": 35.4, "child": 11.8},
}
CRATER_SERVICE_FEE_PER_VEHICLE_USD = 295.0

def get_season(travel_date_iso: str) -> str:
    month = date.fromisoformat(travel_date_iso).month
    if month in (6, 7, 8, 9, 10, 12, 1, 2):
        return "high"
    if month in (4, 5):
        return "low"
    return "mid"

def _lookup_lodge(conn: sqlite3.Connection, operator_id: str, park: str, season: str, room_type: str, meal_plan: str) -> Dict[str, Any]:
    # Exact match -> fallback any meal plan -> fallback any season -> deterministic default
    queries = [
        ("SELECT lodge_name, rate_usd, meal_plan FROM lodge_rates WHERE operator_id=? AND park_zone=? AND season=? AND room_type=? AND meal_plan=? LIMIT 1",
         (operator_id, park, season, room_type, meal_plan)),
        ("SELECT lodge_name, rate_usd, meal_plan FROM lodge_rates WHERE operator_id=? AND park_zone=? AND season=? LIMIT 1",
         (operator_id, park, season)),
        ("SELECT lodge_name, rate_usd, meal_plan FROM lodge_rates WHERE operator_id=? AND park_zone=? LIMIT 1",
         (operator_id, park)),
    ]
    for sql, params in queries:
        row = conn.execute(sql, params).fetchone()
        if row:
            return {"lodge_name": row[0], "rate_usd": float(row[1]), "meal_plan": row[2], "is_fallback": False}
    return {"lodge_name": f"{park} Partner Camp (Est.)", "rate_usd": 280.0, "meal_plan": "FB", "is_fallback": True}

def build_quote(parsed: Dict[str, Any], operator_id: str, margin_pct: float = 15.0) -> Dict[str, Any]:
    start_dt = date.fromisoformat(parsed["start_date"])
    days = int(parsed["days"])
    nights = int(parsed["nights"])
    end_dt = start_dt + timedelta(days=days - 1)
    season = get_season(parsed["start_date"])

    adults = int(parsed["adults"])
    children = int(parsed["children"])
    rooms = int(parsed["rooms"])
    parks: List[str] = parsed["parks"]

    # 1. Assign lowest-risk available 4x4 vehicle(s)
    vehicles_needed = max(1, (adults + children + 6) // 7)
    available = get_available_vehicles_with_risk(operator_id, start_dt.isoformat(), end_dt.isoformat())
    if len(available) < vehicles_needed:
        raise ValueError(f"Need {vehicles_needed} vehicles, only {len(available)} available")
    assigned_vehicles = available[:vehicles_needed]
    vehicle_cost = sum(v["daily_rate_usd"] * days for v in assigned_vehicles)

    # 2. Allocate lodges per night (nights) and TANAPA/NCAA conservation permits per day (days)
    itinerary = []
    lodge_total = 0.0
    park_fee_total = 0.0
    crater_charged = False
    fallback_parks = []

    with sqlite3.connect(DB_PATH) as conn:
        for day_idx in range(days):
            park = parks[day_idx % len(parks)]
            day_date = (start_dt + timedelta(days=day_idx)).isoformat()
            is_overnight = day_idx < nights

            if is_overnight:
                lodge = _lookup_lodge(conn, operator_id, park, season, parsed["room_type"], parsed["meal_plan"])
                if lodge.get("is_fallback") and park not in fallback_parks:
                    fallback_parks.append(park)
                day_lodge_cost = lodge["rate_usd"] * rooms
                lodge_name = lodge["lodge_name"]
                meal_plan = lodge["meal_plan"]
            else:
                day_lodge_cost = 0.0
                lodge_name = "Departure / Transfer to Arusha or JRO"
                meal_plan = "L"

            lodge_total += day_lodge_cost

            fees = PARK_FEES_USD.get(park, {"adult": 70.8, "child": 23.6})
            day_park_fee = (fees["adult"] * adults) + (fees["child"] * children)
            if park == "Ngorongoro" and not crater_charged:  # one NCAA crater descent per trip
                crater_charged = True
                day_park_fee += CRATER_SERVICE_FEE_PER_VEHICLE_USD * vehicles_needed
            park_fee_total += day_park_fee

            itinerary.append({
                "day": day_idx + 1,
                "date": day_date,
                "park": park,
                "lodge": lodge_name,
                "meal_plan": meal_plan,
                "rooms": rooms if is_overnight else 0,
                "lodge_cost_usd": round(day_lodge_cost, 2),
                "park_fees_usd": round(day_park_fee, 2),
            })

    subtotal = vehicle_cost + lodge_total + park_fee_total
    margin_usd = round(subtotal * (margin_pct / 100.0), 2)
    grand_total_usd = round(subtotal + margin_usd, 2)
    per_adult_usd = round(grand_total_usd / max(1, adults), 2)

    warnings = []
    if parsed.get("guessed_date"):
        warnings.append(f"Travel date not found in inquiry; defaulted to {start_dt.isoformat()} (+14 days).")
    if parsed.get("guessed_pax"):
        warnings.append(f"Group size not found in inquiry; defaulted to {adults} adults.")
    if parsed.get("guessed_parks"):
        warnings.append(f"Destination park not found in inquiry; defaulted to {', '.join(parks)}.")
    if fallback_parks:
        warnings.append(f"No CSV rate found for {', '.join(fallback_parks)}; defaulted to $280.00/night estimate.")

    deposit_usd = round(grand_total_usd * 0.30, 2)
    quote_ref = f"QT-{start_dt.strftime('%y%m%d')}-{adults}PAX"
    wire_verify_url = f"https://workers.dev{quote_ref}&amount={deposit_usd:.2f}"

    return {
        "warnings": warnings,
        "wire_verify_url": wire_verify_url,
        "quote_ref": quote_ref,
        "operator_id": operator_id,
        "client_name": parsed.get("client_name", "Valued Guest"),
        "start_date": start_dt.isoformat(),
        "end_date": end_dt.isoformat(),
        "days": days,
        "nights": nights,
        "season": season.upper(),
        "adults": adults,
        "children": children,
        "rooms": rooms,
        "vehicles": assigned_vehicles,
        "itinerary": itinerary,
        "breakdown": {
            "vehicle_total_usd": round(vehicle_cost, 2),
            "lodge_total_usd": round(lodge_total, 2),
            "park_fees_usd": round(park_fee_total, 2),
            "margin_usd": margin_usd,
            "grand_total_usd": grand_total_usd,
            "per_adult_usd": per_adult_usd,
            "deposit_30pct_usd": deposit_usd,
        },
    }
