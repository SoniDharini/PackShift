"""Local Ahmedabad vendor search. Separate from packaging and optimisation routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services import vendor_service

router = APIRouter(prefix="/api/vendors", tags=["vendors"])


class VendorSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100_000)
    language: str = Field(default="en", max_length=8)
    material: str | None = Field(default=None, max_length=80)
    packaging_type: str | None = Field(default=None, max_length=60)
    quantity: int | None = Field(default=None, ge=1, le=100_000)
    product_name: str | None = Field(default=None, max_length=120)

    @field_validator("language")
    @classmethod
    def language_ok(cls, value: str) -> str:
        return "hi" if value == "hi" else "en"


@router.post("/search")
def search_vendors(body: VendorSearchRequest) -> dict[str, Any]:
    return vendor_service.recommend_nearby_vendors(
        latitude=body.latitude,
        longitude=body.longitude,
        accuracy_m=body.accuracy_m,
        material=body.material,
        packaging_type=body.packaging_type,
        quantity=body.quantity,
        product_name=body.product_name,
    )
