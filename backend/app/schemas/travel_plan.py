"""Travel plan schemas (mirrors TravelPlan* in openapi.yaml)."""

from datetime import datetime

from app.models.travel_plan import LuggageType, TravelPlanStatus
from app.schemas.base import CamelModel, Page
from app.schemas.location import Coordinates, Location
from pydantic import Field, field_serializer


class TravelPlanInput(CamelModel):
    source_location_id: str
    dest_location_id: str
    depart_from: datetime
    depart_until: datetime
    landmark: str | None = Field(default=None, max_length=200)
    dest_coordinates: Coordinates | None = None
    other_info: str | None = Field(default=None, max_length=2000)
    luggage_type: LuggageType = LuggageType.none
    luggage_quantity: int = Field(default=0, ge=0, le=20)
    passenger_count: int = Field(default=1, ge=1, le=10)
    expires_at: datetime | None = None


class TravelPlanUpdate(CamelModel):
    """Partial update; omitted fields are left unchanged."""

    depart_from: datetime | None = None
    depart_until: datetime | None = None
    landmark: str | None = Field(default=None, max_length=200)
    dest_coordinates: Coordinates | None = None
    other_info: str | None = Field(default=None, max_length=2000)
    luggage_type: LuggageType | None = None
    luggage_quantity: int | None = Field(default=None, ge=0, le=20)
    passenger_count: int | None = Field(default=None, ge=1, le=10)
    status: TravelPlanStatus | None = None
    expires_at: datetime | None = None


class TravelPlan(CamelModel):
    plan_id: int
    user_id: int
    source: Location
    destination: Location
    depart_from: datetime
    depart_until: datetime
    landmark: str | None = None
    dest_coordinates: Coordinates | None = None
    other_info: str | None = None
    luggage_type: LuggageType
    luggage_quantity: int
    passenger_count: int
    status: TravelPlanStatus
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @field_serializer("plan_id", "user_id")
    def _serialize_ids(self, value: int) -> str:
        # IDs are opaque strings in the API contract.
        return str(value)


class TravelPlanPage(Page):
    items: list[TravelPlan]
