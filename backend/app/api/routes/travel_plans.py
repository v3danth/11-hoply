"""Travel plan and discovery routes.

Implements:
  GET    /travel-plans                     -> listTravelPlans
  POST   /travel-plans                     -> createTravelPlan
  GET    /travel-plans/{planId}            -> getTravelPlanById
  PATCH  /travel-plans/{planId}            -> updateTravelPlan
  DELETE /travel-plans/{planId}            -> deleteTravelPlan
  GET    /travel-plans/{planId}/matches    -> discoverMatchesForPlan
  GET    /travel-plans/{planId}/fare-estimate -> getFareEstimate
"""

from math import ceil
from typing import Annotated, NoReturn

from app.api.deps import get_current_user, get_db
from app.core import matching
from app.crud import location as location_crud
from app.crud import travel_plan as plan_crud
from app.crud import user as user_crud
from app.models.travel_plan import LuggageType
from app.models.travel_plan import TravelPlan as TravelPlanModel
from app.models.user import User as UserModel
from app.schemas.discovery import Candidate, CandidatePage, FareEstimate, Money
from app.schemas.travel_plan import (TravelPlan, TravelPlanInput,
                                     TravelPlanPage, TravelPlanStatus,
                                     TravelPlanUpdate)
from app.schemas.user import TravellerProfile
from fastapi import (APIRouter, Depends, Header, HTTPException, Query, Request,
                     Response, status)
from sqlalchemy.orm import Session

router = APIRouter()

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[UserModel, Depends(get_current_user)]


@router.get(
    "",
    summary="List travel plans",
    operation_id="listTravelPlans",
)
def list_travel_plans(
    db: DbSession,
    current_user: CurrentUser,
    status_filter: Annotated[
        TravelPlanStatus | None, Query(alias="status")
    ] = None,
    mine: Annotated[
        bool, Query(description="When true (default) returns only the caller's plans.")
    ] = True,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    limit: Annotated[int, Query(ge=1, le=100, description="Items per page.")] = 20,
) -> TravelPlanPage:
    """Return a paginated page of the authenticated user's travel plans."""
    # Discovery of other travellers' plans happens via the dedicated matches
    # endpoint, so listing is always scoped to the caller for privacy.
    _ = mine
    items, total = plan_crud.list_for_user(
        db, user_id=current_user.user_id, status=status_filter, page=page, limit=limit
    )
    return TravelPlanPage(
        items=[TravelPlan.model_validate(item) for item in items],
        page=page,
        limit=limit,
        total_items=total,
        total_pages=ceil(total / limit) if total else 0,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a travel plan",
    operation_id="createTravelPlan",
)
def create_travel_plan(
    payload: TravelPlanInput,
    request: Request,
    response: Response,
    db: DbSession,
    current_user: CurrentUser,
) -> TravelPlan:
    """Publish a new travel plan; rejects invalid routes/windows and duplicate active plans."""
    source_id = _parse_location_id(payload.source_location_id, "sourceLocationId")
    dest_id = _parse_location_id(payload.dest_location_id, "destLocationId")

    if source_id == dest_id:
        _unprocessable("destLocationId", "Destination must differ from source.")
    if payload.depart_until < payload.depart_from:
        _unprocessable("departUntil", "departUntil must be on or after departFrom.")
    if location_crud.get_by_id(db, source_id) is None:
        _unprocessable("sourceLocationId", "Source location does not exist.")
    if location_crud.get_by_id(db, dest_id) is None:
        _unprocessable("destLocationId", "Destination location does not exist.")

    if plan_crud.find_active_duplicate(
        db, user_id=current_user.user_id, source_id=source_id, dest_id=dest_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active plan for this route already exists.",
        )

    plan = plan_crud.create(
        db,
        user_id=current_user.user_id,
        source_id=source_id,
        dest_id=dest_id,
        data=payload,
    )
    response.headers["Location"] = str(
        request.url_for("get_travel_plan_by_id", plan_id=plan.plan_id)
    )
    return TravelPlan.model_validate(plan)


