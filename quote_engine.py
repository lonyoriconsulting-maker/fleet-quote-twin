import sqlite3
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, Any, List
from fleet_adapter import get_available_vehicles_with_risk

DB_PATH = Path(__file__).parent / "quote_twin.db"
CENT = Decimal("0.01")

def _money(val: Decimal) -> Decimal:
    return val.quantize(CENT, rounding=ROUND_HALF_UP)

PARK_FEES_USD = {
    "Serengeti": {"adult": Decimal("82.60"), "child": Decimal("23.60")},
    "Ngorongoro": {"adult": Decimal("70.80"), "child": Decimal("23.60")},
    "Tarangire": {"adult": Decimal("59.00"), "child": Decimal("17.70")},
    "Manyara": {"adult": Decimal("59.00"), "child": Decimal("17.70")},
    "Arusha": {"adult": Decimal("59.00"), "child": Decimal("17.70")},
    "Kilimanjaro": {"adult": Decimal("82.60"), "child": Decimal("23.60")},
    "Ndutu": {"adult": Decimal("70.80"), "child": Decimal("23.60")},
    "Mikumi": {"adult": Decimal("35.40"), "child": Decimal("11.80")},
    "Ruaha": {"adult": Decimal("35.40"), "child": Decimal("11.80")},
    "Nyerere": {"adult": Decimal("35.40"), "child": Decimal("11.80")},
}
CRATER_SERVICE_FEE_PER_VEHICLE_USD = Decimal("295.00")

def get_season(travel_date_iso: str) -> str:
    month = date.fromisoformat(travel_date_iso).month
    if month in (6, 7, 8, 9, 10, 12, 1, 2):
        return "high"
    if month in (4, 5):
        return "low"
    return "mid"

def _lookup_lodge(conn: sqlite3.Connection, operator_id: str, park: str, season: str, room_type: str, meal_plan: str) -> Dict[str, Any]:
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
            return {"lodge_name": row[0], "rate_usd": _money(Decimal(str(row[1]))), "meal_plan": row[2], "is_fallback": False}
    return {"lodge_name": f"{park} Partner Camp (Est.)", "rate_usd": Decimal("280.00"), "meal_plan": "FB", "is_fallback": True}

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

    vehicles_needed = max(1, (adults + children + 6) // 7)
    available = get_available_vehicles_with_risk(operator_id, start_dt.isoformat(), end_dt.isoformat())
    if len(available) < vehicles_needed:
        raise ValueError(f"Need {vehicles_needed} vehicles, only {len(available)} available")
    assigned_vehicles = available[:vehicles_needed]
    vehicle_cost = _money(sum(_money(Decimal(str(v["daily_rate_usd"]))) * days for v in assigned_vehicles))

    itinerary = []
    lodge_total = Decimal("0.00")
    park_fee_total = Decimal("0.00")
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
                day_lodge_cost = _money(lodge["rate_usd"] * rooms)
                lodge_name = lodge["lodge_name"]
                meal_plan = lodge["meal_plan"]
            else:
                day_lodge_cost = Decimal("0.00")
                lodge_name = "Departure / Transfer to Arusha or JRO"
                meal_plan = "L"

            lodge_total = _money(lodge_total + day_lodge_cost)

            fees = PARK_FEES_USD.get(park, {"adult": Decimal("70.80"), "child": Decimal("23.60")})
            day_park_fee = _money((fees["adult"] * adults) + (fees["child"] * children))
            if park == "Ngorongoro" and not crater_charged:
                crater_charged = True
                day_park_fee = _money(day_park_fee + (CRATER_SERVICE_FEE_PER_VEHICLE_USD * vehicles_needed))
            park_fee_total = _money(park_fee_total + day_park_fee)

            itinerary.append({
                "day": day_idx + 1,
                "date": day_date,
                "park": park,
                "lodge": lodge_name,
                "meal_plan": meal_plan,
                "rooms": rooms if is_overnight else 0,
                "lodge_cost_usd": float(day_lodge_cost),
                "park_fees_usd": float(day_park_fee),
            })

    subtotal = _money(vehicle_cost + lodge_total + park_fee_total)
    margin_dec = Decimal(str(margin_pct)) / Decimal("100")
    margin_usd = _money(subtotal * margin_dec)
    grand_total_usd = _money(subtotal + margin_usd)
    per_adult_usd = _money(grand_total_usd / Decimal(max(1, adults)))
    deposit_usd = _money(grand_total_usd * Decimal("0.30"))

    warnings = []
    if parsed.get("guessed_date"):
        warnings.append(f"Travel date not found in inquiry; defaulted to {start_dt.isoformat()} (+14 days).")
    if parsed.get("guessed_pax"):
        warnings.append(f"Group size not found in inquiry; defaulted to {adults} adults.")
    if parsed.get("guessed_parks"):
        warnings.append(f"Destination park not found in inquiry; defaulted to {', '.join(parks)}.")
    if fallback_parks:
        warnings.append(f"No CSV rate found for {', '.join(fallback_parks)}; defaulted to $280.00/night estimate.")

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
            "vehicle_total_usd": float(vehicle_cost),
            "lodge_total_usd": float(lodge_total),
            "park_fees_usd": float(park_fee_total),
            "margin_usd": float(margin_usd),
            "grand_total_usd": float(grand_total_usd),
            "per_adult_usd": float(per_adult_usd),
            "deposit_30pct_usd": float(deposit_usd),
        },
    }
