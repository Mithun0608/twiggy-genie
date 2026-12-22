from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.database import get_db
from backend.app.models import User
from backend.app.services.location import forward_geocode, reverse_geocode

router = APIRouter(prefix="/api/location", tags=["location"])


class Coordinates(BaseModel):
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)


class DetectedLocation(Coordinates):
    accuracy_m: Decimal | None = Field(default=None, ge=0, le=100_000)
    captured_at: datetime | None = None


class LocationUpdate(DetectedLocation):
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=24)


class LocationLookup(BaseModel):
    address: str = Field(min_length=3, max_length=500)


def _location_read(profile) -> dict | None:
    if profile is None or profile.current_latitude is None or profile.current_longitude is None:
        return None
    return {
        "latitude": profile.current_latitude,
        "longitude": profile.current_longitude,
        "accuracy_m": profile.location_accuracy_m,
        "detected_at": profile.location_detected_at,
        "address": profile.location_address,
        "city": profile.location_city,
        "state": profile.location_state,
        "postal_code": profile.location_postal_code,
    }


def _save_coordinates(user: User, payload: DetectedLocation, *, clear_address: bool = True) -> None:
    if user.profile is None:
        raise HTTPException(status_code=409, detail="Your user profile is incomplete.")
    profile = user.profile
    profile.current_latitude = payload.latitude
    profile.current_longitude = payload.longitude
    profile.location_accuracy_m = payload.accuracy_m
    profile.location_detected_at = payload.captured_at or datetime.now(timezone.utc)
    if clear_address:
        profile.location_address = None
        profile.location_city = None
        profile.location_state = None
        profile.location_postal_code = None


@router.post("/detect")
def detect_location(payload: DetectedLocation, user: User = Depends(get_current_user),
                    session: Session = Depends(get_db)) -> dict:
    _save_coordinates(user, payload)
    session.commit()
    session.refresh(user)
    return {"location": _location_read(user.profile)}


@router.post("/reverse-geocode")
async def location_reverse_geocode(payload: Coordinates, user: User = Depends(get_current_user),
                                   session: Session = Depends(get_db)) -> dict:
    if user.profile is None:
        raise HTTPException(status_code=409, detail="Your user profile is incomplete.")
    if (user.profile.current_latitude != payload.latitude or
            user.profile.current_longitude != payload.longitude):
        _save_coordinates(user, DetectedLocation(latitude=payload.latitude, longitude=payload.longitude))
    address = await reverse_geocode(payload.latitude, payload.longitude)
    if address is not None:
        profile = user.profile
        profile.location_address = address["label"]
        profile.location_city = address["city"]
        profile.location_state = address["state"]
        profile.location_postal_code = address["postal_code"]
    session.commit()
    session.refresh(user)
    return {"found": address is not None, "address": address, "location": _location_read(user.profile)}


@router.get("/current")
def current_location(user: User = Depends(get_current_user)) -> dict:
    return {"location": _location_read(user.profile)}


@router.post("/lookup")
async def lookup_location(payload: LocationLookup, user: User = Depends(get_current_user),
                          session: Session = Depends(get_db)) -> dict:
    result = await forward_geocode(payload.address.strip())
    if result is None:
        return {"found": False, "location": _location_read(user.profile)}
    detected = DetectedLocation(latitude=result["latitude"], longitude=result["longitude"])
    _save_coordinates(user, detected)
    address = result["address"]
    if address:
        user.profile.location_address = address["label"]
        user.profile.location_city = address["city"]
        user.profile.location_state = address["state"]
        user.profile.location_postal_code = address["postal_code"]
    else:
        user.profile.location_address = payload.address.strip()
    session.commit()
    session.refresh(user)
    return {"found": True, "location": _location_read(user.profile)}


@router.put("/update")
def update_location(payload: LocationUpdate, user: User = Depends(get_current_user),
                    session: Session = Depends(get_db)) -> dict:
    profile = user.profile
    if profile is None:
        raise HTTPException(status_code=409, detail="Your user profile is incomplete.")
    changed_coordinates = (profile.current_latitude != payload.latitude or
                           profile.current_longitude != payload.longitude)
    _save_coordinates(user, payload, clear_address=False)
    if changed_coordinates:
        profile.location_city = None
        profile.location_state = None
        profile.location_postal_code = None
    for field in ("address", "city", "state", "postal_code"):
        if field in payload.model_fields_set:
            setattr(profile, f"location_{field}" if field != "address" else "location_address", getattr(payload, field))
    session.commit()
    session.refresh(user)
    return {"location": _location_read(user.profile)}