@router.get(
    "/{plan_id}",
    summary="Get a travel plan",
    operation_id="getTravelPlanById",
)
def get_travel_plan_by_id(
    plan_id: str, response: Response, db: DbSession
) -> TravelPlan:
    """Return a single travel plan and its concurrency ETag."""
    plan = _get_plan_or_404(db, plan_id)
    response.headers["ETag"] = _etag_for(plan)
    return TravelPlan.model_validate(plan)


@router.patch(
    "/{plan_id}",
    summary="Update a travel plan",
    operation_id="updateTravelPlan",
)
def update_travel_plan(
    plan_id: str,
    payload: TravelPlanUpdate,
    response: Response,
    db: DbSession,
    current_user: CurrentUser,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> TravelPlan:
    """Partially update a plan the caller owns, honouring optimistic concurrency."""
    plan = _get_plan_or_404(db, plan_id)
    _require_owner(plan, current_user)

    if if_match is not None and if_match != _etag_for(plan):
        raise HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail="The plan was modified by another request.",
        )

    effective_from = payload.depart_from or plan.depart_from
    effective_until = payload.depart_until or plan.depart_until
    if effective_until < effective_from:
        _unprocessable("departUntil", "departUntil must be on or after departFrom.")

    plan = plan_crud.update(db, plan, payload)
    response.headers["ETag"] = _etag_for(plan)
    return TravelPlan.model_validate(plan)


@router.delete(
    "/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancel / delete a travel plan",
    operation_id="deleteTravelPlan",
)
def delete_travel_plan(
    plan_id: str, db: DbSession, current_user: CurrentUser
) -> Response:
    """Cancel a plan the caller owns; repeat calls are idempotent (still 204)."""
    plan = _get_plan_or_404(db, plan_id)
    _require_owner(plan, current_user)
    plan_crud.cancel(db, plan)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{plan_id}/matches",
    tags=["Discovery"],
    summary="Discover compatible travellers for a plan",
    operation_id="discoverMatchesForPlan",
)
def discover_matches_for_plan(
    plan_id: str,
    db: DbSession,
    min_score: Annotated[int, Query(alias="minScore", ge=0, le=100)] = 0,
    radius_km: Annotated[float, Query(alias="radiusKm", ge=0, le=50)] = 4,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    limit: Annotated[int, Query(ge=1, le=100, description="Items per page.")] = 20,
) -> CandidatePage:
    """Return other active plans ranked by compatibility (proximity, time, luggage)."""
    plan = _get_plan_or_404(db, plan_id)
    plan_dest = _destination_point(plan)

    scored: list[Candidate] = []
    for candidate in plan_crud.discover_candidates(db, plan):
        distance_km = _candidate_distance_km(plan_dest, candidate)
        if distance_km is not None and distance_km > radius_km:
            continue

        score = matching.compatibility_score(
            distance_km=distance_km,
            radius_km=radius_km,
            a_from=plan.depart_from,
            a_until=plan.depart_until,
            b_from=candidate.depart_from,
            b_until=candidate.depart_until,
            luggage_ok=not _has_oversized(plan, candidate),
        )
        if score < min_score:
            continue

        scored.append(
            Candidate(
                plan=TravelPlan.model_validate(candidate),
                traveller=_traveller_of(db, candidate),
                compatibility_score=score,
                destination_distance_km=distance_km,
                estimated_savings=_shared_savings(plan),
            )
        )

    scored.sort(key=lambda c: c.compatibility_score, reverse=True)
    total = len(scored)
    start = (page - 1) * limit
    return CandidatePage(
        items=scored[start : start + limit],
        page=page,
        limit=limit,
        total_items=total,
        total_pages=ceil(total / limit) if total else 0,
    )


