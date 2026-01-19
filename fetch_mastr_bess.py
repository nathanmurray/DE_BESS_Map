#!/usr/bin/env python3
"""
Fetch German battery storage (BESS) data from multiple sources.

Data Sources (in priority order):
1. MaStR (via Zenodo) - Official German registry from Marktstammdatenregister
   - Pre-processed CSV snapshots from open-MaStR project
   - https://zenodo.org/records/14843222
2. Manual list - Known large projects (announced/planned) not yet in MaStR
3. OSM (optional) - OpenStreetMap battery storage data

The script filters for utility-scale battery storage (default >= 50 MW) and
exports to JSON format for use in the map visualization.

Usage:
    python fetch_mastr_bess.py                  # Default settings
    python fetch_mastr_bess.py --no-mastr       # Manual list only (no network)
    python fetch_mastr_bess.py --refresh        # Force re-download from Zenodo
    python fetch_mastr_bess.py --help           # See all options

Output: bess-de.json (configurable with -o flag)
"""

import requests
import json
import time
import zipfile
import io
import xml.etree.ElementTree as ET
from typing import Optional
import os
import csv
from io import StringIO

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False
    print("Warning: pandas not installed. Install with 'pip install pandas' for better CSV parsing.")

# MaStR API endpoints
# The public bulk download contains all registered units
MASTR_DOWNLOAD_URL = "https://download.marktstammdatenregister.de/Gesamtdatenexport.zip"

# Zenodo pre-processed MaStR data (open-MaStR project)
# Updated regularly with pre-processed CSV files from MaStR bulk download
# UNBOXED version contains individual CSV.zip files
# See: https://zenodo.org/records/14843222
ZENODO_RECORD_ID = "14843222"
ZENODO_API_URL = f"https://zenodo.org/api/records/{ZENODO_RECORD_ID}"
# Direct URL to storage CSV (zipped)
ZENODO_STORAGE_FILE_URL = f"https://zenodo.org/api/records/{ZENODO_RECORD_ID}/files/bnetza_mastr_storage_raw.csv.zip/content"

# Local cache file for MaStR data (to avoid re-downloading)
MASTR_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".mastr_cache")
MASTR_CACHE_FILE = os.path.join(MASTR_CACHE_DIR, "storage_raw.csv")

# MaStR status code mapping (German → English)
# Format: German status → (status_key, German full text, English full text)
MASTR_STATUS_MAPPING = {
    "In Betrieb": ("operational", "In Betrieb", "Operational"),
    "In Planung": ("permitted", "In Planung", "Permitted / Planning"),
    "Im Bau": ("construction", "Im Bau", "Under Construction"),
    "Vorübergehend stillgelegt": ("standby", "Vorübergehend stillgelegt", "Temporarily Shut Down"),
    "Dauerhaft stillgelegt": ("decommissioned", "Dauerhaft stillgelegt", "Permanently Shut Down"),
    "Endgültig stillgelegt": ("decommissioned", "Endgültig stillgelegt", "Decommissioned"),
}

# Manual list status translations
MANUAL_STATUS_TRANSLATIONS = {
    "In Betrieb": "Operational",
    "Im Bau": "Under Construction",
    "Genehmigt": "Permitted",
    "In Planung": "Planning",
}

# MaStR technology type for battery storage
MASTR_BATTERY_TECHNOLOGIES = [
    "Batteriespeicher",
    "Lithium",
    "Lithium-Ionen",
    "Blei",
    "Redox-Flow",
    "Natrium-Schwefel",
    "Sonstige Batterie",
]

# Alternatively, use the Overpass API to get battery storage locations from OSM
# as a fallback since MaStR bulk download requires registration
OSM_OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# Overpass query for battery storage in Germany
OSM_BESS_QUERY = """
[out:json][timeout:120];
area["ISO3166-1"="DE"]->.germany;
(
  // Standard power tags for battery storage
  node["power"="generator"]["generator:source"="battery"](area.germany);
  way["power"="generator"]["generator:source"="battery"](area.germany);
  node["power"="plant"]["plant:source"="battery"](area.germany);
  way["power"="plant"]["plant:source"="battery"](area.germany);
  node["power"="storage"]["storage"="battery"](area.germany);
  way["power"="storage"]["storage"="battery"](area.germany);
  node["landuse"="industrial"]["industrial"="battery_storage"](area.germany);
  way["landuse"="industrial"]["industrial"="battery_storage"](area.germany);

  // German name-based searches (case-insensitive)
  node["name"~"Batteriespeicher|Batterie.*speicher|Großspeicher",i](area.germany);
  way["name"~"Batteriespeicher|Batterie.*speicher|Großspeicher",i](area.germany);

  // Proposed/planned battery storage projects
  node["proposed:power"="storage"](area.germany);
  way["proposed:power"="storage"](area.germany);
  node["planned:power"="storage"](area.germany);
  way["planned:power"="storage"](area.germany);
  node["construction:power"="storage"](area.germany);
  way["construction:power"="storage"](area.germany);
);
out center meta;
"""

