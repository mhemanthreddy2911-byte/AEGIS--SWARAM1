import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import settings

url = settings.database_url
connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Optional Redis pub/sub bus with in-memory fallback
class EventBus:
    def __init__(self):
        self.subscribers = []
        self.redis = None
        if settings.redis_url:
            try:
                import redis.asyncio as aioredis
                self.redis = aioredis.from_url(settings.redis_url)
            except Exception:
                self.redis = None
    async def publish(self, msg: dict):
        for q in list(self.subscribers):
            try: q.put_nowait(msg)
            except Exception: pass
        if self.redis:
            try:
                import json
                await self.redis.publish("aegis:events", json.dumps(msg))
            except Exception: pass

bus = EventBus()
