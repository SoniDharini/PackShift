"""One-off data prep: dissolve AMC wards and write the local vendor directory.

Not used at runtime. Sources and license notes go into SOURCES.md.
"""

from __future__ import annotations

import json
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parent / "data" / "vendors"
WARDS = ROOT / "ahmedabad_wards_raw.geojson"
BOUNDARY_OUT = ROOT / "ahmedabad_boundary.geojson"
VENDORS_OUT = ROOT / "vendors_ahmedabad.json"

# Approximate industrial/locality points from OpenStreetMap Nominatim (data prep only).
# Vendor coordinates use these as approximate business locations and are labelled as such.
AREAS = {
    "Vatva GIDC": (22.9752916, 72.6430213),
    "Vatva Phase I": (22.9565855, 72.6409454),
    "Naroda GIDC": (23.0825911, 72.6636302),
    "Odhav": (23.0255796, 72.6653505),
    "Odhav Industrial Estate": (23.0185001, 72.6577647),
    "Isanpur": (22.9811295, 72.6012948),
    "Asarwa": (23.0472488, 72.6088046),
    "Bapunagar": (23.0324369, 72.6313566),
    "Raipur": (23.0205453, 72.5899775),
    "Sola Road": (23.0620633, 72.5341209),
    "Ellisbridge": (23.0230917, 72.5719841),
    "Relief Road": (23.0279471, 72.5996043),
    "Parimal Garden": (23.020404, 72.556059),
}

CORRUGATED = ["corrugated_cardboard"]
CORRUGATED_DUPLEX = ["corrugated_cardboard", "paperboard"]
CORRUGATED_RECYCLED = ["corrugated_cardboard", "recycled_corrugated_board"]
RSC = ["rsc_box", "corrugated_sheet", "corrugated_roll"]
RSC_DUPLEX = ["rsc_box", "duplex_box", "corrugated_sheet", "corrugated_roll", "die_cut_box", "mono_carton"]
CAPS_BOX = ["corrugated_box_manufacturing"]
CAPS_FULL = ["corrugated_box_manufacturing", "corrugated_sheet_manufacturing", "corrugated_roll_manufacturing"]
CAPS_DUPLEX = CAPS_FULL + ["duplex_box_manufacturing", "die_cut_box_manufacturing", "mono_carton_manufacturing"]


def vendor(
    vendor_id: str,
    name: str,
    address: str,
    area: str,
    pin: str,
    phone: str | None,
    website: str | None,
    email: str | None,
    materials: list[str],
    packaging_types: list[str],
    capabilities: list[str],
    capability_status: str,
    sources: list[str],
    notes: str | None = None,
) -> dict:
    lat, lng = AREAS[area]
    return {
        "id": vendor_id,
        "name": name,
        "address": address,
        "industrial_area": area,
        "city": "Ahmedabad",
        "state": "Gujarat",
        "pin": pin,
        "latitude": lat,
        "longitude": lng,
        "coordinate_source": "openstreetmap_nominatim_industrial_area",
        "coordinate_status": "approximate",
        "materials": materials,
        "material_grades": [],
        "packaging_types": packaging_types,
        "capabilities": capabilities,
        "phone": phone,
        "email": email,
        "website": website,
        "moq": None,
        "delivery": None,
        "sources": sources,
        "last_verified": "2026-12-13",
        "active": True,
        "capability_status": capability_status,
        "notes": notes,
    }


def build_boundary() -> None:
    raw = json.loads(WARDS.read_text(encoding="utf-8"))
    geometries = [shape(feature["geometry"]) for feature in raw["features"] if feature.get("geometry")]
    dissolved = unary_union(geometries)
    # Light simplification keeps the file small for deployment without changing coverage materially.
    simplified = dissolved.simplify(0.00015, preserve_topology=True)
    feature = {
        "type": "Feature",
        "properties": {
            "name": "Ahmedabad Municipal Corporation (ward union)",
            "region": "Ahmedabad",
            "source": "DataMeet Municipal Spatial Data — Ahmedabad/Wards.geojson",
            "source_url": "https://projects.datameet.org/Municipal_Spatial_Data/ahmedabad/",
            "license": "CC BY 4.0",
            "crs": "EPSG:4326",
            "retrieved": "2026-12-13",
            "note": "Municipal coverage is the union of AMC ward polygons. Surrounding industrial towns outside AMC are not included.",
        },
        "geometry": mapping(simplified),
    }
    BOUNDARY_OUT.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}, ensure_ascii=False), encoding="utf-8")
    print("boundary ok", simplified.geom_type, BOUNDARY_OUT.stat().st_size)


