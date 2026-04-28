"""
db/repository.py
=================
Couche d'accès aux données. Fonctions de haut niveau pour CRUD.

Le code métier (live agent, backtest) ne touche JAMAIS à SQLAlchemy directement.
Il appelle ces fonctions, qui s'occupent de la persistance.

Avantage : si on change de DB ou d'ORM, on ne modifie qu'ici.
"""

import json
from datetime import datetime, timedelta
from typing import Optional, List
from sqlalchemy import select, func, and_, desc
from sqlalchemy.orm import Session as SyncSession
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    Session, Trade, Position, EquitySnapshot,
    Event, StrategyWeight, MarketRegime
)


# ============================================================
# SESSION MANAGEMENT
# ============================================================

def create_session_sync(db: SyncSession, name: str, mode: str,
                        initial_capital: float, config_dict: dict) -> Session:
    """Crée une nouvelle session de trading."""
    sess = Session(
        name=name,
        mode=mode,
        initial_capital=initial_capital,
        config_json=json.dumps(config_dict, default=str),
    )
    db.add(sess)
    db.flush()
    db.refresh(sess)
    return sess


def end_session_sync(db: SyncSession, session_id: int):
    """Marque une session comme terminée."""
    sess = db.get(Session, session_id)
    if sess:
        sess.ended_at = datetime.utcnow()
        sess.is_active = False


def get_active_session_sync(db: SyncSession, mode: str = "live") -> Optional[Session]:
    """Récupère la session active en cours (s'il y en a)."""
    stmt = select(Session).where(
        and_(Session.is_active == True, Session.mode == mode)
    ).order_by(desc(Session.started_at)).limit(1)
    return db.scalar(stmt)


# ============================================================
# TRADES
# ============================================================

def add_trade_sync(db: SyncSession, session_id: int, trade_dict: dict) -> Trade:
    """Enregistre un trade fermé."""
    trade = Trade(
        session_id=session_id,
        symbol=trade_dict['symbol'],
        strategy=trade_dict['strategy'],
        regime=trade_dict.get('regime'),
        entry_time=trade_dict['entry_time'],
        exit_time=trade_dict['exit_time'],
        hold_hours=trade_dict.get('hold_hours', 0),
        entry_price=trade_dict['entry_price'],
        exit_price=trade_dict['exit_price'],
        quantity=trade_dict['quantity'],
        notional=trade_dict['quantity'] * trade_dict['entry_price'],
        pnl=trade_dict['pnl'],
        pnl_pct=trade_dict['pnl_pct'],
        fees_paid=trade_dict.get('fees_paid', 0),
        confidence=trade_dict.get('confidence'),
        exit_reason=trade_dict.get('reason', 'signal'),
    )
    db.add(trade)
    return trade


# ============================================================
# POSITIONS
# ============================================================

def upsert_position_sync(db: SyncSession, session_id: int, pos_dict: dict):
    """Crée ou met à jour une position ouverte."""
    existing = db.scalar(
        select(Position).where(
            and_(Position.session_id == session_id,
                 Position.symbol == pos_dict['symbol'])
        )
    )
    if existing:
        for k, v in pos_dict.items():
            setattr(existing, k, v)
    else:
        pos = Position(session_id=session_id, **pos_dict)
        db.add(pos)


def remove_position_sync(db: SyncSession, session_id: int, symbol: str):
    """Supprime une position fermée."""
    pos = db.scalar(
        select(Position).where(
            and_(Position.session_id == session_id, Position.symbol == symbol)
        )
    )
    if pos:
        db.delete(pos)


# ============================================================
# EQUITY
# ============================================================

def add_equity_snapshot_sync(db: SyncSession, session_id: int,
                             equity: float, cash: float,
                             n_positions: int, drawdown_pct: float = 0.0):
    """Enregistre un snapshot du capital."""
    snap = EquitySnapshot(
        session_id=session_id,
        timestamp=datetime.utcnow(),
        equity=equity,
        cash=cash,
        n_positions=n_positions,
        drawdown_pct=drawdown_pct,
    )
    db.add(snap)


# ============================================================
# EVENTS
# ============================================================