# German state mapping for Bundesland
BUNDESLAND_MAPPING = {
    "BW": "Baden-Wurttemberg",
    "BY": "Bayern",
    "BE": "Berlin",
    "BB": "Brandenburg",
    "HB": "Bremen",
    "HH": "Hamburg",
    "HE": "Hessen",
    "MV": "Mecklenburg-Vorpommern",
    "NI": "Niedersachsen",
    "NW": "Nordrhein-Westfalen",
    "RP": "Rheinland-Pfalz",
    "SL": "Saarland",
    "SN": "Sachsen",
    "ST": "Sachsen-Anhalt",
    "SH": "Schleswig-Holstein",
    "TH": "Thuringen",
}

# Known large German BESS projects (manual additions for completeness)
# These are major utility-scale battery storage systems >= 50 MW
KNOWN_LARGE_BESS = [
    {
        "name": "Batteriespeicher Jardelund",
        "capacity": 48.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "Eneco Deutschland",
        "lat": 54.8167,
        "lng": 9.2833,
        "planningAuthority": "Schleswig-Holstein",
        "dateCommissioned": "2018-09-01",
        "notes": "One of Germany's largest BESS at commissioning"
    },
    {
        "name": "Batteriespeicher Schwerin",
        "capacity": 53.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "WEMAG AG",
        "lat": 53.6295,
        "lng": 11.3859,
        "planningAuthority": "Mecklenburg-Vorpommern",
        "dateCommissioned": "2017-09-01",
        "notes": "WEMAG battery park"
    },
    {
        "name": "Batteriespeicher Lausitz (Schwarze Pumpe)",
        "capacity": 53.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "LEAG",
        "lat": 51.5356,
        "lng": 14.3556,
        "planningAuthority": "Brandenburg",
        "dateCommissioned": "2020-10-01",
        "notes": "Big Battery at Schwarze Pumpe power plant"
    },
    {
        "name": "Batteriespeicher Philippsburg",
        "capacity": 100.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "EnBW",
        "lat": 49.2544,
        "lng": 8.4431,
        "planningAuthority": "Baden-Wurttemberg",
        "dateCommissioned": None,
        "notes": "At former nuclear power plant site"
    },
    {
        "name": "Batteriespeicher Kupferzell",
        "capacity": 250.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "TransnetBW / EnBW",
        "lat": 49.2272,
        "lng": 9.6894,
        "planningAuthority": "Baden-Wurttemberg",
        "dateCommissioned": None,
        "notes": "Germany's largest planned grid battery"
    },
    {
        "name": "Batteriespeicher Chemnitz",
        "capacity": 50.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "eins energie in sachsen",
        "lat": 50.8294,
        "lng": 12.9252,
        "planningAuthority": "Sachsen",
        "dateCommissioned": "2023-06-01",
        "notes": "Large battery at power plant site"
    },
    {
        "name": "Batteriespeicher Wunsiedel",
        "capacity": 8.4,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "Siemens / SWW Wunsiedel",
        "lat": 50.0389,
        "lng": 12.0028,
        "planningAuthority": "Bayern",
        "dateCommissioned": "2022-09-01",
        "notes": "Part of WUNsiedler Weg Energie"
    },
    {
        "name": "Batteriespeicher Bordesholm",
        "capacity": 15.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "Versorgungsbetriebe Bordesholm",
        "lat": 54.1833,
        "lng": 9.9833,
        "planningAuthority": "Schleswig-Holstein",
        "dateCommissioned": "2019-02-01",
        "notes": "Municipal battery storage"
    },
    {
        "name": "Batteriespeicher Cremzow",
        "capacity": 22.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "ENERTRAG",
        "lat": 53.1500,
        "lng": 14.0667,
        "planningAuthority": "Brandenburg",
        "dateCommissioned": "2020-12-01",
        "notes": "Co-located with wind farm"
    },
    {
        "name": "Batteriespeicher Heilbronn",
        "capacity": 100.0,
        "status": "permitted",
        "statusFull": "Genehmigt",
        "operator": "EnBW",
        "lat": 49.1500,
        "lng": 9.2200,
        "planningAuthority": "Baden-Wurttemberg",
        "dateCommissioned": None,
        "notes": "Planned at power plant site"
    },
    {
        "name": "Batteriespeicher Marsberg",
        "capacity": 204.0,
        "status": "permitted",
        "statusFull": "Genehmigt",
        "operator": "Kyon Energy",
        "lat": 51.4500,
        "lng": 8.8500,
        "planningAuthority": "Nordrhein-Westfalen",
        "dateCommissioned": None,
        "notes": "Large BESS project"
    },
    {
        "name": "Batteriespeicher Osterath",
        "capacity": 100.0,
        "status": "operational",
        "statusFull": "In Betrieb",
        "operator": "Amprion / Fluence",
        "lat": 51.2567,
        "lng": 6.6633,
        "planningAuthority": "Nordrhein-Westfalen",
        "dateCommissioned": "2024-01-01",
        "notes": "Grid-scale battery for TSO Amprion"
    },
    {
        "name": "Batteriespeicher Etzel",
        "capacity": 120.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "Uniper",
        "lat": 53.5000,
        "lng": 7.8500,
        "planningAuthority": "Niedersachsen",
        "dateCommissioned": None,
        "notes": "At gas storage facility"
    },
    {
        "name": "Batteriespeicher Brunsbüttel",
        "capacity": 100.0,
        "status": "permitted",
        "statusFull": "Genehmigt",
        "operator": "RWE",
        "lat": 53.8833,
        "lng": 9.1167,
        "planningAuthority": "Schleswig-Holstein",
        "dateCommissioned": None,
        "notes": "RWE grid battery project"
    },
    {
        "name": "Batteriespeicher Biblis",
        "capacity": 150.0,
        "status": "permitted",
        "statusFull": "Genehmigt",
        "operator": "RWE",
        "lat": 49.7089,
        "lng": 8.4525,
        "planningAuthority": "Hessen",
        "dateCommissioned": None,
        "notes": "At former nuclear power plant"
    },
    {
        "name": "Batteriespeicher Lingen",
        "capacity": 200.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "RWE",
        "lat": 52.5200,
        "lng": 7.3167,
        "planningAuthority": "Niedersachsen",
        "dateCommissioned": None,
        "notes": "At Emsland power plant site"
    },
    {
        "name": "Batteriespeicher Hamm-Uentrop",
        "capacity": 100.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "RWE",
        "lat": 51.6833,
        "lng": 7.9667,
        "planningAuthority": "Nordrhein-Westfalen",
        "dateCommissioned": None,
        "notes": "At former THTR plant site"
    },
    {
        "name": "Batteriespeicher Würgassen",
        "capacity": 100.0,
        "status": "permitted",
        "statusFull": "Genehmigt",
        "operator": "Kyon Energy",
        "lat": 51.6333,
        "lng": 9.4000,
        "planningAuthority": "Nordrhein-Westfalen",
        "dateCommissioned": None,
        "notes": "Large BESS project"
    },
    {
        "name": "Batteriespeicher Lüneburg",
        "capacity": 90.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "Notus Energy",
        "lat": 53.2464,
        "lng": 10.4115,
        "planningAuthority": "Niedersachsen",
        "dateCommissioned": None,
        "notes": "Notus Energy project"
    },
    {
        "name": "Batteriespeicher Neurath",
        "capacity": 170.0,
        "status": "construction",
        "statusFull": "Im Bau",
        "operator": "RWE",
        "lat": 51.0500,
        "lng": 6.6167,
        "planningAuthority": "Nordrhein-Westfalen",
        "dateCommissioned": None,
        "notes": "At coal power plant site"
    },
]


