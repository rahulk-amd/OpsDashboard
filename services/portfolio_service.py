"""
Portfolio metrics service.

Computes three rolling-24h metrics from the `recommended_instances` collection
and optionally joins them with `portfolios` documents.

Collections
-----------
  portfolios             — master list of portfolios
  recommended_instances  — every recommendation record; must have a `created_at`
                           (datetime) field and a `portfolio_id` field that
                           references a portfolio document's _id.

Metrics returned per portfolio (or globally)
--------------------------------------------
  active_records         — count of records created in the last 24 h
  rpm                    — active_records / 1440  (requests per minute)
  avg_generation_time_sec— average time gap between consecutive records (seconds)
                           falls back to 86400 / N when only one record exists
"""

from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

_COL_PORTFOLIOS = "portfolios"
_COL_RECOMMENDED = "recommended_instances"
_WINDOW_HOURS = 24
_WINDOW_MINUTES = _WINDOW_HOURS * 60       # 1440
_WINDOW_SECONDS = _WINDOW_HOURS * 3600    # 86400


# ── private helpers ───────────────────────────────────────────────────────────

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _since() -> datetime:
    return _now_utc() - timedelta(hours=_WINDOW_HOURS)


def _serialize(doc: dict) -> dict:
    if doc and "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return doc


async def _count_active(db: AsyncIOMotorDatabase, match: dict) -> int:
    """Count recommended_instance records that fall inside the 24-h window."""
    pipeline = [{"$match": match}, {"$count": "total"}]
    result = await db[_COL_RECOMMENDED].aggregate(pipeline).to_list(1)
    return result[0]["total"] if result else 0


async def _avg_gap_seconds(db: AsyncIOMotorDatabase, match: dict, count: int) -> float:
    """
    Average time gap between consecutive records (seconds).

    When count <= 1 we cannot compute a meaningful gap, so we fall back to
    the simplified formula:  86400 / max(count, 1)
    """
    if count <= 1:
        return round(_WINDOW_SECONDS / max(count, 1), 2)

    # Push all timestamps in order, then map adjacent differences (in ms),
    # then average those differences.
    pipeline = [
        {"$match": match},
        {"$sort": {"created_at": 1}},
        {"$group": {"_id": None, "times": {"$push": "$created_at"}}},
        {
            "$project": {
                "diffs": {
                    "$map": {
                        "input": {"$range": [1, {"$size": "$times"}]},
                        "as": "i",
                        "in": {
                            "$subtract": [
                                {"$arrayElemAt": ["$times", "$$i"]},
                                {"$arrayElemAt": ["$times", {"$subtract": ["$$i", 1]}]},
                            ]
                        },
                    }
                }
            }
        },
        {"$project": {"avg_diff_ms": {"$avg": "$diffs"}}},
    ]
    result = await db[_COL_RECOMMENDED].aggregate(pipeline).to_list(1)
    if not result or result[0].get("avg_diff_ms") is None:
        return round(_WINDOW_SECONDS / count, 2)

    return round(result[0]["avg_diff_ms"] / 1000, 2)  # ms → seconds


def _build_metrics(count: int, avg_gen_time_sec: float) -> dict:
    rpm = round(count / _WINDOW_MINUTES, 4) if count else 0.0
    return {
        "active_records": count,
        "rpm": rpm,
        "avg_generation_time_sec": avg_gen_time_sec,
    }


# ── public API ────────────────────────────────────────────────────────────────

async def get_global_metrics(db: AsyncIOMotorDatabase) -> dict:
    """
    Single summary object across ALL recommended_instances in the last 24 h.

    Returns:
        {
            "window_hours": 24,
            "computed_at": "2025-...",
            "active_records": 3200,
            "rpm": 2.2222,
            "avg_generation_time_sec": 27.0
        }

    Route usage:
        @router.get("/metrics")
        async def metrics(db=Depends(get_db)):
            return await get_global_metrics(db)
    """
    since = _since()
    match = {"created_at": {"$gte": since}}
    count = await _count_active(db, match)
    avg = await _avg_gap_seconds(db, match, count)
    return {
        "window_hours": _WINDOW_HOURS,
        "computed_at": _now_utc().isoformat(),
        **_build_metrics(count, avg),
    }


async def get_all_portfolios_with_metrics(db: AsyncIOMotorDatabase) -> list[dict]:
    """
    Fetch every portfolio and embed its rolling-24h metrics.

    Each portfolio document is enriched with:
        {
            "_id": "...",
            ...portfolio fields...,
            "metrics": {
                "active_records": int,
                "rpm": float,
                "avg_generation_time_sec": float
            }
        }

    Route usage:
        @router.get("/portfolios")
        async def portfolios(db=Depends(get_db)):
            return await get_all_portfolios_with_metrics(db)
    """
    since = _since()
    portfolios = await db[_COL_PORTFOLIOS].find().to_list(None)

    result = []
    for portfolio in portfolios:
        pid = portfolio["_id"]  # ObjectId
        match = {
            "created_at": {"$gte": since},
            "portfolio_id": pid,
        }
        count = await _count_active(db, match)
        avg = await _avg_gap_seconds(db, match, count)
        doc = _serialize(portfolio)
        doc["metrics"] = _build_metrics(count, avg)
        result.append(doc)

    return result


