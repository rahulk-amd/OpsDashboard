from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from database import get_db
from services.portfolio_service import (
    get_global_metrics,
    get_all_portfolios_with_metrics,
    get_portfolio_with_metrics,
    get_rpm_buckets,
)

router = APIRouter()


@router.get("/metrics")
async def global_metrics(db: AsyncIOMotorDatabase = Depends(get_db)):
    """Rolling-24h summary across all recommended_instances."""
    return await get_global_metrics(db)


@router.get("/")
async def list_portfolios(db: AsyncIOMotorDatabase = Depends(get_db)):
    """All portfolios with their rolling-24h metrics embedded."""
    return await get_all_portfolios_with_metrics(db)


@router.get("/{portfolio_id}")
async def get_portfolio(
    portfolio_id: str,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Single portfolio with its rolling-24h metrics."""
    data = await get_portfolio_with_metrics(db, portfolio_id)
    if not data:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return data


@router.get("/{portfolio_id}/rpm-buckets")
async def rpm_buckets(
    portfolio_id: str,
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Per-minute RPM breakdown for the last 24 h (for charts/sparklines)."""
    return await get_rpm_buckets(db, portfolio_id)