def fetch_bess_from_osm() -> list[dict]:
    """
    Fetch battery storage from OpenStreetMap as a fallback.
    OSM has limited BESS data but provides locations.
    """
    print("Fetching battery storage from OpenStreetMap...")

    response = requests.post(
        OSM_OVERPASS_URL,
        data={"data": OSM_BESS_QUERY},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=180
    )
    response.raise_for_status()

    data = response.json()
    elements = data.get("elements", [])

    print(f"Found {len(elements)} battery storage elements in OSM")

    bess_list = []
    for element in elements:
        tags = element.get("tags", {})

        # Get coordinates
        if element["type"] == "node":
            lat = element.get("lat")
            lng = element.get("lon")
        else:
            center = element.get("center", {})
            lat = center.get("lat")
            lng = center.get("lon")

        if not lat or not lng:
            continue

        # Parse capacity from tags (often in MW or MWh)
        capacity = 0
        for cap_tag in ["generator:output:electricity", "power_output", "capacity"]:
            cap_str = tags.get(cap_tag, "")
            if cap_str:
                try:
                    # Remove units and parse
                    cap_clean = cap_str.lower().replace("mw", "").replace("mwh", "").strip()
                    capacity = float(cap_clean)
                    break
                except (ValueError, TypeError):
                    continue

        is_operational = tags.get("operational") != "no"
        bess = {
            "name": tags.get("name", f"Battery Storage {element['id']}"),
            "capacity": capacity,
            "status": "operational" if is_operational else "planning",
            "statusDE": "In Betrieb" if is_operational else "Geplant",
            "statusEN": "Operational" if is_operational else "Planning",
            "operator": tags.get("operator", "Unknown"),
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "osmId": element["id"],
            "source": "OSM"
        }

        bess_list.append(bess)

    return bess_list


