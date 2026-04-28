"""
api/schemas.py
===============
Schémas Pydantic pour valider et sérialiser les réponses de l'API.
Pydantic = type-safety + génération auto de la doc OpenAPI/Swagger.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict


class TradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    strategy: str
    regime: Optional[str] = None
    entry_time: datetime
    exit_time: datetime
    hold_hours: float
    entry_price: float
    exit_price: float
    quantity: float
    notional: float
    pnl: float
    pnl_pct: float
    confidence: Optional[float] = None
    exit_reason: Optional[str] = None


class PositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    strategy: str
    regime: Optional[str] = None
    entry_time: datetime
    entry_price: float
    quantity: float
    notional: float
    stop_loss: float
    take_profit: float
    confidence: Optional[float] = None


class EquityPointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timestamp: datetime
    equity: float
    cash: float
    n_positions: int
    drawdown_pct: float


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime
    event_type: str
    severity: str
    symbol: Optional[str] = None
    message: str


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    mode: str
    initial_capital: float
    started_at: datetime
    ended_at: Optional[datetime] = None
    is_active: bool


class StrategyStatsOut(BaseModel):
    strategy: str
    n_trades: int
    total_pnl: float
    avg_pnl_pct: float
    win_rate: float


class SessionSummaryOut(BaseModel):
    """Résumé global d'une session — utilisé pour la home du dashboard."""
    session: SessionOut
    current_equity: float
    total_return_pct: float
    n_trades: int
    n_open_positions: int
    win_rate_pct: float
    sharpe_ratio: Optional[float] = None
    max_drawdown_pct: float
    is_circuit_broken: bool = False


class RegimeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timestamp: datetime
    symbol: str
    regime: str
    price: float


class HealthOut(BaseModel):
    status: str
    timestamp: datetime
    db_connected: bool
    active_sessions: int
