"""Travel plan ORM model (maps to the `travel_plans` table in schema.sql)."""

import enum
from datetime import datetime
from decimal import Decimal

from app.core.database import Base
from app.models.location import Location
from sqlalchemy import (DECIMAL, BigInteger, DateTime, Enum, ForeignKey,
                        Integer, String, Text, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship


class LuggageType(str, enum.Enum):
    none = "none"
    backpack = "backpack"
    carry_on = "carry_on"
    suitcase = "suitcase"
    oversized = "oversized"


class TravelPlanStatus(str, enum.Enum):
    active = "active"
    matched = "matched"
    cancelled = "cancelled"
    expired = "expired"


class TravelPlan(Base):
    __tablename__ = "travel_plans"

    plan_id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.user_id"), nullable=False
    )
    source_location_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("locations.location_id"), nullable=False
    )
    dest_location_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("locations.location_id"), nullable=False
    )
    depart_from: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    depart_until: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    landmark: Mapped[str | None] = mapped_column(String(200), nullable=True)
    dest_latitude: Mapped[Decimal | None] = mapped_column(DECIMAL(9, 6), nullable=True)
    dest_longitude: Mapped[Decimal | None] = mapped_column(DECIMAL(9, 6), nullable=True)
    other_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    luggage_type: Mapped[LuggageType] = mapped_column(
        Enum(LuggageType, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=LuggageType.none,
    )
    luggage_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passenger_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[TravelPlanStatus] = mapped_column(
        Enum(TravelPlanStatus, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=TravelPlanStatus.active,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    source: Mapped[Location] = relationship(
        "Location", foreign_keys=[source_location_id], lazy="joined"
    )
    destination: Mapped[Location] = relationship(
        "Location", foreign_keys=[dest_location_id], lazy="joined"
    )

    @property
    def dest_coordinates(self) -> dict[str, Decimal] | None:
        """Assemble the optional destination coordinates from the lat/lng columns."""
        if self.dest_latitude is None or self.dest_longitude is None:
            return None
        return {"latitude": self.dest_latitude, "longitude": self.dest_longitude}