def retry_request(url: str, max_retries: int = 5, timeout: int = 60, base_wait: int = 10) -> Optional[requests.Response]:
    """
    Make an HTTP GET request with exponential backoff retry for rate limiting.
    """
    for attempt in range(max_retries):
        try:
            response = requests.get(url, timeout=timeout, stream=True)

            if response.status_code == 429:
                # Rate limited - wait and retry with longer delays
                wait_time = base_wait * (2 ** attempt)  # 10, 20, 40, 80, 160 seconds
                print(f"Rate limited (429), waiting {wait_time} seconds before retry (attempt {attempt + 1}/{max_retries})...")
                time.sleep(wait_time)
                continue

            response.raise_for_status()

            # If streaming, read the full content
            if hasattr(response, '_content'):
                pass  # Content already loaded
            else:
                _ = response.content  # Force content loading

            return response

        except requests.exceptions.Timeout:
            if attempt < max_retries - 1:
                wait_time = base_wait * (attempt + 1)
                print(f"Request timed out, retrying in {wait_time} seconds...")
                time.sleep(wait_time)
            else:
                print(f"Request timed out after {max_retries} attempts")
                return None

        except requests.exceptions.RequestException as e:
            if attempt < max_retries - 1:
                wait_time = base_wait * (attempt + 1)
                print(f"Request failed ({e}), retrying in {wait_time} seconds...")
                time.sleep(wait_time)
            else:
                print(f"Request failed after {max_retries} attempts: {e}")
                return None

    return None


def get_zenodo_storage_file_url() -> Optional[str]:
    """
    Get the download URL for the storage CSV file from Zenodo.
    The Zenodo API returns metadata including file download links.
    """
    print("Fetching Zenodo record metadata...")

    try:
        response = retry_request(ZENODO_API_URL, max_retries=3)
        if not response:
            return None

        record = response.json()

        # Find the storage file in the record's files
        files = record.get("files", [])
        for file_info in files:
            filename = file_info.get("key", "")
            # Look for storage-related CSV files (may be zipped)
            if "storage" in filename.lower() and ("_raw" in filename.lower()) and filename.endswith((".csv", ".csv.zip")):
                # Prefer the content link for direct download
                download_url = file_info.get("links", {}).get("self")
                if download_url:
                    # Append /content to get the actual file content
                    if not download_url.endswith("/content"):
                        download_url = download_url + "/content"
                    print(f"Found storage file: {filename}")
                    return download_url

        # If no specific storage file, look for any CSV that might contain storage data
        for file_info in files:
            filename = file_info.get("key", "")
            if filename.endswith((".csv", ".csv.zip")):
                print(f"Available data files: {filename}")

        print("Warning: Could not find storage CSV in Zenodo record")
        return None

    except Exception as e:
        print(f"Error fetching Zenodo metadata: {e}")
        return None


def get_cached_csv() -> Optional[str]:
    """
    Check if we have a cached CSV file and return its content.
    Returns None if no cache exists or cache is older than 7 days.
    """
    if not os.path.exists(MASTR_CACHE_FILE):
        return None

    # Check cache age
    cache_age_days = (time.time() - os.path.getmtime(MASTR_CACHE_FILE)) / (24 * 3600)
    if cache_age_days > 7:
        print(f"Cache is {cache_age_days:.1f} days old, refreshing...")
        return None

    try:
        with open(MASTR_CACHE_FILE, 'r', encoding='utf-8') as f:
            content = f.read()
            print(f"Using cached MaStR data ({cache_age_days:.1f} days old)")
            return content
    except Exception as e:
        print(f"Error reading cache: {e}")
        return None


def save_to_cache(csv_content: str) -> None:
    """
    Save CSV content to local cache.
    """
    try:
        os.makedirs(MASTR_CACHE_DIR, exist_ok=True)
        with open(MASTR_CACHE_FILE, 'w', encoding='utf-8') as f:
            f.write(csv_content)
        print(f"Saved to cache: {MASTR_CACHE_FILE}")
    except Exception as e:
        print(f"Warning: Could not save to cache: {e}")


