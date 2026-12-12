"""Identify a material name without inventing its specifications.

An exact dataset or alias match keeps that record. Otherwise the name is split
into a supported category, an explicit ply and an explicit flute. Fuzzy token
overlap is used only for the category. A stated ply is never replaced with a
different ply, and recycled is never treated as virgin kraft.
"""

from __future__ import annotations

import re
from typing import Any

from services.dataset_service import MaterialDataset, normalise_name

PLASTIC = ("pet", "plastic", "polymer", "hdpe", "pvc", "bottle", "pouch")
FIBRE = ("bagasse", "molded pulp", "moulded pulp", "pulp tray")
CORRUGATED = ("corrugat", "cardboard", "kraft", "flute", "rsc")
RECYCLED = ("recycl", "testliner", "recycled")
FLUTES = {"e": "E", "b": "B", "c": "C", "bc": "BC", "eb": "EB"}


def stated_ply(name: str) -> int | None:
    match = re.search(r"(\d+)\s*-?\s*ply", name.lower())
    return int(match.group(1)) if match else None


def stated_flute(name: str) -> str | None:
    text = normalise_name(name)
    for key in ("eb", "bc", "e", "b", "c"):
        if re.search(rf"\b{key}\s*flute\b", text):
            return FLUTES[key]
    return None


def resolve_material(name: str, dataset: MaterialDataset) -> dict[str, Any]:
    cleaned = re.sub(r"\s+", " ", str(name or "")).strip()
    exact = dataset.find_by_name(cleaned) if cleaned else None
    ply = stated_ply(cleaned)
    flute = stated_flute(cleaned)
    lowered = cleaned.lower()
    if any(word in lowered for word in PLASTIC):
        category = "plastic"
    elif any(word in lowered for word in FIBRE):
        category = "moulded_fibre"
    elif any(word in lowered for word in CORRUGATED) or ply is not None:
        category = "corrugated_board"
    elif exact is not None:
        category = exact.get("material_category") or "unknown"
    else:
        category = "unknown"
    recycled = any(word in lowered for word in RECYCLED)
    return {
        "entered_name": cleaned,
        "material_id": None if exact is None else exact["material_id"],
        "material_name": cleaned if exact is None else exact["material_name"],
        "exact_match": exact is not None,
        "record": exact,
        "material_category": category,
        "corrugated": category == "corrugated_board",
        "recycled": recycled,
        "stated_ply": ply,
        "stated_flute": flute,
        "carton_geometry": category in {"corrugated_board", "paperboard"},
    }
