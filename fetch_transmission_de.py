#!/usr/bin/env python3
"""
Fetch German transmission lines from OpenStreetMap Overpass API.
Filters for lines with voltage >= 110kV.
"""

import requests
import json
import time

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Overpass query for German transmission lines
# We fetch ways with power=line and voltage info
OVERPASS_QUERY = """
[out:json][timeout:300];
area["ISO3166-1"="DE"]->.germany;
(
  way["power"="line"]["voltage"](area.germany);
);
out geom;
"""


def parse_voltage(voltage_str: str) -> int:
    """
    Parse voltage string and return numeric kV value.
    Takes highest voltage if multiple are specified.
    """
    if not voltage_str:
        return 0

    voltages = []
    for v in voltage_str.replace(" ", "").split(";"):
        try:
            v_num = int(v)
            if v_num >= 1000:  # Assume volts, convert to kV
                v_num = v_num // 1000
            voltages.append(v_num)
        except (ValueError, TypeError):
            continue

    return max(voltages) if voltages else 0


def fetch_transmission_lines() -> dict:
    """Fetch transmission lines from Overpass API and return GeoJSON."""
    print("Fetching transmission lines from OpenStreetMap Overpass API...")
    print("This may take several minutes for all of Germany...")

    response = requests.post(
        OVERPASS_URL,
        data={"data": OVERPASS_QUERY},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=600
    )
    response.raise_for_status()

    data = response.json()
    elements = data.get("elements", [])

    print(f"Retrieved {len(elements)} raw line elements from OSM")

    features = []
    voltage_counts = {"380": 0, "220": 0, "110": 0}

    for element in elements:
        if element["type"] != "way":
            continue

        tags = element.get("tags", {})
        geometry = element.get("geometry", [])

        if not geometry or len(geometry) < 2:
            continue

        # Parse voltage
        voltage_kv = parse_voltage(tags.get("voltage", ""))

        # Filter: only 110kV and above
        if voltage_kv < 110:
            continue

        # Map to standard voltage categories
        if voltage_kv >= 380:
            voltage_category = "380"
        elif voltage_kv >= 220:
            voltage_category = "220"
        else:
            voltage_category = "110"

        voltage_counts[voltage_category] += 1

        # Build GeoJSON feature
        coordinates = [[point["lon"], point["lat"]] for point in geometry]

        feature = {
            "type": "Feature",
            "properties": {
                "OPERATING_": voltage_category,  # Match UK format for compatibility
                "voltage": voltage_kv,
                "name": tags.get("name", ""),
                "ref": tags.get("ref", ""),
                "operator": tags.get("operator", ""),
                "cables": tags.get("cables", ""),
                "circuits": tags.get("circuits", ""),
                "osmId": element["id"],
            },
            "geometry": {
                "type": "LineString",
                "coordinates": coordinates
            }
        }

        features.append(feature)

    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    print(f"\nProcessed {len(features)} transmission lines (110kV+)")
    print("\nBy voltage level:")
    for v, count in sorted(voltage_counts.items(), key=lambda x: -int(x[0])):
        print(f"  {v}kV: {count}")

    return geojson


def main():
    """Main function to fetch and save transmission lines."""
    start_time = time.time()

    geojson = fetch_transmission_lines()

    # Save to file
    output_file = "transmission-lines-de.geojson"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False)

    elapsed = time.time() - start_time
    print(f"\nSaved to {output_file}")
    print(f"Completed in {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