def fetch_bess_from_zenodo(min_capacity_mw: float = 50.0, use_cache: bool = True) -> list[dict]:
    """
    Fetch battery storage data from Zenodo pre-processed MaStR data.

    The open-MaStR project publishes pre-processed CSV snapshots of MaStR data.
    This function downloads and filters the storage units CSV.

    Args:
        min_capacity_mw: Minimum capacity threshold in MW
        use_cache: Whether to use local cache (default True)

    Returns:
        List of BESS assets from MaStR
    """
    print(f"\nFetching MaStR storage data (>= {min_capacity_mw} MW)...")

    # Check for cached data FIRST - before any network calls
    csv_content = None
    if use_cache:
        csv_content = get_cached_csv()
        if csv_content:
            # Parse and return immediately - no network needed
            bess_list = parse_mastr_storage_csv(csv_content, min_capacity_mw)
            print(f"Found {len(bess_list)} battery storage units >= {min_capacity_mw} MW in MaStR")
            return bess_list

    # Only reach here if no cache - now try network
    print("No cache found, downloading from Zenodo...")

    # Use direct URL to avoid API rate limiting
    storage_url = ZENODO_STORAGE_FILE_URL

    try:
        print(f"Downloading storage data (this may take a moment, file is ~236MB zipped)...")
        response = retry_request(storage_url, max_retries=5, timeout=300, base_wait=15)

        if not response:
            print("Failed to download storage data after retries")
            print("Tip: Try again later or manually download from https://zenodo.org/records/14843222")
            return []

        # Check if it's a ZIP file (content starts with ZIP signature or URL ends with .zip)
        content = response.content
        is_zip = content[:4] == b'PK\x03\x04' or storage_url.endswith('.zip')

        if is_zip:
            print("Extracting CSV from ZIP archive...")
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as zf:
                    # Find the CSV file in the archive
                    csv_files = [f for f in zf.namelist() if f.endswith('.csv')]
                    if not csv_files:
                        print("No CSV file found in ZIP archive")
                        return []

                    csv_filename = csv_files[0]
                    print(f"Reading {csv_filename}...")

                    with zf.open(csv_filename) as csv_file:
                        csv_content = csv_file.read().decode('utf-8')

            except zipfile.BadZipFile:
                print("Error: Downloaded file is not a valid ZIP archive")
                return []
        else:
            csv_content = content.decode('utf-8')

        # Save to cache for future use
        if use_cache:
            save_to_cache(csv_content)

        # Parse CSV
        bess_list = parse_mastr_storage_csv(csv_content, min_capacity_mw)
        print(f"Found {len(bess_list)} battery storage units >= {min_capacity_mw} MW in MaStR")
        return bess_list

    except requests.exceptions.HTTPError as e:
        print(f"HTTP error downloading from Zenodo: {e}")
        print("The Zenodo record structure may have changed. Check https://zenodo.org/records/14843222")
        return []
    except Exception as e:
        print(f"Error fetching from Zenodo: {e}")
        import traceback
        traceback.print_exc()
        return []


def parse_mastr_storage_csv(csv_content: str, min_capacity_mw: float = 50.0) -> list[dict]:
    """
    Parse MaStR storage CSV and filter for utility-scale battery storage.

    Key columns in MaStR storage data:
    - EinheitMastrNummer: Unique unit ID
    - Nettonennleistung: Net rated capacity in kW
    - Bruttoleistung: Gross capacity in kW
    - Speichertechnologie: Storage technology type
    - Inbetriebnahmedatum: Commissioning date
    - EinheitBetriebsstatus: Operating status
    - Laengengrad/Breitengrad: Longitude/Latitude (WGS84)
    - Ort, Postleitzahl, Bundesland: Location info
    - NameStromerzeugungseinheit: Unit name
    - Betreiber: Operator name

    Args:
        csv_content: Raw CSV content as string
        min_capacity_mw: Minimum capacity threshold in MW

    Returns:
        List of filtered BESS assets
    """
    min_capacity_kw = min_capacity_mw * 1000  # Convert MW to kW
    bess_list = []

    if HAS_PANDAS:
        return parse_mastr_storage_csv_pandas(csv_content, min_capacity_kw)

    # Fallback to standard CSV parsing
    print("Using standard CSV parser (install pandas for better performance)")

    try:
        # Detect delimiter by checking first line
        first_line = csv_content.split('\n')[0]
        delimiter = ',' if first_line.count(',') > first_line.count(';') else ';'

        reader = csv.DictReader(StringIO(csv_content), delimiter=delimiter)

        for row in reader:
            # Check if it's battery storage (column name varies)
            tech = row.get("Batterietechnologie") or row.get("Speichertechnologie", "")
            if not any(bt.lower() in tech.lower() for bt in MASTR_BATTERY_TECHNOLOGIES):
                continue

            # Get capacity (try Nettonennleistung first, then Bruttoleistung)
            capacity_str = row.get("Nettonennleistung") or row.get("Bruttoleistung") or "0"
            try:
                capacity_kw = float(capacity_str.replace(",", "."))
            except (ValueError, TypeError):
                continue

            # Filter by minimum capacity
            if capacity_kw < min_capacity_kw:
                continue

            # Get coordinates
            try:
                lat = float(row.get("Breitengrad", "0").replace(",", "."))
                lng = float(row.get("Laengengrad", "0").replace(",", "."))
            except (ValueError, TypeError):
                continue

            # Skip entries without valid coordinates
            if lat == 0 or lng == 0 or not (47 <= lat <= 55) or not (5 <= lng <= 16):
                continue

            # Map status
            mastr_status = row.get("EinheitBetriebsstatus", "")
            status_tuple = MASTR_STATUS_MAPPING.get(mastr_status, ("unknown", mastr_status, mastr_status))
            status, status_full_de, status_full_en = status_tuple if len(status_tuple) == 3 else (status_tuple[0], status_tuple[1], status_tuple[1])

            # Build BESS entry
            name = row.get("NameStromerzeugungseinheit") or row.get("EinheitMastrNummer", "Unknown")
            operator = row.get("Betreiber", "Unknown")
            bundesland = row.get("Bundesland", "")
            ort = row.get("Ort", "")
            plz = row.get("Postleitzahl", "")

            # Format name if generic
            if not name or name == "Unknown":
                name = f"Batteriespeicher {ort}" if ort else f"BESS {row.get('EinheitMastrNummer', '')}"

            date_commissioned = row.get("Inbetriebnahmedatum")
            if date_commissioned:
                # Format: DD.MM.YYYY → YYYY-MM-DD
                try:
                    parts = date_commissioned.split(".")
                    if len(parts) == 3:
                        date_commissioned = f"{parts[2]}-{parts[1]}-{parts[0]}"
                except:
                    pass

            bess = {
                "name": name,
                "capacity": round(capacity_kw / 1000, 1),  # Convert back to MW
                "status": status,
                "statusDE": status_full_de,
                "statusEN": status_full_en,
                "operator": operator if operator != "Unknown" else None,
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "planningAuthority": bundesland,
                "location": f"{plz} {ort}".strip() if plz or ort else None,
                "dateCommissioned": date_commissioned if status == "operational" else None,
                "mastrId": row.get("EinheitMastrNummer"),
                "source": "MaStR"
            }

            bess_list.append(bess)

    except Exception as e:
        print(f"Error parsing CSV: {e}")

    return bess_list


