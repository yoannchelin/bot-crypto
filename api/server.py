"""
api/server.py
==============
Serveur FastAPI qui expose toutes les données du bot.

Endpoints :
- GET  /health                          → état de l'API
- GET  /sessions                        → liste des sessions
- GET  /sessions/active                 → session active
- GET  /sessions/{id}                   → détails session
- GET  /sessions/{id}/summary           → résumé (pour le dashboard home)
- GET  /sessions/{id}/trades            → liste des trades
- GET  /sessions/{id}/positions         → positions ouvertes
- GET  /sessions/{id}/equity            → equity curve
- GET  /sessions/{id}/events            → événements récents
- GET  /sessions/{id}/regimes           → régimes par symbole
- GET  /sessions/{id}/strategy-stats    → stats par stratégie
- WS   /ws/{session_id}                 → WebSocket temps réel

CORS configuré pour Next.js en dev (localhost:3000).
Documentation auto-générée sur http://localhost:8765/docs
"""

import asyncio
import json
from datetime import datetime
from contextlib import asynccontextmanager
from typing import List, Optional
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from config import API, ROOT
from db import init_db, get_db, AsyncSessionLocal
from db.models import Session, Trade, Position, EquitySnapshot, Event, MarketRegime
from db.repository import (
    get_session_async, get_active_session_async, list_sessions_async,
    get_trades_async, get_open_positions_async, get_equity_curve_async,
    get_recent_events_async, get_recent_regimes_async, get_strategy_stats_async,
)
from api.schemas import (
    TradeOut, PositionOut, EquityPointOut, EventOut, SessionOut,
    StrategyStatsOut, SessionSummaryOut, RegimeOut, HealthOut,
)


# ============================================================
# LIFESPAN (startup/shutdown)
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Init la DB au démarrage."""
    await init_db()
    print(f"🚀 API démarrée sur http://{API.host}:{API.port}")
    print(f"📚 Documentation : http://{API.host}:{API.port}/docs")
    yield
    print("👋 API arrêtée.")


# ============================================================
# APP
# ============================================================

app = FastAPI(
    title="Quant Trading Agent API",
    version="2.0",
    description="API pour superviser le bot de trading crypto",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=API.cors_origins + ["*"],  # En dev on autorise tout
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Sert le dashboard statique sur "/"
DASHBOARD_DIR = ROOT / "dashboard"
if DASHBOARD_DIR.exists():
    @app.get("/")
    async def root():
        """Dashboard à la racine."""
        return FileResponse(DASHBOARD_DIR / "index.html")

    @app.get("/manifest.json")
    async def manifest():
        return FileResponse(DASHBOARD_DIR / "manifest.json")


# ============================================================
# HEALTH
# ============================================================

@app.get("/health", response_model=HealthOut)
async def health(db: AsyncSession = Depends(get_db)):
    """Endpoint de santé pour vérifier que l'API marche."""
    try:
        result = await db.execute(select(func.count()).select_from(Session))
        n_sessions = result.scalar() or 0
        active_count = await db.execute(
            select(func.count()).select_from(Session).where(Session.is_active == True)
        )
        return HealthOut(
            status="ok",
            timestamp=datetime.utcnow(),
            db_connected=True,
            active_sessions=active_count.scalar() or 0,
        )
    except Exception as e:
        raise HTTPException(503, f"DB error: {e}")


# ============================================================
# SESSIONS
# ============================================================

@app.get("/sessions", response_model=List[SessionOut])
async def list_sessions(limit: int = 20, db: AsyncSession = Depends(get_db)):
    sessions = await list_sessions_async(db, limit)
    return sessions


@app.get("/sessions/active", response_model=Optional[SessionOut])
async def active_session(mode: str = "live", db: AsyncSession = Depends(get_db)):
    """Récupère la session active courante (s'il y en a)."""
    sess = await get_active_session_async(db, mode=mode)
    return sess


