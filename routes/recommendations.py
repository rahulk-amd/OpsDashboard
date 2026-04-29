from fastapi import APIRouter, Depends, Query
from motor.motor_asyncio import AsyncIOMotorDatabase

from database import get_db
from services.portfolio_service import get_app_recommendations

router = APIRouter()

_DEFAULT_LIMIT = 10


@router.get("/{app_name}")
async def recommendations_by_app(
    app_name: str,
    skip: int = Query(default=0, ge=0, description="Number of source records to skip"),
    limit: int = Query(default=0, ge=0, description="Max source records to return (0 uses default of 10)"),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """
    Return flattened tier I/II/III recommendations for a given app.

    Supported app_name values: EIA, CCA (case-sensitive).
    Each source recommendation record expands into three entries — one per tier.
    limit defaults to 10 when omitted or set to 0.
    """
    app_upper = app_name.upper()
    effective_limit = limit if limit > 0 else _DEFAULT_LIMIT
    data = await get_app_recommendations(db, app_upper, skip=skip, limit=effective_limit)
    return {
        "app_name": app_upper,
        "skip": skip,
        "limit": effective_limit,
        "count": len(data),
        "recommendations": data,
    }
