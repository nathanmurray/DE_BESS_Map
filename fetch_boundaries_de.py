#!/usr/bin/env python3
"""
Fetch German Bundesländer (federal states) boundaries from OpenStreetMap.

Germany has 16 Bundesländer. This script fetches their boundaries for display on the map.
This is a simpler alternative to fetching all ~400 Landkreise.
"""

import requests
import json
import time

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Overpass query for German Bundesländer (admin_level=4)
# admin_level=4 in Germany = Bundesländer
OVERPASS_QUERY = """
[out:json][timeout:300];
area["ISO3166-1"="DE"]->.germany;
(
  relation["admin_level"="4"]["boundary"="administrative"](area.germany);
);
out geom;
"""


def fetch_bundeslaender() -> dict:
    """Fetch Bundesländer boundaries from Overpass API and return GeoJSON."""
    print("Fetching German Bundesländer boundaries from OpenStreetMap...")
    print("This may take a couple of minutes...")

    response = requests.post(
        OVERPASS_URL,
        data={"data": OVERPASS_QUERY},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=300
    )
    response.raise_for_status()

    data = response.json()
    elements = data.get("elements", [])

    print(f"Retrieved {len(elements)} Bundesländer")

    features = []

    for element in elements:
        if element["type"] != "relation":
            continue

        tags = element.get("tags", {})
        members = element.get("members", [])

        # Extract name and other properties
        name = tags.get("name", f"State {element['id']}")
        name_en = tags.get("name:en", "")
        iso_code = tags.get("ISO3166-2", "")

        # Build geometry from members
        outer_ways = []
        for member in members:
            if member.get("role") == "outer" and member.get("type") == "way":
                geometry = member.get("geometry", [])
                if geometry:
                    coords = [[point["lon"], point["lat"]] for point in geometry]
                    outer_ways.append(coords)

        if not outer_ways:
            continue

        # Merge connected ways into polygons
        polygons = merge_ways_into_polygons(outer_ways)

        if len(polygons) == 1:
            coordinates = [polygons[0]]
            geometry_type = "Polygon"
        else:
            coordinates = [[poly] for poly in polygons]
            geometry_type = "MultiPolygon"

        feature = {
            "type": "Feature",
            "properties": {
                "name": name,
                "name_en": name_en,
                "LAD24NM": name,  # Match UK format for compatibility
                "iso": iso_code,
                "osmId": element["id"],
            },
            "geometry": {
                "type": geometry_type,
                "coordinates": coordinates
            }
        }

        features.append(feature)

    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    print(f"\nProcessed {len(features)} Bundesländer boundaries")

    return geojson


def merge_ways_into_polygons(ways):
    """Merge ways that share endpoints into continuous polygons."""
    if not ways:
        return []

    # Simple approach: try to connect ways based on shared endpoints
    remaining = list(ways)
    polygons = []

    while remaining:
        # Start a new polygon with the first remaining way
        current = list(remaining.pop(0))

        # Keep trying to extend the polygon
        changed = True
        while changed:
            changed = False
            for i, way in enumerate(remaining):
                # Check if way connects to start of current
                if way[-1] == current[0]:
                    current = way[:-1] + current
                    remaining.pop(i)
                    changed = True
                    break
                elif way[0] == current[0]:
                    current = list(reversed(way))[:-1] + current
                    remaining.pop(i)
                    changed = True
                    break
                # Check if way connects to end of current
                elif way[0] == current[-1]:
                    current = current[:-1] + way
                    remaining.pop(i)
                    changed = True
                    break
                elif way[-1] == current[-1]:
                    current = current[:-1] + list(reversed(way))
                    remaining.pop(i)
                    changed = True
                    break

        # Close the polygon if needed
        if current[0] != current[-1]:
            current.append(current[0])

        polygons.append(current)

    return polygons


def simplify_geometry(geojson: dict, keep_every_n: int = 3) -> dict:
    """
    Simple simplification to reduce file size.
    Keeps every Nth point.
    """
    def simplify_ring(coords, n):
        if len(coords) <= 10:
            return coords

        simplified = coords[::n]

        # Ensure ring is closed
        if simplified[0] != simplified[-1]:
            simplified.append(simplified[0])

        return simplified

    for feature in geojson.get("features", []):
        geom = feature.get("geometry", {})
        geom_type = geom.get("type")
        coords = geom.get("coordinates", [])

        if geom_type == "Polygon":
            geom["coordinates"] = [simplify_ring(ring, keep_every_n) for ring in coords]
        elif geom_type == "MultiPolygon":
            geom["coordinates"] = [
                [simplify_ring(ring, keep_every_n) for ring in polygon]
                for polygon in coords
            ]

    return geojson


def main():
    """Main function to fetch and save Bundesländer boundaries."""
    start_time = time.time()

    geojson = fetch_bundeslaender()

    # Simplify geometry to reduce file size
    print("\nSimplifying geometries...")
    geojson = simplify_geometry(geojson, keep_every_n=2)

    # Save to file
    output_file = "germany-landkreise.geojson"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False)

    # Calculate file size
    file_size = len(json.dumps(geojson))
    print(f"Output size: {file_size / 1024 / 1024:.1f} MB")

    elapsed = time.time() - start_time
    print(f"\nSaved to {output_file}")
    print(f"Completed in {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
