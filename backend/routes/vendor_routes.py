"""Vendor search endpoints. Separate from the packaging and optimisation routes."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from services import vendor_service

router = APIRouter(prefix="/api/vendors", tags=["vendors"])


class VendorSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_text: str | None = Field(default=None, max_length=120)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    location_label: str | None = Field(default=None, max_length=200)
    radius_km: Literal[10, 25, 50] | None = None
    language: Literal["en", "hi"] = "en"
    material: str | None = Field(default=None, max_length=80)
    packaging_type: str | None = Field(default=None, max_length=60)

    @model_validator(mode="after")
    def location_given(self) -> "VendorSearchRequest":
        has_point = self.latitude is not None and self.longitude is not None
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Send both latitude and longitude.")
        if not has_point and len((self.location_text or "").strip()) < 2:
            raise ValueError("Enter a city, area or PIN code, or share your location.")
        return self


def _client(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (forwarded or (request.client.host if request.client else "") or "unknown")[:64]


@router.post("/search")
def search_vendors(body: VendorSearchRequest, request: Request) -> dict[str, Any]:
    return vendor_service.search(
        client=_client(request),
        location_text=body.location_text,
        latitude=body.latitude,
        longitude=body.longitude,
        location_label=body.location_label,
        radius_km=body.radius_km,
        language=body.language,
        material=body.material,
        packaging_type=body.packaging_type,
    )


@router.get("/details/{place_id}")
def vendor_details(
    request: Request,
    place_id: str = Path(pattern=r"^[A-Za-z0-9_-]{10,300}$"),
    language: Literal["en", "hi"] = Query(default="en"),
) -> dict[str, Any]:
    return vendor_service.details(client=_client(request), place_id=place_id, language=language)
