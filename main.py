from contextlib import asynccontextmanager
from fastapi import FastAPI
from database import connect_to_mongo, close_mongo_connection


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_to_mongo()
    yield
    await close_mongo_connection()


app = FastAPI(title="OpsDashboard API", lifespan=lifespan)


# ── Health check ─────────────────────────────────────────────────────────────

@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok"}


# ── Register your team's routers here ────────────────────────────────────────
from routes.portfolios import router as portfolios_router
app.include_router(portfolios_router, prefix="/portfolios", tags=["portfolios"])

from routes.recommendations import router as recommendations_router
app.include_router(recommendations_router, prefix="/recommendations", tags=["recommendations"])

# from routes.incidents import router as incidents_router
# app.include_router(incidents_router, prefix="/incidents", tags=["incidents"])