@app.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(session_id: int, db: AsyncSession = Depends(get_db)):
    sess = await get_session_async(db, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    return sess


@app.get("/sessions/{session_id}/summary", response_model=SessionSummaryOut)
async def get_session_summary(session_id: int, db: AsyncSession = Depends(get_db)):
    """Résumé exhaustif d'une session — alimente la page d'accueil du dashboard."""
    sess = await get_session_async(db, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")

    # Dernier snapshot d'equity
    last_eq = await db.scalar(
        select(EquitySnapshot)
        .where(EquitySnapshot.session_id == session_id)
        .order_by(EquitySnapshot.timestamp.desc()).limit(1)
    )
    current_equity = last_eq.equity if last_eq else sess.initial_capital
    total_return = (current_equity / sess.initial_capital - 1) * 100

    # Trades count + win rate
    trades_count = await db.scalar(
        select(func.count(Trade.id)).where(Trade.session_id == session_id)
    ) or 0
    wins = await db.scalar(
        select(func.count(Trade.id)).where(
            Trade.session_id == session_id, Trade.pnl > 0
        )
    ) or 0
    win_rate = (wins / trades_count * 100) if trades_count else 0

    # Positions ouvertes
    n_open = await db.scalar(
        select(func.count(Position.id)).where(Position.session_id == session_id)
    ) or 0

    # Max drawdown
    max_dd = await db.scalar(
        select(func.min(EquitySnapshot.drawdown_pct))
        .where(EquitySnapshot.session_id == session_id)
    ) or 0

    return SessionSummaryOut(
        session=SessionOut.model_validate(sess),
        current_equity=current_equity,
        total_return_pct=total_return,
        n_trades=trades_count,
        n_open_positions=n_open,
        win_rate_pct=win_rate,
        max_drawdown_pct=max_dd,
        sharpe_ratio=None,  # Calculé côté frontend si besoin
    )


@app.get("/sessions/{session_id}/trades", response_model=List[TradeOut])
async def get_trades(session_id: int, limit: int = 100,
                     db: AsyncSession = Depends(get_db)):
    return await get_trades_async(db, session_id, limit)


@app.get("/sessions/{session_id}/positions", response_model=List[PositionOut])
async def get_positions(session_id: int, db: AsyncSession = Depends(get_db)):
    return await get_open_positions_async(db, session_id)


@app.get("/sessions/{session_id}/equity", response_model=List[EquityPointOut])
async def get_equity(session_id: int, limit: int = 1000,
                     db: AsyncSession = Depends(get_db)):
    return await get_equity_curve_async(db, session_id, limit)


@app.get("/sessions/{session_id}/events", response_model=List[EventOut])
async def get_events(session_id: int, limit: int = 50,
                     db: AsyncSession = Depends(get_db)):
    return await get_recent_events_async(db, session_id, limit)


@app.get("/sessions/{session_id}/regimes", response_model=List[RegimeOut])
async def get_regimes(session_id: int, limit: int = 200,
                      db: AsyncSession = Depends(get_db)):
    return await get_recent_regimes_async(db, session_id, limit)


@app.get("/sessions/{session_id}/strategy-stats", response_model=List[StrategyStatsOut])
async def strategy_stats(session_id: int, db: AsyncSession = Depends(get_db)):
    return await get_strategy_stats_async(db, session_id)


# ============================================================
# WEBSOCKET (temps réel)
# ============================================================

class ConnectionManager:
    """Gère les connexions WebSocket — chaque dashboard ouvert = une connexion."""
    def __init__(self):
        self.active: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, message: dict):
        """Envoie un message à tous les clients connectés."""
        dead = []
        for conn in self.active:
            try:
                await conn.send_json(message)
            except Exception:
                dead.append(conn)
        for conn in dead:
            self.disconnect(conn)


manager = ConnectionManager()


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(ws: WebSocket, session_id: int):
    """
    Stream live des updates pour une session.
    Le frontend se connecte ici, on push les updates de prix/trades en temps réel.
    Pour l'instant : on poll la DB toutes les 2s et on envoie les changements.
    Plus tard : le live agent peut directement push des messages ici.
    """
    await manager.connect(ws)
    last_trade_id = 0
    last_event_id = 0
    try:
        while True:
            # Poll des nouveaux trades/events
            async with AsyncSessionLocal() as db:
                # Nouveaux trades
                new_trades = await db.scalars(
                    select(Trade).where(
                        Trade.session_id == session_id,
                        Trade.id > last_trade_id,
                    ).order_by(Trade.id)
                )
                for t in new_trades:
                    await ws.send_json({
                        "type": "new_trade",
                        "data": TradeOut.model_validate(t).model_dump(mode="json"),
                    })
                    last_trade_id = t.id

                # Nouveaux events
                new_events = await db.scalars(
                    select(Event).where(
                        Event.session_id == session_id,
                        Event.id > last_event_id,
                    ).order_by(Event.id)
                )
                for e in new_events:
                    await ws.send_json({
                        "type": "new_event",
                        "data": EventOut.model_validate(e).model_dump(mode="json"),
                    })
                    last_event_id = e.id

                # Equity snapshot le plus récent
                last_eq = await db.scalar(
                    select(EquitySnapshot)
                    .where(EquitySnapshot.session_id == session_id)
                    .order_by(EquitySnapshot.timestamp.desc()).limit(1)
                )
                if last_eq:
                    await ws.send_json({
                        "type": "equity",
                        "data": EquityPointOut.model_validate(last_eq).model_dump(mode="json"),
                    })

            await asyncio.sleep(2)  # Poll toutes les 2s
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception as e:
        print(f"WS error: {e}")
        manager.disconnect(ws)


# ============================================================
# RUN
# ============================================================

def run():
    import uvicorn
    uvicorn.run("api.server:app", host=API.host, port=API.port, reload=False)


if __name__ == "__main__":
    run()