@router.get(
    "/{plan_id}/fare-estimate",
    tags=["Discovery"],
    summary="Estimate taxi fare and per-person split",
    operation_id="getFareEstimate",
)
def get_fare_estimate(
    plan_id: str,
    db: DbSession,
    passengers: Annotated[int | None, Query(ge=1, le=10)] = None,
) -> FareEstimate:
    """Return the total fare and per-person split for sharing the plan's ride."""
    plan = _get_plan_or_404(db, plan_id)
    head_count = passengers or plan.passenger_count
    distance_km = _route_distance_km(plan)

    total, per_person, savings = matching.estimate_fare_minor(distance_km, head_count)
    currency = matching.currency()
    return FareEstimate(
        total_fare=Money(amount_minor=total, currency=currency),
        per_person_fare=Money(amount_minor=per_person, currency=currency),
        savings=Money(amount_minor=savings, currency=currency),
        passengers=head_count,
    )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _parse_location_id(value: str, field: str) -> int:
    """Convert an opaque location id string to an int or raise 422."""
    try:
        return int(value)
    except (TypeError, ValueError):
        _unprocessable(field, "Must be a valid location id.")


def _unprocessable(field: str, detail: str) -> NoReturn:
    """Raise a 422 for a semantic validation failure."""
    _ = field
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=detail,
    )


def _get_plan_or_404(db: Session, plan_id: str) -> TravelPlanModel:
    """Resolve an opaque string plan id to a stored plan or raise 404."""
    try:
        primary_key = int(plan_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Travel plan not found."
        ) from None

    plan = plan_crud.get_by_id(db, primary_key)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Travel plan not found."
        )
    return plan


def _require_owner(plan: TravelPlanModel, user: UserModel) -> None:
    """Raise 403 unless the plan belongs to the authenticated user."""
    if plan.user_id != user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not own this travel plan.",
        )


def _etag_for(plan: TravelPlanModel) -> str:
    """Build a weak ETag from the plan's last-updated timestamp."""
    stamp = int(plan.updated_at.timestamp()) if plan.updated_at else 0
    return f'W/"{plan.plan_id}-{stamp}"'


def _has_oversized(a: TravelPlanModel, b: TravelPlanModel) -> bool:
    """Return whether either plan carries oversized luggage."""
    return LuggageType.oversized in (a.luggage_type, b.luggage_type)


def _traveller_of(db: Session, plan: TravelPlanModel) -> TravellerProfile:
    """Return the public traveller profile for a plan's owner."""
    owner = user_crud.get_by_id(db, plan.user_id)
    return TravellerProfile.model_validate(owner)


def _point_of(latitude, longitude) -> tuple[float, float] | None:
    """Return a (lat, lng) float tuple, or None when either value is missing."""
    if latitude is None or longitude is None:
        return None
    return float(latitude), float(longitude)


def _destination_point(plan: TravelPlanModel) -> tuple[float, float] | None:
    """Prefer the plan's precise destination coordinates, falling back to the location."""
    point = _point_of(plan.dest_latitude, plan.dest_longitude)
    if point is not None:
        return point
    return _point_of(plan.destination.latitude, plan.destination.longitude)


def _candidate_distance_km(
    origin: tuple[float, float] | None,
    candidate: TravelPlanModel,
) -> float | None:
    """Distance between the reference destination and a candidate's destination."""
    if origin is None:
        return None
    other = _destination_point(candidate)
    if other is None:
        return None
    return matching.haversine_km(origin[0], origin[1], other[0], other[1])


def _route_distance_km(plan: TravelPlanModel) -> float:
    """Distance from the plan's source to its destination (0 when coordinates are missing)."""
    source = _point_of(plan.source.latitude, plan.source.longitude)
    dest = _destination_point(plan)
    if source is None or dest is None:
        return 0.0
    return matching.haversine_km(source[0], source[1], dest[0], dest[1])


def _shared_savings(plan: TravelPlanModel) -> Money:
    """Estimated per-person savings when the plan's ride is shared by two travellers."""
    _total, _per_person, savings = matching.estimate_fare_minor(
        _route_distance_km(plan), 2
    )
    return Money(amount_minor=savings, currency=matching.currency())
