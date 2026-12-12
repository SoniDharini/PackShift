# PackShift material data

The cost and sustainable-material optimisers read the processed files in
`processed/`. They are produced from the raw files in `raw/` by
`scripts/prepare_material_dataset.py`. Do not edit the processed files by hand.

## Sources

| File | Source | What it is used for | What it is **not** |
| --- | --- | --- | --- |
| `raw/secureship_box_sizes.csv` | [SecureShip box size dataset](https://secureship.in/packaging-box-size-dataset/) | Prices of ready-made corrugated boxes sold in India (INR + GST, delivery included). Shown as market benchmarks. | Not a raw board price per kg. Board GSM, strength and whether sizes are inside or outside are not stated. |
| `raw/epa_warm_v16.xls` | [US EPA Waste Reduction Model (WARM) v16](https://www.epa.gov/waste-reduction-model/versions-waste-reduction-model), "Summary Data" sheet | US end-of-life emission factors (recycling, landfilling, combustion, composting, source reduction). Shown as a separate end-of-life note. | Not a manufacturing footprint and not Indian data. Never used in the sustainability score. |
| `raw/supplier_materials.csv` | Your suppliers | Verified board specifications, prices, strength and environmental declarations. | Ships empty. Nothing is invented. |
| `raw/supplier_price_tiers.csv` | Your suppliers | Verified quantity price breaks. | Ships empty. |

## Processed files

| File | Rows (2026-12-08) | Contents |
| --- | --- | --- |
| `material_master.csv` | 4 | One row per board grade. The four SecureShip grades carry only identity fields (`data_status = market_listing`); every price, GSM, strength and environmental field is empty. Verified supplier rows are appended here. |
| `packaging_price_benchmarks.csv` | 150 | SecureShip finished-box prices for the smallest and largest pack size of each listing. |
| `warm_emission_factors.csv` | 218 | WARM factors for 61 materials and five pathways. |
| `supplier_price_tiers.csv` | 0 | Verified quantity tiers. |
| `dataset_manifest.json` | — | Sources, licences, SHA-256 of each raw file, row counts and rejected-row reports. |

### Key fields and units

- `board_gsm`: combined grammage of the **whole board** in g/m² (all liners and flutes), not one paper layer.
- `thickness_mm`: board caliper in mm. It changes the outside size of the carton; the inside size stays the same.
- `price_per_kg_inr`: board price in INR per kg, excluding GST unless the supplier says otherwise.
- `conversion_cost_per_box_inr`, `printing_cost_per_box_inr`, `adhesive_cost_per_box_inr`: INR per finished box.
- `setup_cost_inr`: one-off INR per order. Spread across the order quantity.
- `wastage_fraction` with `wastage_convention`:
  - `additional_consumption`: extra material bought on top of the net sheet. Wastage cost = material cost × f.
  - `yield_loss`: f of the input sheet is lost. Wastage cost = material cost × f / (1 − f).
  - In the supplier CSV, enter `wastage_percent` (for example `4`); the script stores it as a fraction (`0.04`).
- `ect_value` / `ect_unit`, `bct_value` / `bct_unit`: strength values with their units. Different units are never compared.
- `recycled_content_pct`: 0–100.
- `recyclability_status`: `widely_recyclable`, `recyclable_where_facilities_exist` or `not_recyclable`.
- `carbon_factor` in `carbon_factor_unit` (only `kg CO2e/kg` is scored), with `lifecycle_boundary` (for example `cradle_to_gate`) and `environmental_scenario`. Values with different boundaries or scenarios are not ranked together.
- `data_status`: `market_listing`, `verified_supplier`, `user_supplied` (entered in the app) or `test_fixture` (tests only).
- WARM: `factor_kg_co2e_per_kg = factor_mtco2e_per_short_ton × 1000 / 907.18474`.

## Limitations

- SecureShip sizes are nominal; the listing does not say whether they are inside or outside sizes, and strength is not listed. Benchmarks are a price reference only.
- WARM describes US waste management. It says nothing about how a board was made in India.
- With no supplier rows, the app cannot estimate a manufacturing cost or a sustainability score. It asks for a supplier quote and shows benchmarks instead.
- Suitability checks only use recorded data. A sample or transit test is still needed before switching.
- Prices exclude GST and transport unless the supplier price includes them.

## Updating the data

From the `backend` folder:

```bash
pip install -r requirements-data.txt
python scripts/prepare_material_dataset.py --retrieved YYYY-MM-DD
```

The script validates every row, skips invalid rows, reports them in `dataset_manifest.json` and rewrites the files in `processed/`. Restart the API afterwards (the dataset is cached in memory).

To refresh a source, replace the raw file with the new download (keep the file name), then run the script with the download date.

### Adding a verified supplier material

Add a row to `raw/supplier_materials.csv`. Required: `material_id` (unique, lower-case), `material_name`, `supplier_name`, `source_url` (quotation or specification sheet), `last_verified_date` (YYYY-MM-DD). Fill in every value you have and leave unknown values blank. Never enter 0 for an unknown value. A carbon factor needs its unit and lifecycle boundary.

### Adding a quantity price tier

Add a row to `raw/supplier_price_tiers.csv` with the `material_id` of an accepted supplier material, `min_quantity`, optional `max_quantity`, and the tier `price_per_kg_inr`, `conversion_cost_per_box_inr` or `discount_percent`. The tier with the highest `min_quantity` that the order meets is used.

## Sources checked on 8 December 2026

These pages were opened while repairing the dataset. Only values that identify a specific grade are usable, and none of them is a verified quotation for an Indian carton.

| Source | Result |
| --- | --- |
| SecureShip box size dataset and bulk price list | Already represented by the finished-box benchmarks. The bulk page repeats those pack prices. They are not a price per kilogram, so they are not written into `supplier_price_tiers.csv`. |
| `raw/packaging_prices.csv` | Byte-for-byte the same file as `secureship_box_sizes.csv`. It is not loaded a second time. |
| DigiFlute technical table | E, B and EB grades have published GSM, caliper, ECT, BCT and recycled content. Those figures belong to DigiFlute only and are not copied onto other boards. No selling price is published. |
| Atlas flute guide | Published caliper ranges for E, S, B, C, EB and BC flute. No GSM, strength or price for a specific grade. |
| Bhaavya Ecopack | Quotes IS 2771 minimum strength by contents weight and says liner GSM starts at 100. A price requires a quotation, so none is stored. |
| Shrushi Polymers | Lists about ₹40/kg and ₹50/kg, but the stated GSM values conflict (60–100 and 150) and are not confirmed as the whole board. They are not used as a carton cost. |
| FEFCO LCA data | The site refused the request (HTTP 403), so no European inventory figures were added. |
| EPD-IES-0026746 | Registration for Grupak recycled corrugated board. The public page has no numeric emission factor, so none is stored. |
| IndiaMART directory | A directory of sellers, not a price list that can be tied to one grade. |

`supplier_materials.csv` and `supplier_price_tiers.csv` are still empty templates. Add a real quotation there; do not fill them with the figures above.

## Licensing

- SecureShip box size dataset: CC BY 4.0. Credit: "Source: SecureShip box size dataset (secureship.in)".
- US EPA WARM: US federal government work, public domain in the United States.
- Supplier data: confidential to you. Check your supplier agreement before committing it to a public repository.