def parse_mastr_storage_csv_pandas(csv_content: str, min_capacity_kw: float) -> list[dict]:
    """
    Parse MaStR storage CSV using pandas for better performance.
    """
    try:
        df = pd.read_csv(
            StringIO(csv_content),
            delimiter=';',
            decimal=',',
            encoding='utf-8',
            low_memory=False
        )

        print(f"Loaded {len(df)} total storage units from MaStR")

        # Column name variations (MaStR format can vary)
        capacity_col = None
        for col in ["Nettonennleistung", "NettoNennleistung", "Bruttoleistung"]:
            if col in df.columns:
                capacity_col = col
                break

        if not capacity_col:
            print(f"Warning: Could not find capacity column. Available columns: {list(df.columns)[:20]}")
            return []

        # Filter for battery storage technology
        tech_col = None
        for col in ["Speichertechnologie", "Technologie"]:
            if col in df.columns:
                tech_col = col
                break

        if tech_col:
            # Build filter for battery technologies
            battery_mask = df[tech_col].str.lower().str.contains(
                '|'.join([bt.lower() for bt in MASTR_BATTERY_TECHNOLOGIES]),
                na=False
            )
            df = df[battery_mask]
            print(f"Filtered to {len(df)} battery storage units")

        # Filter by capacity
        df[capacity_col] = pd.to_numeric(df[capacity_col], errors='coerce')
        df = df[df[capacity_col] >= min_capacity_kw]
        print(f"Filtered to {len(df)} units >= {min_capacity_kw/1000} MW")

        # Filter by valid coordinates (Germany: ~47-55°N, 5-16°E)
        lat_col = "Breitengrad" if "Breitengrad" in df.columns else None
        lng_col = "Laengengrad" if "Laengengrad" in df.columns else None

        if lat_col and lng_col:
            df[lat_col] = pd.to_numeric(df[lat_col], errors='coerce')
            df[lng_col] = pd.to_numeric(df[lng_col], errors='coerce')

            valid_coords = (
                (df[lat_col] >= 47) & (df[lat_col] <= 55) &
                (df[lng_col] >= 5) & (df[lng_col] <= 16)
            )
            df = df[valid_coords]
            print(f"Filtered to {len(df)} units with valid German coordinates")

        # Convert to list of dicts
        bess_list = []
        status_col = "EinheitBetriebsstatus" if "EinheitBetriebsstatus" in df.columns else None

        for _, row in df.iterrows():
            capacity_mw = round(row[capacity_col] / 1000, 1)

            # Map status
            mastr_status = str(row.get(status_col, "")) if status_col else ""
            status_tuple = MASTR_STATUS_MAPPING.get(mastr_status, ("unknown", mastr_status, mastr_status))
            status, status_full_de, status_full_en = status_tuple if len(status_tuple) == 3 else (status_tuple[0], status_tuple[1], status_tuple[1])

            # Get name
            name = row.get("NameStromerzeugungseinheit") or row.get("EinheitMastrNummer", "Unknown")
            if pd.isna(name) or name == "Unknown":
                ort = row.get("Ort", "")
                name = f"Batteriespeicher {ort}" if not pd.isna(ort) and ort else f"BESS {row.get('EinheitMastrNummer', '')}"

            # Get operator
            operator = row.get("Betreiber")
            if pd.isna(operator):
                operator = None

            # Get commissioning date
            date_commissioned = row.get("Inbetriebnahmedatum")
            if pd.notna(date_commissioned):
                try:
                    if isinstance(date_commissioned, str):
                        parts = date_commissioned.split(".")
                        if len(parts) == 3:
                            date_commissioned = f"{parts[2]}-{parts[1]}-{parts[0]}"
                    else:
                        date_commissioned = str(date_commissioned)[:10]
                except:
                    date_commissioned = None
            else:
                date_commissioned = None

            # Get location info
            bundesland = row.get("Bundesland", "")
            ort = row.get("Ort", "")
            plz = row.get("Postleitzahl", "")

            if pd.isna(bundesland):
                bundesland = ""
            if pd.isna(ort):
                ort = ""
            if pd.isna(plz):
                plz = ""

            location = f"{plz} {ort}".strip() if plz or ort else None

            lat = round(float(row[lat_col]), 6) if lat_col and pd.notna(row[lat_col]) else None
            lng = round(float(row[lng_col]), 6) if lng_col and pd.notna(row[lng_col]) else None

            if lat is None or lng is None:
                continue

            bess = {
                "name": str(name),
                "capacity": capacity_mw,
                "status": status,
                "statusDE": status_full_de,
                "statusEN": status_full_en,
                "operator": str(operator) if operator else None,
                "lat": lat,
                "lng": lng,
                "planningAuthority": str(bundesland) if bundesland else None,
                "location": location,
                "dateCommissioned": date_commissioned if status == "operational" else None,
                "mastrId": str(row.get("EinheitMastrNummer", "")),
                "source": "MaStR"
            }

            bess_list.append(bess)

        return bess_list

    except Exception as e:
        print(f"Error parsing CSV with pandas: {e}")
        import traceback
        traceback.print_exc()
        return []