async def get_portfolio_with_metrics(db: AsyncIOMotorDatabase, portfolio_id: str) -> dict | None:
    """
    Fetch a single portfolio by its _id string and embed its metrics.

    Returns None if the portfolio does not exist.

    Route usage:
        @router.get("/portfolios/{portfolio_id}")
        async def portfolio(portfolio_id: str, db=Depends(get_db)):
            data = await get_portfolio_with_metrics(db, portfolio_id)
            if not data:
                raise HTTPException(404, "Portfolio not found")
            return data
    """
    try:
        oid = ObjectId(portfolio_id)
    except Exception:
        return None

    portfolio = await db[_COL_PORTFOLIOS].find_one({"_id": oid})
    if not portfolio:
        return None

    since = _since()
    match = {"created_at": {"$gte": since}, "portfolio_id": oid}
    count = await _count_active(db, match)
    avg = await _avg_gap_seconds(db, match, count)

    doc = _serialize(portfolio)
    doc["metrics"] = _build_metrics(count, avg)
    return doc


async def get_app_recommendations(
    db: AsyncIOMotorDatabase,
    app_name: str,
    skip: int = 0,
    limit: int = 0,
) -> list[dict]:
    """
    Fetch flattened recommendation records (tiers I, II, III) for a given
    app_name (e.g. "EIA", "CCA").

    Each source recommendation expands into three dicts — one per tier.
    Returns an empty list when no portfolios match the app_name.
    """
    portfolios = await db[_COL_PORTFOLIOS].find({"app_name": app_name}).to_list(None)
    if not portfolios:
        return []

    portfolio_map = {str(p["_id"]): p for p in portfolios}
    portfolio_ids = list(portfolio_map.keys())

    query = {"portfolio_id": {"$in": portfolio_ids}}
    cursor = db[_COL_RECOMMENDED].find(query).sort("created_at", -1)
    if skip > 0:
        cursor = cursor.skip(skip)
    if limit > 0:
        cursor = cursor.limit(limit)
    recommendations = await cursor.to_list(None)

    result = []
    for rec in recommendations:
        port = portfolio_map.get(str(rec.get("portfolio_id")))
        if not port:
            continue
        port_name = port.get("name", "Unknown")
        model_value = port.get("model") or "NULL"

        for tier, inst_key, savings_key in (
            ("I",   "Recommendation I Instance",   "Annual Savings I"),
            ("II",  "Recommendation II Instance",  "Annual Savings II"),
            ("III", "Recommendation III Instance", "Annual Savings III"),
        ):
            result.append({
                "portfolio_name":    port_name,
                "current_instance":  rec.get("Current Instance", ""),
                "model":             model_value,
                "zone":              rec.get("Zone", ""),
                "recommendation_tier": tier,
                "recommended_instance": rec.get(inst_key, ""),
                "annual_savings":    rec.get(savings_key, ""),
                "conf":              None,
                "status":            None,
            })

    return result


async def get_rpm_buckets(
    db: AsyncIOMotorDatabase,
    portfolio_id: str | None = None,
) -> list[dict]:
    """
    Per-minute RPM breakdown for the last 24 h (useful for sparklines/charts).

    Returns a list sorted by minute ascending:
        [{"minute": "2025-06-01T10:03:00Z", "count": 4}, ...]

    Route usage:
        @router.get("/portfolios/{portfolio_id}/rpm-buckets")
        async def rpm_chart(portfolio_id: str, db=Depends(get_db)):
            return await get_rpm_buckets(db, portfolio_id)
    """
    since = _since()
    match: dict = {"created_at": {"$gte": since}}
    if portfolio_id:
        try:
            match["portfolio_id"] = ObjectId(portfolio_id)
        except Exception:
            return []

    pipeline = [
        {"$match": match},
        {
            "$group": {
                "_id": {
                    "$dateTrunc": {"date": "$created_at", "unit": "minute"}
                },
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"_id": 1}},
        {"$project": {"_id": 0, "minute": "$_id", "count": 1}},
    ]
    buckets = await db[_COL_RECOMMENDED].aggregate(pipeline).to_list(None)
    for b in buckets:
        if isinstance(b.get("minute"), datetime):
            b["minute"] = b["minute"].isoformat()
    return buckets
