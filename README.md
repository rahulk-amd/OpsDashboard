# OpsDashboard API

A FastAPI + MongoDB backend service that computes rolling-24h operational metrics
across portfolios and recommendation instances.

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Project Structure](#project-structure)
- [Setup](#setup)
- [Environment Variables](#environment-variables)
- [Running the Server](#running-the-server)
- [API Endpoints](#api-endpoints)
- [Metric Formulas](#metric-formulas)
- [MongoDB Collection Schema](#mongodb-collection-schema)
- [Adding New Routes (for the team)](#adding-new-routes-for-the-team)

---

## Prerequisites

| Tool | Minimum Version | Check |
|---|---|---|
| Python | 3.11+ | `python --version` |
| MongoDB | 6.0+ (local) | `mongod --version` |
| pip | latest | `pip --version` |

Make sure MongoDB is running locally before starting the server.

```bash
# Start MongoDB (if not running as a service)
mongod --dbpath /data/db
```

---

## Project Structure

```
OpsDashboard/
│
├── main.py                        # FastAPI app entry point + router registration
├── config.py                      # Pydantic Settings — reads .env automatically
├── database.py                    # MongoDB connection singleton + get_db() dependency
│
├── services/
│   ├── __init__.py
│   ├── mongo_service.py           # Generic CRUD helpers (reusable across any collection)
│   └── portfolio_service.py       # Portfolio + recommended_instances metric logic
│
├── routes/
│   ├── __init__.py
│   └── portfolios.py              # Portfolio API routes (team plugs in here)
│
├── .env                           # Local secrets — DO NOT commit to git
├── .env.example                   # Template — safe to commit
├── requirements.txt
└── README.md
```

---

## Setup

### 1. Clone / download the project

```bash
cd OpsDashboard
```

### 2. Create a virtual environment

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS / Linux
python -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy the example file and fill in your values:

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

Open `.env` and set your values (see [Environment Variables](#environment-variables) below).

---

## Environment Variables

These live in `.env` at the project root and are loaded automatically by `config.py`.

| Variable | Description | Example |
|---|---|---|
| `MONGO_CONNECTION_STRING` | Full MongoDB URI | `mongodb://localhost:27017` |
| `MONGO_DB_NAME` | Database name to use | `ops_dashboard` |

**`.env` example:**

```env
MONGO_CONNECTION_STRING=mongodb://localhost:27017
MONGO_DB_NAME=ops_dashboard
```

> If your MongoDB instance uses authentication:
> ```env
> MONGO_CONNECTION_STRING=mongodb://username:password@localhost:27017
> ```

---

## Running the Server

```bash
# Development — auto-reloads on file changes
uvicorn main:app --reload

# Development on a custom port
uvicorn main:app --reload --port 8080

# Production
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

Once running, open:

| URL | Description |
|---|---|
| `http://localhost:8000/docs` | Swagger UI — interactive API explorer |
| `http://localhost:8000/redoc` | ReDoc — alternative API docs |
| `http://localhost:8000/health` | Health check endpoint |

---

## API Endpoints

### Health

```
GET /health
```

```json
{ "status": "ok" }
```

---

### Portfolios

#### Get global rolling-24h metrics (across all portfolios)

```
GET /portfolios/metrics
```

**Response:**

```json
{
  "window_hours": 24,
  "computed_at": "2025-06-01T10:00:00+00:00",
  "active_records": 3200,
  "rpm": 2.2222,
  "avg_generation_time_sec": 27.0
}
```

---

#### List all portfolios with embedded metrics

```
GET /portfolios/
```

**Response:**

```json
[
  {
    "_id": "663f1a2b...",
    "name": "Portfolio A",
    "metrics": {
      "active_records": 800,
      "rpm": 0.5556,
      "avg_generation_time_sec": 108.0
    }
  }
]
```

---

#### Get a single portfolio with metrics

```
GET /portfolios/{portfolio_id}
```

| Parameter | Type | Description |
|---|---|---|
| `portfolio_id` | string | MongoDB `_id` of the portfolio |

**Response:** Same shape as one item in the list above.
Returns `404` if the portfolio does not exist.

---

#### Get per-minute RPM breakdown (for charts)

```
GET /portfolios/{portfolio_id}/rpm-buckets
```

**Response:**

```json
[
  { "minute": "2025-06-01T08:03:00", "count": 4 },
  { "minute": "2025-06-01T08:04:00", "count": 7 }
]
```

---

## Metric Formulas

All metrics are computed over a **rolling 24-hour window** (`now - 24h → now`).

### Active Records

Count of `recommended_instances` documents whose `created_at` falls inside the window.

```
Active Records = COUNT(*) WHERE created_at >= NOW() - 24h
```

### Requests per Minute (RPM)

```
RPM = Active Records / 1440
```

`1440` = total minutes in 24 hours.

### Average Generation Time

Average time gap between consecutive records (seconds).
Uses actual time differences between records sorted by `created_at`:

```
Avg Generation Time = AVERAGE( T[i] - T[i-1] )  for i = 2..N
```

Falls back to `86400 / N` when only one record exists in the window.

---

## MongoDB Collection Schema

### `portfolios`

```json
{
  "_id": "ObjectId",
  "name": "string",
  "..."  : "any other portfolio fields"
}
```

### `recommended_instances`

```json
{
  "_id": "ObjectId",
  "portfolio_id": "ObjectId",   // references portfolios._id
  "created_at": "Date",         // native MongoDB Date — NOT a string
  "..."  : "any other fields"
}
```

> **Important:** `created_at` must be stored as a native MongoDB `Date` type,
> not as an ISO string, for the aggregation pipeline to work correctly.

---

## Adding New Routes (for the team)

Your team only needs to follow these three steps:

### Step 1 — Create a route file

```python
# routes/incidents.py
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from database import get_db
from services.mongo_service import fetch_all, fetch_by_id, insert_one

router = APIRouter()

@router.get("/")
async def list_incidents(db: AsyncIOMotorDatabase = Depends(get_db)):
    return await fetch_all(db, "incidents", query={"status": "open"})

@router.get("/{id}")
async def get_incident(id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    doc = await fetch_by_id(db, "incidents", id)
    if not doc:
        raise HTTPException(404, "Not found")
    return doc
```

### Step 2 — Register the router in `main.py`

```python
from routes.incidents import router as incidents_router
app.include_router(incidents_router, prefix="/incidents", tags=["incidents"])
```

### Step 3 — Done. Start the server and test at `/docs`.

---

### Available generic service functions (`services/mongo_service.py`)

| Function | Description |
|---|---|
| `fetch_all(db, collection, query, ...)` | Paginated list with filter, projection, sort |
| `fetch_one(db, collection, query)` | First document matching query |
| `fetch_by_id(db, collection, id)` | Document by `_id` string |
| `count_documents(db, collection, query)` | Count matching documents |
| `insert_one(db, collection, document)` | Insert → returns new `_id` string |
| `insert_many(db, collection, documents)` | Bulk insert |
| `update_one(db, collection, query, data)` | Partial update (auto-wraps in `$set`) |
| `update_by_id(db, collection, id, data)` | Update by `_id` string |
| `delete_one(db, collection, query)` | Delete by query |
| `delete_by_id(db, collection, id)` | Delete by `_id` string |
| `aggregate(db, collection, pipeline)` | Raw aggregation pipeline |