def build_vendors() -> None:
    raw = json.loads(WARDS.read_text(encoding="utf-8"))
    boundary = unary_union([shape(feature["geometry"]) for feature in raw["features"] if feature.get("geometry")])
    gd = "https://www.gujaratdirectory.com/district/ahmedabad/corrugated-boxes.html"
    records = [
        vendor("amd-cascad-engineers", "Cascad Engineers", "66/16 P, G.I.D.C. Ind. Township, Phase-I, Nr. Shah Textile Mills, Vatva, Ahmedabad 382445",
               "Vatva GIDC", "382445", "079-25830343", "http://www.cascadpack.com", "patelkt1234@yahoo.co.in",
               CORRUGATED + ["kraft_paperboard"], RSC, CAPS_FULL + ["paperboard_supply"], "confirmed",
               [gd, "https://directory.aicc.ind.in/cascad-engineers-3/"], "Published as manufacturer of corrugated boxes, sheets, rolls and paper boards."),
        vendor("amd-prerna-packaging", "Prerna Packaging", "Plot No. C 1/1121, Nr. Gayatri Mandir, Phase-4, GIDC Naroda, Ahmedabad 382330",
               "Naroda GIDC", "382330", "+91 9737092888", "https://prernapackaging.com/", "info@prernapackaging.com",
               CORRUGATED_DUPLEX, RSC_DUPLEX, CAPS_DUPLEX, "confirmed",
               ["https://prernapackaging.com/"], "Official site lists corrugated, duplex, die-cut and mono cartons plus sheets and rolls."),
        vendor("amd-shyam-packaging", "Shyam Packaging", "Office No. C-23, Phase-2, Opp. State Bank of India, Modern Bakery Road, Vijay Transport, Naroda G.I.D.C., Ahmedabad 382330",
               "Naroda GIDC", "382330", "+91 9913146605", "https://shyampackaging.in/", "shyampackaging24@yahoo.in",
               CORRUGATED, RSC + ["food_packaging_box"], CAPS_FULL, "confirmed",
               ["https://shyampackaging.in/"], "Official site lists corrugated packaging boxes, rolls, sheets and industrial boxes."),
        vendor("amd-new-maruti", "New Maruti Packaging Industries", "440/3A GIDC, Odhav, Nr. Devarson Chemicals, Ahmedabad 382415",
               "Odhav Industrial Estate", "382415", "079-22893020", None, None,
               CORRUGATED, RSC, CAPS_FULL, "confirmed",
               [gd], "Directory listing: manufacturer of corrugated boxes and rolls."),
        vendor("amd-kunal-offset", "Kunal Offset", "C-1/364, GIDC Odhav, Ahmedabad 382415",
               "Odhav Industrial Estate", "382415", "079-22872834", None, None,
               CORRUGATED, RSC + ["paper_bag"], CAPS_FULL + ["offset_printing"], "confirmed",
               [gd], "Directory listing: corrugated boxes, paper bags and offset printing."),
        vendor("amd-nova-pack-care", "Nova Pack Care", "A/1 Paiki Shop-9, Krishna Park, Odhav, Ahmedabad 382415",
               "Odhav", "382415", "08043864842", "https://www.novapackcare.in/corrugated-packaging-box.html", None,
               CORRUGATED + ["kraft_paperboard", "recycled_corrugated_board"], RSC + ["heavy_duty_box"],
               CAPS_FULL + ["printed_corrugated_box_manufacturing"], "confirmed",
               ["https://www.novapackcare.in/corrugated-packaging-box.html"],
               "Site lists 3-ply, 5-ply and 7-ply corrugated boxes; some listings mention recycled liner and kraft grades."),
        vendor("amd-avani-packaging", "Avani Packaging Pvt Ltd", "C-1, 351/1, Odhav G.I.D.C., Odhav, Ahmedabad 382120",
               "Odhav Industrial Estate", "382120", None, None, None,
               CORRUGATED, RSC + ["partition_box"], CAPS_BOX + ["partition_box_manufacturing"], "potential",
               ["https://www.justdial.com/jdmart/Ahmedabad/Avani-Packaging-Pvt-Ltd-in-Odhav/079PXX79-XX79-210603175500-Z9G9_BZDET/catalogue"],
               "Public directory listing as partition corrugated box manufacturer; phone not copied from gated directory UI."),
        vendor("amd-amit-packaging", "Amit Packaging", "Plot No. 13, GIDC Phase 1, Nr. Prashant Engg. Works, Vatva, Ahmedabad 382445",
               "Vatva Phase I", "382445", "079-25831204", None, None,
               CORRUGATED_DUPLEX, RSC + ["duplex_box"], CAPS_FULL + ["duplex_box_manufacturing"], "confirmed",
               [gd], "Directory listing: corrugated boxes, duplex boxes, rolls."),
        vendor("amd-krishna-paper", "Krishna Paper Products", "Plot No. 78/10 & 11, Phase I, GIDC Estate, Opp. Abad Bread, Vatva, Ahmedabad 382445",
               "Vatva Phase I", "382445", "079-25831273", None, None,
               CORRUGATED, RSC, CAPS_FULL, "confirmed",
               [gd], "Directory listing: paper corrugated roll, sheets and boxes."),
        vendor("amd-shree-ram-packing", "Shree Ram Packing Industries", "Plot No. 1710, Phase III, GIDC Estate, Vatva, Ahmedabad 382445",
               "Vatva GIDC", "382445", "079-25830157", None, None,
               CORRUGATED, ["rsc_box"], CAPS_BOX, "confirmed",
               [gd], "Directory listing: manufacturer of corrugated paper boxes."),
        vendor("amd-shri-gayatri", "Shri Gayatri Packaging", "3, Satyam Sagar Shopping Centre, Vinzol Road, Opp. Nilkanth Society, Vatva, Ahmedabad 382440",
               "Vatva GIDC", "382440", "9427908807", None, None,
               CORRUGATED + ["plastic_packaging"], RSC + ["pp_bag"], CAPS_BOX, "potential",
               [gd], "Directory listing mentions corrugated box and PP bag manufacture."),
        vendor("amd-uma-packaging", "Uma Packaging", "C/1/1110, Phase 4, Nr. Gayatri Mandir, GIDC Naroda, Ahmedabad 382330",
               "Naroda GIDC", "382330", "9714841234", None, None,
               CORRUGATED_DUPLEX, RSC + ["duplex_box"], CAPS_FULL + ["duplex_box_manufacturing", "printing"], "confirmed",
               [gd], "Directory listing: corrugated and duplex boxes with printing."),
        vendor("amd-swastik-packaging", "Swastik Packaging", "Siddheswari Estate, Near Sadvichar Eye Hospital, GIDC Naroda, Ahmedabad 382330",
               "Naroda GIDC", "382330", "079-22822131", None, None,
               CORRUGATED, ["rsc_box"], CAPS_BOX, "confirmed",
               [gd], "Directory listing: all types of corrugated box manufacturer."),
        vendor("amd-pramukh-packaging", "Pramukh Packaging Industries", "408, E/13-14, Rolan Industrial Estate, B/h. Mony Hotel, Narol Naroda Highway, Gita Process House Lane, Isanpur, Ahmedabad 382443",
               "Isanpur", "382443", "079-25731625", None, None,
               CORRUGATED, RSC, CAPS_FULL + ["printing"], "confirmed",
               [gd], "Directory listing: corrugated sheets, rolls and boxes with printing."),
        vendor("amd-ambey-enterprise", "Ambey Enterprise", "270, Haripura, Asarwa, Ahmedabad 380022",
               "Asarwa", "380022", "9377001719", None, None,
               CORRUGATED + ["paperboard"], ["rsc_box", "cardboard_box"], CAPS_BOX, "confirmed",
               [gd], "Directory listing: corrugated and cardboard box manufacture."),
        vendor("amd-ab-packaging", "A.B. Packaging", "912, Tokersa Street, Opp. Gaikwad Haveli, Raikhad, Ahmedabad 380001",
               "Raipur", "380001", "9824041323", None, None,
               CORRUGATED, RSC, CAPS_FULL, "confirmed",
               [gd], "Directory listing: specialised in corrugated rolls, sheets and boxes."),
        vendor("amd-deep-print-house", "Deep Print House", "Opp. Rameshwar Park, B.R.T.S. Bus Stop, Rajendra Park Char Rasta, N.H.-8, Ahmedabad 380023",
               "Bapunagar", "380023", "079-22910994", None, None,
               CORRUGATED_DUPLEX, RSC + ["paper_box"], CAPS_FULL + ["paper_box_manufacturing"], "confirmed",
               [gd], "Directory listing: manufacturer of paper and corrugated boxes."),
        vendor("amd-parko-industries", "Parko Industries", "Bapunagar, Ahmedabad 380006",
               "Bapunagar", "380006", "079-22741457", None, None,
               CORRUGATED_DUPLEX, RSC + ["duplex_box"], CAPS_FULL + ["duplex_box_manufacturing", "printing"], "confirmed",
               [gd], "Directory listing: corrugated boxes, duplex boxes and printed packaging."),
        vendor("amd-sunpack", "Sunpack Industries", "Nr. Unipole Plastic Industries, Odhav Road, Ahmedabad 382415",
               "Odhav", "382415", "9825926222", None, None,
               CORRUGATED, RSC + ["pallet"], CAPS_FULL + ["wooden_box_manufacturing"], "potential",
               [gd], "Directory listing: corrugated boxes, pallets and sheets; also wooden boxes."),
        vendor("amd-sac-industries", "SAC Industries", "Sola Road, Ahmedabad 380061",
               "Sola Road", "380061", "9825959298", None, None,
               CORRUGATED, ["rsc_box", "printed_corrugated_box"], CAPS_BOX + ["printing"], "potential",
               [gd], "Directory listing: corrugated boxes including printed single-piece styles."),
        vendor("amd-jayram-corru-box", "Jayram Corru-Box Pvt Ltd", "B-16, GIDC Residence Quarters, Nr. Neelkanth Mahadev, Phase I, Naroda, Ahmedabad 380025",
               "Naroda GIDC", "380025", "079-22820336", None, None,
               CORRUGATED, RSC + ["printed_corrugated_box"], CAPS_FULL + ["printing"], "confirmed",
               [gd], "Directory listing: printed corrugated box and sheets."),
        vendor("amd-atul-paper-box", "Atul Paper Box", "Relief Road, Ahmedabad",
               "Relief Road", "380001", "9980698574", None, None,
               CORRUGATED, ["rsc_box"], CAPS_BOX, "potential",
               ["https://www.justdial.com/Ahmedabad/Corrugated-Box-Manufacturers/nct-10139068"],
               "Public directory listing as corrugated box manufacturer on Relief Road."),
        vendor("amd-core-emballage", "Core Emballage Ltd", "Core House, Off C.G. Road, Nr. Parimal Garden, Opp. Anand Mangal-3, Ellisbridge, Ahmedabad 380006",
               "Parimal Garden", "380006", "079-26461629", None, None,
               CORRUGATED, RSC + ["jumbo_box"], CAPS_FULL + ["jumbo_box_manufacturing"], "potential",
               [gd], "Directory listing for corrugation boxes and jumbo boxes; address is a city office location."),
        vendor("amd-cel-packaging", "CEL Packaging Pvt Ltd", "Opp. Doctor House, Ellisbridge, Ahmedabad 380006",
               "Ellisbridge", "380006", "079-29992289", None, None,
               CORRUGATED, RSC + ["corrugation_tray", "jumbo_box"], CAPS_FULL, "potential",
               [gd], "Directory listing for corrugation box, tray, sheet and jumbo box; Ellisbridge address may be an office."),
        vendor("amd-packart-innovation", "Packart Innovation", "Near Parijat Heights, Vatva, Ahmedabad",
               "Vatva GIDC", "382445", "8792663060", None, None,
               CORRUGATED, ["rsc_box"], CAPS_BOX, "potential",
               ["https://www.justdial.com/Ahmedabad/Corrugated-Box-Manufacturers/nct-10139068"],
               "Public directory listing as corrugated box manufacturer in Vatva."),
    ]

    kept = []
    for item in records:
        from shapely.geometry import Point

        point = Point(item["longitude"], item["latitude"])
        if not boundary.covers(point):
            print("OUTSIDE", item["id"], item["name"])
            continue
        kept.append(item)
    payload = {
        "version": 1,
        "region": "Ahmedabad",
        "updated": "2026-12-13",
        "coordinate_note": "Coordinates are approximate OpenStreetMap industrial-area / locality points matched to each published address area. They are not surveyed plot corners.",
        "vendors": kept,
    }
    VENDORS_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("vendors", len(kept), "written")


if __name__ == "__main__":
    build_boundary()
    build_vendors()
