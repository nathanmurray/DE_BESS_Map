#!/usr/bin/env python3
"""
Fetch German substations (Umspannwerke) from OpenStreetMap Overpass API.
Filters for substations with voltage >= 110kV.
"""

import requests
import json
import time
from typing import Optional

# Overpass API servers (primary and fallbacks)
OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

# Overpass query for German substations with voltage info
OVERPASS_QUERY = """
[out:json][timeout:180];
area["ISO3166-1"="DE"]->.germany;
(
  node["power"="substation"]["voltage"](area.germany);
  way["power"="substation"]["voltage"](area.germany);
  relation["power"="substation"]["voltage"](area.germany);
);
out center meta;
"""

# German TSO mapping by region/operator
TSO_MAPPING = {
    "tennet": "TenneT TSO",
    "50hertz": "50Hertz",
    "amprion": "Amprion",
    "transnetbw": "TransnetBW",
    "enbw": "TransnetBW",
}

# Voltage level classification
def classify_voltage(voltage_str: str) -> tuple[Optional[str], float]:
    """
    Parse voltage string and return (display_voltage, numeric_kv).
    OSM stores voltage in volts (e.g., 380000 for 380kV).
    Values < 1000 are ambiguous but likely actual volts (e.g., 750V DC).
    """
    if not voltage_str:
        return None, 0

    # Handle multiple voltages (take highest)
    voltages = []
    for v in voltage_str.replace(" ", "").split(";"):
        try:
            v_num = int(v)
            # OSM standard: voltage in volts
            # Values >= 1000 are definitely volts, convert to kV
            # Values < 1000 are ambiguous - could be:
            #   - Low voltage in volts (750V traction) -> < 1kV
            #   - Already in kV (rare, non-standard) -> keep as-is
            # Since real transmission uses 110000+, treat <1000 as volts
            if v_num >= 1000:
                v_num = v_num // 1000  # Convert volts to kV
            else:
                # Values like 750, 600 are low-voltage (volts), not kV
                # Convert to kV (will be < 1kV, filtered out later)
                v_num = v_num / 1000  # e.g., 750V -> 0.75kV
            voltages.append(v_num)
        except (ValueError, TypeError):
            continue

    if not voltages:
        return None, 0

    max_voltage = max(voltages)

    # Map to standard voltage levels
    if max_voltage >= 380:
        return "380kV", int(max_voltage)
    elif max_voltage >= 220:
        return "220kV", int(max_voltage)
    elif max_voltage >= 110:
        return "110kV", int(max_voltage)
    elif max_voltage >= 60:
        return "60kV", int(max_voltage)
    else:
        return f"{max_voltage:.1f}kV", max_voltage


def get_tso(tags: dict) -> str:
    """Determine TSO from operator or other tags."""
    operator = tags.get("operator", "").lower()

    for key, tso in TSO_MAPPING.items():
        if key in operator:
            return tso

    # Check network tag
    network = tags.get("network", "").lower()
    for key, tso in TSO_MAPPING.items():
        if key in network:
            return tso

    return tags.get("operator", "Unknown")


def get_substation_type(tags: dict) -> str:
    """Determine substation type from tags."""
    substation_type = tags.get("substation", "")

    type_mapping = {
        "transmission": "Transmission",
        "distribution": "Distribution",
        "converter": "Converter",
        "traction": "Traction",
        "industrial": "Industrial",
    }

    return type_mapping.get(substation_type.lower(), "Substation")


def is_railway_substation(tags: dict, substation_type: str) -> bool:
    """Check if substation is railway-related (traction power)."""
    # Check explicit traction type
    if substation_type == "Traction":
        return True

    # Check operator for railway companies
    operator = tags.get("operator", "").lower()
    railway_operators = ["db energie", "bahn", "s-bahn", "deutsche bahn"]
    if any(term in operator for term in railway_operators):
        return True

    return False


