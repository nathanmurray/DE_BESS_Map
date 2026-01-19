#!/bin/bash
# Download MaStR storage data from Zenodo and cache locally
# Run this once, then use fetch_mastr_bess.py which will read from cache

CACHE_DIR=".mastr_cache"
CACHE_FILE="$CACHE_DIR/storage_raw.csv"
ZENODO_URL="https://zenodo.org/api/records/14843222/files/bnetza_mastr_storage_raw.csv.zip/content"

echo "Downloading MaStR storage data from Zenodo..."
echo "This is a ~236MB download, please be patient."

mkdir -p "$CACHE_DIR"

# Download with curl (more reliable for large files)
if command -v curl &> /dev/null; then
    curl -L --retry 3 --retry-delay 10 -o /tmp/mastr_storage.zip "$ZENODO_URL"
elif command -v wget &> /dev/null; then
    wget --tries=3 --wait=10 -O /tmp/mastr_storage.zip "$ZENODO_URL"
else
    echo "Error: Neither curl nor wget found. Please install one."
    exit 1
fi

if [ $? -ne 0 ]; then
    echo "Download failed. Try again later or download manually from:"
    echo "  https://zenodo.org/records/14843222"
    exit 1
fi

echo "Extracting CSV..."
unzip -p /tmp/mastr_storage.zip > "$CACHE_FILE"

if [ $? -eq 0 ]; then
    rm /tmp/mastr_storage.zip
    echo "Success! Cached to: $CACHE_FILE"
    echo "File size: $(du -h "$CACHE_FILE" | cut -f1)"
    echo ""
    echo "Now run: python3 fetch_mastr_bess.py"
else
    echo "Extraction failed."
    exit 1
fi
