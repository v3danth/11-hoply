"""CRUD operations and discovery queries for the TravelPlan model."""

from app.models.travel_plan import TravelPlan, TravelPlanStatus
from app.schemas.travel_plan import TravelPlanInput, TravelPlanUpdate
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


def get_by_id(db: Session, plan_id: int) -> TravelPlan | None:
    """Fetch a travel plan by primary key."""
    return db.get(TravelPlan, plan_id)


def find_active_duplicate(
    db: Session, *, user_id: int, source_id: int, dest_id: int
) -> TravelPlan | None:
    """Return an existing active plan for the same user and route, if any."""
    return db.scalar(
        select(TravelPlan).where(
            TravelPlan.user_id == user_id,
            TravelPlan.source_location_id == source_id,
            TravelPlan.dest_location_id == dest_id,
            TravelPlan.status == TravelPlanStatus.active,
        )
    )


def list_for_user(
    db: Session,
    *,
    user_id: int,
    status: TravelPlanStatus | None = None,
    page: int = 1,
    limit: int = 20,
) -> tuple[list[TravelPlan], int]:
    """Return a paginated page of a user's plans and the total match count."""
    stmt: Select = select(TravelPlan).where(TravelPlan.user_id == user_id)
    if status is not None:
        stmt = stmt.where(TravelPlan.status == status)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(TravelPlan.depart_from).offset((page - 1) * limit).limit(limit)
    ).all()
    return list(rows), int(total)


def create(
    db: Session,
    *,
    user_id: int,
    source_id: int,
    dest_id: int,
    data: TravelPlanInput,
) -> TravelPlan:
    """Persist a new travel plan for the given user and resolved location ids."""
    plan = TravelPlan(
        user_id=user_id,
        source_location_id=source_id,
        dest_location_id=dest_id,
        depart_from=data.depart_from,
        depart_until=data.depart_until,
        landmark=data.landmark,
        dest_latitude=data.dest_coordinates.latitude if data.dest_coordinates else None,
        dest_longitude=(
            data.dest_coordinates.longitude if data.dest_coordinates else None
        ),
        other_info=data.other_info,
        luggage_type=data.luggage_type,
        luggage_quantity=data.luggage_quantity,
        passenger_count=data.passenger_count,
        expires_at=data.expires_at,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def update(db: Session, plan: TravelPlan, data: TravelPlanUpdate) -> TravelPlan:
    """Apply a partial update to a travel plan and persist the change."""
    changes = data.model_dump(exclude_unset=True)

    if "dest_coordinates" in changes:
        coords = changes.pop("dest_coordinates")
        if coords is None:
            plan.dest_latitude = None
            plan.dest_longitude = None
        else:
            plan.dest_latitude = coords["latitude"]
            plan.dest_longitude = coords["longitude"]

    for field, value in changes.items():
        setattr(plan, field, value)

    db.commit()
    db.refresh(plan)
    return plan


def cancel(db: Session, plan: TravelPlan) -> None:
    """Mark a travel plan as cancelled (idempotent)."""
    if plan.status is not TravelPlanStatus.cancelled:
        plan.status = TravelPlanStatus.cancelled
        db.commit()


def discover_candidates(db: Session, plan: TravelPlan) -> list[TravelPlan]:
    """Return other users' active plans to the same destination with overlapping windows."""
    stmt = select(TravelPlan).where(
        TravelPlan.plan_id != plan.plan_id,
        TravelPlan.user_id != plan.user_id,
        TravelPlan.dest_location_id == plan.dest_location_id,
        TravelPlan.status == TravelPlanStatus.active,
        TravelPlan.depart_from <= plan.depart_until,
        TravelPlan.depart_until >= plan.depart_from,
    )
    return list(db.scalars(stmt).all())