def coords_within_distance(coord1: tuple, coord2: tuple, km: float = 1.0) -> bool:
    """
    Check if two coordinates are within a given distance (in km).
    Uses simple approximation suitable for Germany (lat ~50°N).
    """
    lat1, lng1 = coord1
    lat2, lng2 = coord2

    # At 50°N: 1° lat ≈ 111 km, 1° lng ≈ 71 km
    lat_diff_km = abs(lat1 - lat2) * 111
    lng_diff_km = abs(lng1 - lng2) * 71

    distance = (lat_diff_km**2 + lng_diff_km**2) ** 0.5
    return distance <= km


def is_duplicate_location(new_entry: dict, existing_list: list[dict], threshold_km: float = 1.0) -> bool:
    """
    Check if a BESS entry is a duplicate based on location proximity.
    """
    new_coord = (new_entry["lat"], new_entry["lng"])

    for existing in existing_list:
        existing_coord = (existing["lat"], existing["lng"])
        if coords_within_distance(new_coord, existing_coord, threshold_km):
            return True

    return False


def fetch_bess_data(min_capacity_mw: float = 50.0, use_mastr: bool = True, use_osm: bool = False) -> list[dict]:
    """
    Get BESS data combining MaStR registry, manual list, and optionally OSM data.

    Data source priority:
    1. MaStR (via Zenodo) - Official German registry, most comprehensive
    2. Manual list - Known projects not yet in MaStR (announced/planned)
    3. OSM (optional) - Limited coverage but can catch some smaller projects

    Args:
        min_capacity_mw: Minimum capacity threshold in MW (default 50 MW)
        use_mastr: Whether to fetch from MaStR/Zenodo (default True)
        use_osm: Whether to fetch from OSM (default False, limited utility-scale data)

    Returns:
        List of BESS assets
    """
    print(f"\nCompiling German battery storage data (>= {min_capacity_mw} MW)...")

    bess_list = []
    seen_coords = set()

    # 1. Fetch from MaStR (primary source)
    if use_mastr:
        try:
            mastr_bess = fetch_bess_from_zenodo(min_capacity_mw)

            for entry in mastr_bess:
                coord_key = (round(entry["lat"], 2), round(entry["lng"], 2))
                if coord_key not in seen_coords:
                    bess_list.append(entry)
                    seen_coords.add(coord_key)

            print(f"Added {len(bess_list)} BESS from MaStR")

        except Exception as e:
            print(f"Warning: Could not fetch MaStR data: {e}")

    # 2. Add known large projects (for announced/pipeline not yet in MaStR)
    manual_added = 0
    for project in KNOWN_LARGE_BESS:
        if project["capacity"] >= min_capacity_mw:
            status_de = project["statusFull"]
            status_en = MANUAL_STATUS_TRANSLATIONS.get(status_de, status_de)
            bess = {
                "name": project["name"],
                "capacity": project["capacity"],
                "status": project["status"],
                "statusDE": status_de,
                "statusEN": status_en,
                "operator": project["operator"],
                "lat": project["lat"],
                "lng": project["lng"],
                "planningAuthority": project["planningAuthority"],
                "dateCommissioned": project.get("dateCommissioned"),
                "notes": project.get("notes", ""),
                "source": "manual"
            }

            # Check if this location is already covered by MaStR data
            if not is_duplicate_location(bess, bess_list, threshold_km=2.0):
                bess_list.append(bess)
                seen_coords.add((round(bess["lat"], 2), round(bess["lng"], 2)))
                manual_added += 1
                print(f"  Added from manual list: {bess['name']} ({bess['capacity']} MW)")

    print(f"Added {manual_added} unique entries from manual list")

    # 3. Optionally augment with OSM data (disabled by default as limited utility-scale coverage)
    if use_osm:
        try:
            osm_bess = fetch_bess_from_osm()

            osm_added = 0
            for osm_entry in osm_bess:
                if osm_entry["capacity"] >= min_capacity_mw:
                    if not is_duplicate_location(osm_entry, bess_list, threshold_km=1.0):
                        bess_list.append(osm_entry)
                        osm_added += 1
                        print(f"  Added from OSM: {osm_entry['name']} ({osm_entry['capacity']} MW)")

            if osm_added > 0:
                print(f"Added {osm_added} entries from OSM")

        except Exception as e:
            print(f"Warning: Could not fetch OSM data: {e}")

    # Sort by capacity (largest first)
    bess_list.sort(key=lambda x: -x["capacity"])

    # Summary of sources
    source_counts = {}
    for bess in bess_list:
        src = bess.get("source", "unknown")
        source_counts[src] = source_counts.get(src, 0) + 1

    print(f"\nTotal BESS collected: {len(bess_list)}")
    print("By source:")
    for src, count in sorted(source_counts.items()):
        print(f"  {src}: {count}")

    return bess_list