def add_event_sync(db: SyncSession, session_id: int, event_type: str,
                   message: str, severity: str = "info",
                   symbol: str = None, details: dict = None):
    """Logue un événement."""
    ev = Event(
        session_id=session_id,
        event_type=event_type,
        severity=severity,
        symbol=symbol,
        message=message,
        details_json=json.dumps(details, default=str) if details else None,
    )
    db.add(ev)


# ============================================================
# REGIMES + WEIGHTS
# ============================================================

def add_regime_sync(db: SyncSession, session_id: int, symbol: str,
                    regime: str, price: float):
    """Snapshot du régime de marché à un instant T."""
    rg = MarketRegime(
        session_id=session_id,
        symbol=symbol,
        regime=regime,
        price=price,
    )
    db.add(rg)


def add_weights_sync(db: SyncSession, session_id: int,
                     symbol: str, weights: dict):
    """Snapshot des poids des stratégies."""
    for strat_name, weight in weights.items():
        w = StrategyWeight(
            session_id=session_id,
            symbol=symbol,
            strategy=strat_name,
            weight=weight,
        )
        db.add(w)


# ============================================================
# QUERIES (lecture pour l'API)
# ============================================================

async def get_session_async(db: AsyncSession, session_id: int) -> Optional[Session]:
    return await db.get(Session, session_id)


async def get_active_session_async(db: AsyncSession, mode: str = "live") -> Optional[Session]:
    stmt = select(Session).where(
        and_(Session.is_active == True, Session.mode == mode)
    ).order_by(desc(Session.started_at)).limit(1)
    return await db.scalar(stmt)


async def list_sessions_async(db: AsyncSession, limit: int = 20) -> List[Session]:
    stmt = select(Session).order_by(desc(Session.started_at)).limit(limit)
    result = await db.scalars(stmt)
    return list(result)


async def get_trades_async(db: AsyncSession, session_id: int,
                            limit: int = 100) -> List[Trade]:
    stmt = select(Trade).where(Trade.session_id == session_id) \
        .order_by(desc(Trade.exit_time)).limit(limit)
    result = await db.scalars(stmt)
    return list(result)


async def get_open_positions_async(db: AsyncSession,
                                    session_id: int) -> List[Position]:
    stmt = select(Position).where(Position.session_id == session_id)
    result = await db.scalars(stmt)
    return list(result)


async def get_equity_curve_async(db: AsyncSession, session_id: int,
                                  limit: int = 1000) -> List[EquitySnapshot]:
    stmt = select(EquitySnapshot).where(EquitySnapshot.session_id == session_id) \
        .order_by(EquitySnapshot.timestamp).limit(limit)
    result = await db.scalars(stmt)
    return list(result)


async def get_recent_events_async(db: AsyncSession, session_id: int,
                                    limit: int = 50) -> List[Event]:
    stmt = select(Event).where(Event.session_id == session_id) \
        .order_by(desc(Event.timestamp)).limit(limit)
    result = await db.scalars(stmt)
    return list(result)


async def get_recent_regimes_async(db: AsyncSession, session_id: int,
                                    limit: int = 200) -> List[MarketRegime]:
    """Régimes récents pour chaque symbole."""
    stmt = select(MarketRegime).where(MarketRegime.session_id == session_id) \
        .order_by(desc(MarketRegime.timestamp)).limit(limit)
    result = await db.scalars(stmt)
    return list(result)


async def get_strategy_stats_async(db: AsyncSession, session_id: int) -> List[dict]:
    """Stats agrégées par stratégie."""
    from sqlalchemy import case as sql_case
    stmt = select(
        Trade.strategy,
        func.count(Trade.id).label('n_trades'),
        func.sum(Trade.pnl).label('total_pnl'),
        func.avg(Trade.pnl_pct).label('avg_pnl_pct'),
        func.sum(sql_case((Trade.pnl > 0, 1), else_=0)).label('wins'),
    ).where(Trade.session_id == session_id).group_by(Trade.strategy)

    result = await db.execute(stmt)
    rows = result.all()
    return [
        {
            'strategy': r.strategy,
            'n_trades': r.n_trades,
            'total_pnl': float(r.total_pnl or 0),
            'avg_pnl_pct': float(r.avg_pnl_pct or 0),
            'win_rate': (r.wins / r.n_trades * 100) if r.n_trades else 0,
        }
        for r in rows
    ]
