from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo.errors import ConnectionFailure
from config import settings
import logging

logger = logging.getLogger(__name__)

class MongoDB:
    client: AsyncIOMotorClient = None
    db: AsyncIOMotorDatabase = None

mongodb = MongoDB()


async def connect_to_mongo() -> None:
    """Open connection pool on app startup."""
    mongodb.client = AsyncIOMotorClient(
        settings.MONGO_CONNECTION_STRING,
        serverSelectionTimeoutMS=5000,
    )
    # Verify the connection is actually reachable before proceeding
    await mongodb.client.admin.command("ping")
    mongodb.db = mongodb.client[settings.MONGO_DB_NAME]
    logger.info("Connected to MongoDB — db: %s", settings.MONGO_DB_NAME)


async def close_mongo_connection() -> None:
    """Close connection pool on app shutdown."""
    if mongodb.client:
        mongodb.client.close()
        logger.info("MongoDB connection closed")


def get_db() -> AsyncIOMotorDatabase:
    """
    FastAPI dependency — inject this into any route or service that needs the db.

    Usage in a route:
        @router.get("/")
        async def my_route(db: AsyncIOMotorDatabase = Depends(get_db)):
            ...
    """
    if mongodb.db is None:
        raise ConnectionFailure("Database not initialised. Did the app start correctly?")
    return mongodb.db