def fetch_substations() -> list[dict]:
    """Fetch substations from Overpass API with retry logic."""
    print("Fetching substations from OpenStreetMap Overpass API...")
    print("This may take a few minutes...")

    data = None
    last_error = None

    for server in OVERPASS_SERVERS:
        print(f"Trying server: {server}")
        try:
            response = requests.post(
                server,
                data={"data": OVERPASS_QUERY},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=300
            )
            response.raise_for_status()
            data = response.json()
            print(f"Success with server: {server}")
            break
        except requests.exceptions.RequestException as e:
            last_error = e
            print(f"Server {server} failed: {e}")
            time.sleep(2)  # Brief pause before trying next server
            continue

    if data is None:
        raise Exception(f"All Overpass servers failed. Last error: {last_error}")

    elements = data.get("elements", [])

    print(f"Retrieved {len(elements)} raw elements from OSM")

    substations = []
    seen_coords = set()  # Deduplicate by coordinates
    railway_filtered = 0  # Track filtered railway substations

    for element in elements:
        tags = element.get("tags", {})

        # Get coordinates (center for ways/relations)
        if element["type"] == "node":
            lat = element.get("lat")
            lng = element.get("lon")
        else:
            center = element.get("center", {})
            lat = center.get("lat")
            lng = center.get("lon")

        if not lat or not lng:
            continue

        # Parse voltage
        voltage_str = tags.get("voltage", "")
        display_voltage, numeric_kv = classify_voltage(voltage_str)

        # Filter: only 110kV and above
        if numeric_kv < 110:
            continue

        # Deduplicate by rounded coordinates
        coord_key = (round(lat, 4), round(lng, 4))
        if coord_key in seen_coords:
            continue
        seen_coords.add(coord_key)

        # Determine substation type and filter out railway substations
        substation_type = get_substation_type(tags)
        if is_railway_substation(tags, substation_type):
            railway_filtered += 1
            continue

        # Build substation record
        name = tags.get("name", tags.get("ref", f"Substation {element['id']}"))

        substation = {
            "name": name,
            "type": substation_type,
            "voltage": display_voltage,
            "voltageKv": numeric_kv,
            "operator": tags.get("operator", "Unknown"),
            "tso": get_tso(tags),
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "osmId": element["id"],
            "osmType": element["type"],
        }

        # Optional fields
        if tags.get("ref"):
            substation["ref"] = tags["ref"]
        if tags.get("wikidata"):
            substation["wikidata"] = tags["wikidata"]

        substations.append(substation)

    # Sort by voltage (highest first), then by name
    substations.sort(key=lambda x: (-x["voltageKv"], x["name"]))

    print(f"Filtered out {railway_filtered} railway/traction substations")

    return substations


def main():
    """Main function to fetch and save substations."""
    start_time = time.time()

    substations = fetch_substations()

    # Summary statistics
    voltage_counts = {}
    tso_counts = {}
    type_counts = {}
    for s in substations:
        v = s["voltage"]
        voltage_counts[v] = voltage_counts.get(v, 0) + 1
        tso = s["tso"]
        tso_counts[tso] = tso_counts.get(tso, 0) + 1
        t = s["type"]
        type_counts[t] = type_counts.get(t, 0) + 1

    print(f"\nProcessed {len(substations)} substations (110kV+, excluding railway)")
    print("\nBy voltage level:")
    for v, count in sorted(voltage_counts.items(), key=lambda x: -int(x[0].replace("kV", ""))):
        print(f"  {v}: {count}")

    print("\nBy type:")
    for t, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"  {t}: {count}")

    print("\nBy TSO:")
    for tso, count in sorted(tso_counts.items(), key=lambda x: -x[1]):
        print(f"  {tso}: {count}")

    # Save to file
    output_file = "substations-de.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(substations, f, indent=2, ensure_ascii=False)

    elapsed = time.time() - start_time
    print(f"\nSaved to {output_file}")
    print(f"Completed in {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
