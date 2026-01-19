# Germany Electricity Grid Infrastructure Map

Interactive map visualization of Germany's electricity transmission infrastructure including substations, transmission lines, battery storage systems (BESS), and planned grid expansion projects.

## Features

- **Substations (Umspannwerke)**: 8,700+ substations at 110kV and above from OpenStreetMap
- **Transmission Lines**: 48,000+ line segments covering the 380kV, 220kV, and 110kV network
- **Battery Storage (BESS)**: Major utility-scale battery storage systems (>= 50 MW)
- **NEP Grid Projects**: Planned transmission projects from the Netzentwicklungsplan including SuedLink, SuedOstLink, A-Nord, and more
- **Search**: Find substations and BESS by name
- **Filters**: Filter by voltage level (380kV, 220kV, 110kV) and BESS status

## Data Sources

| Data Type | Source | Update Frequency |
|-----------|--------|-----------------|
| Substations | OpenStreetMap Overpass API | On-demand |
| Transmission Lines | OpenStreetMap Overpass API | On-demand |
| BESS (>= 50 MW) | Manual compilation + OSM | Periodic |
| NEP Projects | Netzentwicklungsplan | Annual |

## Files

### Data Files
- `substations-de.json` - German substations (110kV+)
- `transmission-lines-de.geojson` - Transmission line geometries
- `bess-de.json` - Battery storage systems (>= 50 MW)
- `nep-projects.geojson` - Netzentwicklungsplan grid projects
- `germany-landkreise.geojson` - District boundaries (optional, run fetch script)

### Scripts
- `fetch_substations_de.py` - Fetch substations from OSM
- `fetch_transmission_de.py` - Fetch transmission lines from OSM
- `fetch_mastr_bess.py` - Compile BESS data
- `fetch_boundaries_de.py` - Fetch Bundesländer boundaries from OSM

### Map
- `index-de.html` - Main map visualization

## Quick Start

1. Open `index-de.html` in a web browser
2. Use the search box to find specific substations or BESS
3. Toggle layers using the Options dropdown
4. Filter substations by voltage level
5. Enable NEP projects to see planned grid expansion

## Data Refresh

To update the data, run the fetch scripts:

```bash
# Fetch substations (takes ~1 minute)
python3 fetch_substations_de.py

# Fetch transmission lines (takes ~2 minutes)
python3 fetch_transmission_de.py

# Compile BESS data
python3 fetch_mastr_bess.py

# Fetch boundaries (optional, may timeout)
python3 fetch_boundaries_de.py
```

## German Grid Structure

### Transmission System Operators (TSOs)
Germany has 4 TSOs operating the high-voltage grid:

1. **TenneT TSO** - Northwest and Central Germany
2. **50Hertz** - East Germany
3. **Amprion** - West Germany
4. **TransnetBW** - Baden-Württemberg

### Voltage Levels
| Voltage | Purpose | Map Color |
|---------|---------|-----------|
| 380kV | Extra-high voltage transmission | Red |
| 220kV | High voltage transmission | Orange |
| 110kV | High voltage distribution | Yellow |
| 60kV | Regional distribution | Green |

## Major NEP Projects Included

- **SuedLink** - 700 km HVDC corridor from Schleswig-Holstein to Bavaria/Baden-Württemberg
- **SuedOstLink** - 580 km HVDC from Saxony-Anhalt to Bavaria
- **A-Nord** - 300 km HVDC from Emden to Osterath
- **Ultranet** - HVDC hybrid line from Osterath to Philippsburg
- Offshore wind connection platforms
- Multiple substation/converter station upgrades

## Notes

- Substations data comes from community-maintained OpenStreetMap, coverage and accuracy varies
- BESS data is a manual compilation of known large projects (>= 50 MW)
- Transmission line data may have gaps in areas with less OSM coverage
- NEP projects show approximate routes; actual corridors may differ

## License

Map visualization code is provided as-is for informational purposes.

Data sources:
- OpenStreetMap data © OpenStreetMap contributors, ODbL license
- NEP project information from public Netzentwicklungsplan documents
# DE_BESS_Map
