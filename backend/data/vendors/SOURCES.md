# Ahmedabad local vendor data sources

## Geographical boundary

- File: `ahmedabad_boundary.geojson`
- Coverage: union of Ahmedabad Municipal Corporation ward polygons
- Source: [DataMeet Municipal Spatial Data — Ahmedabad/Wards.geojson](https://projects.datameet.org/Municipal_Spatial_Data/ahmedabad/)
- License: Creative Commons Attribution 4.0 (CC BY 4.0)
- Attribution: Maps provided by Spatial Data of Municipalities (Maps) Project by Data{Meet}
- Retrieved: 2026-12-13
- CRS: WGS84 (EPSG:4326), GeoJSON longitude/latitude order

Industrial estates that fall outside this municipal ward union (for example Kathwada GIDC, Narol, Changodar / Sanand and Chhatral) are **not** included in the pilot directory, even when directories list them under “Ahmedabad”.

## Vendor directory

- File: `vendors_ahmedabad.json`
- Region: Ahmedabad Municipal Corporation only
- Count: 25 active manufacturers / suppliers with published packaging capability
- Last verified: 2026-12-13

### Research sources used

- [Gujarat Directory — Corrugated Boxes in Ahmedabad](https://www.gujaratdirectory.com/district/ahmedabad/corrugated-boxes.html)
- [Prerna Packaging](https://prernapackaging.com/)
- [Shyam Packaging](https://shyampackaging.in/)
- [Nova Pack Care](https://www.novapackcare.in/corrugated-packaging-box.html)
- [All India Chamber of Commerce directory — Cascad Engineers](https://directory.aicc.ind.in/cascad-engineers-3/)
- Public Justdial catalogue pages for Avani Packaging, Atul Paper Box and Packart Innovation (names and addresses only; gated phone numbers were not copied)

Google Maps business listings were not scraped.

### Coordinates

Exact plot coordinates were not available from manufacturer sites for most records. Each vendor’s latitude/longitude is an OpenStreetMap Nominatim point for the published industrial area or locality (data-preparation lookup only). Every record is labelled `coordinate_status: "approximate"`. Nominatim / OSM is not called at application runtime.

### Capability status

- `confirmed` — published source states the relevant packaging material / type
- `potential` — general packaging listing without a full capability description, or a city-office address

Recycled-content, food-contact, GSM and ply grades are never assumed from a generic “corrugated box” listing.
