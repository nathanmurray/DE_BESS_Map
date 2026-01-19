# Claude Code Instructions

## File Size Limits

**CRITICAL: Before reading any file, check its size first using `ls -lh` or `du -h`.**

- **Do NOT read files larger than 500KB** - they will cause performance issues
- **Do NOT read files larger than 100KB** without first asking the user
- For large data files, read only a sample (first 50-100 lines) using the `limit` parameter

## Known Large Files (DO NOT READ)

These files are too large to read directly:

- `substations-de.json` (~664KB) - German substation data
- `transmission-lines-de.geojson` (~759KB) - German transmission line geometries

## Safe Alternatives

Instead of reading large files directly:

1. **Check file size first**: `ls -lh <filename>`
2. **Read just the structure**: Use `head -n 50` via bash to see format
3. **For JSON**: Read first 100 lines to understand schema
4. **Ask the user** what specific data they need

## Project Context

This is a German grid infrastructure mapping project. Key files:

### Map
- `index.html` - Main map visualization (Germany)

### Data Files
- `substations-de.json` - German substations from OpenStreetMap
- `transmission-lines-de.geojson` - German transmission lines
- `bess-de.json` - German battery storage (BESS) from MaStR
- `nep-projects.geojson` - German NEP grid expansion projects

### Scripts
- `fetch_substations_de.py` - Fetches German substations from Overpass API
- `fetch_transmission_de.py` - Fetches German transmission lines
- `fetch_mastr_bess.py` - Fetches German BESS data from MaStR registry
- `fetch_boundaries_de.py` - Fetches German administrative boundaries
