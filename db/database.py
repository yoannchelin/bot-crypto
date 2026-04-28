"""
db/database.py
===============
Gestion des connexions à la base de données.

Deux versions :
- async : utilisée par FastAPI (non-bloquant, plusieurs requêtes en parallèle)
- sync : utilisée par les scripts (backtest, live agent) — plus simple

SQLAlchemy gère l'abstraction. On peut migrer SQLite → Postgres en changeant
juste l'URL de connexion dans config.py.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session as SyncSession
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from contextlib import contextmanager, asynccontextmanager

from config import STORAGE
from db.models import Base


# === ASYNC (utilisé par FastAPI) ===
async_engine = create_async_engine(
    STORAGE.database_url,
    echo=False,                 # Mettre True pour voir toutes les requêtes SQL (debug)
    pool_pre_ping=True,
)
AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# === SYNC (utilisé par les scripts) ===
sync_engine = create_engine(
    STORAGE.database_url_sync,
    echo=False,
    pool_pre_ping=True,
)
SyncSessionLocal = sessionmaker(bind=sync_engine, expire_on_commit=False)


async def init_db():
    """Crée toutes les tables si elles n'existent pas. À appeler au démarrage."""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def init_db_sync():
    """Version synchrone pour les scripts."""
    Base.metadata.create_all(sync_engine)


@asynccontextmanager
async def get_async_session():
    """Context manager pour utiliser une session async."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@contextmanager
def get_sync_session():
    """Context manager pour utiliser une session sync."""
    session = SyncSessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# Dependency pour FastAPI
async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
