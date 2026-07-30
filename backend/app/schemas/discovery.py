"""Discovery schemas (Candidate, FareEstimate, Money) mirroring openapi.yaml."""

from app.schemas.base import CamelModel, Page
from app.schemas.travel_plan import TravelPlan
from app.schemas.user import TravellerProfile
from pydantic import Field


class Money(CamelModel):
    """Monetary amount in minor units (e.g. paise)."""

    amount_minor: int
    currency: str = "INR"


class Candidate(CamelModel):
    """A compatible traveller surfaced during discovery."""

    plan: TravelPlan
    traveller: TravellerProfile
    compatibility_score: int = Field(ge=0, le=100)
    destination_distance_km: float | None = None
    estimated_savings: Money | None = None


class CandidatePage(Page):
    items: list[Candidate]


class FareEstimate(CamelModel):
    total_fare: Money
    per_person_fare: Money
    savings: Money
    passengers: int
