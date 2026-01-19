# SharePoint Hosting Instructions

## Files to Upload

Upload all these files to a SharePoint document library folder:

```
/GridMap/
  ├── index.html
  ├── substations-de.json
  ├── transmission-lines-de.geojson
  ├── bess-de.json
  ├── nep-projects.geojson
  └── germany-landkreise.geojson (if exists)
```

## Steps

1. **Navigate to your SharePoint site**
   - Go to Site Contents → Site Assets (or create a new document library)

2. **Create a folder** named "GridMap" (or similar)

3. **Upload all files**
   - Drag and drop all files from this folder
   - Or use the Upload button

4. **Get the URL**
   - Click on `index.html` in SharePoint
   - Copy the URL from the browser
   - Format: `https://[company].sharepoint.com/sites/[sitename]/SiteAssets/GridMap/index.html`

5. **Test the URL**
   - Paste the URL in a new browser tab
   - If it downloads instead of displaying, append `?web=1` to the URL

## Sharing

- Share the direct URL with colleagues
- Or share the folder and let them navigate to index.html
- Permissions are inherited from the document library settings

## Troubleshooting

| Issue | Solution |
|-------|----------|
| HTML downloads instead of renders | Append `?web=1` to the URL, or use the Site Assets library |
| Map doesn't load data | Ensure all JSON/GeoJSON files are in the same folder as index.html |
| Leaflet/scripts blocked | Check that corporate firewall allows access to unpkg.com CDN |
| Blank map | Open browser Developer Tools (F12) → Console to check for errors |

## Notes

- No code changes are required - the map uses relative file paths
- All external libraries (Leaflet, MarkerCluster) load from CDN
- Data files total ~1.5MB
