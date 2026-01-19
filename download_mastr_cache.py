#!/usr/bin/env python3
"""
Download MaStR storage data from Zenodo with robust retry handling.
Run this once to populate the cache, then use fetch_mastr_bess.py.
"""

import os
import sys
import time
import zipfile
import io

try:
    import requests
except ImportError:
    print("Error: requests library required. Install with: pip install requests")
    sys.exit(1)

ZENODO_URL = "https://zenodo.org/api/records/14843222/files/bnetza_mastr_storage_raw.csv.zip/content"
CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".mastr_cache")
CACHE_FILE = os.path.join(CACHE_DIR, "storage_raw.csv")


def download_with_retry(url: str, max_retries: int = 10, chunk_size: int = 8192) -> bytes:
    """Download a file with retry logic for rate limiting."""

    for attempt in range(max_retries):
        try:
            print(f"Attempt {attempt + 1}/{max_retries}...")

            response = requests.get(url, stream=True, timeout=60)

            if response.status_code == 429:
                # Rate limited
                retry_after = int(response.headers.get('Retry-After', 60))
                wait_time = max(retry_after, 30 * (attempt + 1))
                print(f"Rate limited. Waiting {wait_time} seconds...")
                time.sleep(wait_time)
                continue

            response.raise_for_status()

            # Get total size if available
            total_size = int(response.headers.get('content-length', 0))
            if total_size:
                print(f"Downloading {total_size / 1024 / 1024:.1f} MB...")

            # Download in chunks with progress
            data = bytearray()
            downloaded = 0
            last_print = 0

            for chunk in response.iter_content(chunk_size=chunk_size):
                data.extend(chunk)
                downloaded += len(chunk)

                # Print progress every 10MB
                if total_size and downloaded - last_print > 10 * 1024 * 1024:
                    pct = downloaded / total_size * 100
                    print(f"  {downloaded / 1024 / 1024:.0f} MB / {total_size / 1024 / 1024:.0f} MB ({pct:.0f}%)")
                    last_print = downloaded

            print(f"Downloaded {len(data) / 1024 / 1024:.1f} MB")
            return bytes(data)

        except requests.exceptions.Timeout:
            wait_time = 30 * (attempt + 1)
            print(f"Timeout. Waiting {wait_time} seconds...")
            time.sleep(wait_time)

        except requests.exceptions.RequestException as e:
            wait_time = 30 * (attempt + 1)
            print(f"Error: {e}. Waiting {wait_time} seconds...")
            time.sleep(wait_time)

    return None


def main():
    print("=" * 60)
    print("MaStR Storage Data Downloader")
    print("=" * 60)
    print(f"Source: Zenodo (open-MaStR project)")
    print(f"Cache:  {CACHE_FILE}")
    print()

    # Check if cache already exists
    if os.path.exists(CACHE_FILE):
        size_mb = os.path.getsize(CACHE_FILE) / 1024 / 1024
        age_days = (time.time() - os.path.getmtime(CACHE_FILE)) / 86400
        print(f"Existing cache found: {size_mb:.1f} MB, {age_days:.1f} days old")

        response = input("Re-download? [y/N]: ").strip().lower()
        if response != 'y':
            print("Keeping existing cache.")
            return

    print()
    print("Downloading from Zenodo (this may take a few minutes)...")
    print("If rate-limited, the script will wait and retry automatically.")
    print()

    content = download_with_retry(ZENODO_URL)

    if not content:
        print("\nDownload failed after all retries.")
        print("Try again later or download manually from:")
        print("  https://zenodo.org/records/14843222")
        sys.exit(1)

    # Check if it's a ZIP file
    if content[:4] == b'PK\x03\x04':
        print("Extracting CSV from ZIP...")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                csv_files = [f for f in zf.namelist() if f.endswith('.csv')]
                if not csv_files:
                    print("Error: No CSV file found in ZIP")
                    sys.exit(1)

                csv_filename = csv_files[0]
                print(f"Extracting: {csv_filename}")

                with zf.open(csv_filename) as f:
                    csv_content = f.read()

        except zipfile.BadZipFile:
            print("Error: Downloaded file is not a valid ZIP (download may be incomplete)")
            sys.exit(1)
    else:
        csv_content = content

    # Save to cache
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(CACHE_FILE, 'wb') as f:
        f.write(csv_content)

    size_mb = len(csv_content) / 1024 / 1024
    print()
    print(f"Success! Saved {size_mb:.1f} MB to cache.")
    print()
    print("Now run: python3 fetch_mastr_bess.py")


if __name__ == "__main__":
    main()