def main():
    """Main function to fetch and save BESS data."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Fetch German battery storage (BESS) data from MaStR registry",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Data Sources:
  - MaStR (via Zenodo): Official German registry, most comprehensive (default: enabled)
  - Manual list: Known projects not yet in MaStR (always included)
  - OSM: OpenStreetMap data (default: disabled, limited utility-scale coverage)

Examples:
  %(prog)s                       # Use all default settings
  %(prog)s --no-mastr            # Skip MaStR, use only manual list
  %(prog)s --refresh             # Force refresh of cached MaStR data
  %(prog)s --min-capacity 100    # Only include BESS >= 100 MW
  %(prog)s --include-osm         # Also fetch from OpenStreetMap
        """
    )
    parser.add_argument(
        "--min-capacity", type=float, default=50.0,
        help="Minimum capacity threshold in MW (default: 50)"
    )
    parser.add_argument(
        "--no-mastr", action="store_true",
        help="Skip fetching from MaStR/Zenodo"
    )
    parser.add_argument(
        "--include-osm", action="store_true",
        help="Also fetch from OpenStreetMap"
    )
    parser.add_argument(
        "--refresh", action="store_true",
        help="Force refresh of cached MaStR data"
    )
    parser.add_argument(
        "-o", "--output", default="bess-de.json",
        help="Output filename (default: bess-de.json)"
    )

    args = parser.parse_args()

    start_time = time.time()

    # Clear cache if refresh requested
    if args.refresh and os.path.exists(MASTR_CACHE_FILE):
        print(f"Removing cached data: {MASTR_CACHE_FILE}")
        os.remove(MASTR_CACHE_FILE)

    # Fetch BESS data
    bess_list = fetch_bess_data(
        min_capacity_mw=args.min_capacity,
        use_mastr=not args.no_mastr,
        use_osm=args.include_osm
    )

    # Summary statistics
    status_counts = {}
    region_counts = {}
    total_capacity = 0
    operational_capacity = 0

    for bess in bess_list:
        status = bess["status"]
        status_counts[status] = status_counts.get(status, 0) + 1

        region = bess.get("planningAuthority", "Unknown")
        region_counts[region] = region_counts.get(region, 0) + 1

        total_capacity += bess["capacity"]
        if status == "operational":
            operational_capacity += bess["capacity"]

    print(f"\nTotal BESS assets: {len(bess_list)}")
    print(f"Total capacity: {total_capacity:.1f} MW")
    print(f"Operational capacity: {operational_capacity:.1f} MW")

    print("\nBy status:")
    for status, count in sorted(status_counts.items()):
        print(f"  {status}: {count}")

    print("\nBy region:")
    for region, count in sorted(region_counts.items(), key=lambda x: -x[1]):
        print(f"  {region}: {count}")

    # Save to file
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(bess_list, f, indent=2, ensure_ascii=False)

    elapsed = time.time() - start_time
    print(f"\nSaved to {args.output}")
    print(f"Completed in {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
