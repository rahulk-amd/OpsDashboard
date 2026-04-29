"""
Generic MongoDB service layer.

Each function accepts a `db` argument (injected via FastAPI's Depends(get_db)).
Your team only needs to:
  1. Import the function they need.
  2. Pass `db: AsyncIOMotorDatabase = Depends(get_db)` in the route signature.
  3. Call the service function with that db instance.

Collections are passed as plain strings so a single service covers every
collection in the database — no per-collection boilerplate needed.
"""

from typing import Any
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING


# ── helpers ──────────────────────────────────────────────────────────────────

def _serialize(doc: dict) -> dict:
    """Convert ObjectId → str so the dict is JSON-serialisable."""
    if doc and "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return doc


# ── READ ─────────────────────────────────────────────────────────────────────

async def fetch_all(
    db: AsyncIOMotorDatabase,
    collection: str,
    query: dict = None,
    projection: dict = None,
    skip: int = 0,
    limit: int = 100,
    sort_by: str = "_id",
    sort_order: str = "asc",
) -> list[dict]:
    """
    Return a list of documents from *collection* matching *query*.

    Args:
        db:          Injected database instance.
        collection:  Collection name, e.g. "users", "incidents".
        query:       MongoDB filter dict.  Defaults to {} (all documents).
        projection:  Fields to include/exclude, e.g. {"password": 0}.
        skip:        Pagination offset.
        limit:       Max documents returned.  Use 0 for unlimited (careful!).
        sort_by:     Field name to sort on.
        sort_order:  "asc" or "desc".

    Example (in a route):
        docs = await fetch_all(db, "incidents", query={"status": "open"}, limit=50)
    """
    query = query or {}
    order = ASCENDING if sort_order == "asc" else DESCENDING
    cursor = (
        db[collection]
        .find(query, projection)
        .sort(sort_by, order)
        .skip(skip)
        .limit(limit)
    )
    return [_serialize(doc) async for doc in cursor]


async def fetch_one(
    db: AsyncIOMotorDatabase,
    collection: str,
    query: dict,
    projection: dict = None,
) -> dict | None:
    """
    Return a single document matching *query*, or None.

    Example:
        doc = await fetch_one(db, "users", {"email": "ops@example.com"})
    """
    doc = await db[collection].find_one(query, projection)
    return _serialize(doc) if doc else None


async def fetch_by_id(
    db: AsyncIOMotorDatabase,
    collection: str,
    doc_id: str,
) -> dict | None:
    """
    Return a document by its _id string.

    Example:
        doc = await fetch_by_id(db, "incidents", "663f1a2b...")
    """
    try:
        oid = ObjectId(doc_id)
    except Exception:
        return None
    doc = await db[collection].find_one({"_id": oid})
    return _serialize(doc) if doc else None


async def count_documents(
    db: AsyncIOMotorDatabase,
    collection: str,
    query: dict = None,
) -> int:
    """Return the number of documents matching *query*."""
    return await db[collection].count_documents(query or {})


# ── WRITE ────────────────────────────────────────────────────────────────────

async def insert_one(
    db: AsyncIOMotorDatabase,
    collection: str,
    document: dict,
) -> str:
    """
    Insert a single document and return its new _id as a string.

    Example:
        new_id = await insert_one(db, "incidents", {"title": "Disk full", "status": "open"})
    """
    result = await db[collection].insert_one(document)
    return str(result.inserted_id)


async def insert_many(
    db: AsyncIOMotorDatabase,
    collection: str,
    documents: list[dict],
) -> list[str]:
    """Insert multiple documents and return their _ids as strings."""
    result = await db[collection].insert_many(documents)
    return [str(oid) for oid in result.inserted_ids]


# ── UPDATE ───────────────────────────────────────────────────────────────────

async def update_one(
    db: AsyncIOMotorDatabase,
    collection: str,
    query: dict,
    update_data: dict,
    upsert: bool = False,
) -> int:
    """
    Update the first document matching *query*.  Returns modified_count (0 or 1).

    *update_data* should already include the MongoDB operator ($set, $push …).
    If you pass a plain dict it is automatically wrapped in {"$set": …}.

    Example:
        modified = await update_one(db, "incidents", {"_id": ObjectId(id)}, {"status": "resolved"})
    """
    if not any(k.startswith("$") for k in update_data):
        update_data = {"$set": update_data}
    result = await db[collection].update_one(query, update_data, upsert=upsert)
    return result.modified_count


async def update_by_id(
    db: AsyncIOMotorDatabase,
    collection: str,
    doc_id: str,
    update_data: dict,
) -> int:
    """Convenience wrapper — update a document by its string _id."""
    try:
        oid = ObjectId(doc_id)
    except Exception:
        return 0
    return await update_one(db, collection, {"_id": oid}, update_data)


# ── DELETE ───────────────────────────────────────────────────────────────────

async def delete_one(
    db: AsyncIOMotorDatabase,
    collection: str,
    query: dict,
) -> int:
    """Delete the first document matching *query*.  Returns deleted_count."""
    result = await db[collection].delete_one(query)
    return result.deleted_count


async def delete_by_id(
    db: AsyncIOMotorDatabase,
    collection: str,
    doc_id: str,
) -> int:
    """Delete a document by its string _id."""
    try:
        oid = ObjectId(doc_id)
    except Exception:
        return 0
    return await delete_one(db, collection, {"_id": oid})


# ── AGGREGATION ──────────────────────────────────────────────────────────────

async def aggregate(
    db: AsyncIOMotorDatabase,
    collection: str,
    pipeline: list[dict],
) -> list[dict]:
    """
    Run an aggregation pipeline and return the result list.

    Example:
        result = await aggregate(db, "incidents", [
            {"$match": {"status": "open"}},
            {"$group": {"_id": "$severity", "count": {"$sum": 1}}},
        ])
    """
    cursor = db[collection].aggregate(pipeline)
    return [_serialize(doc) async for doc in cursor]
