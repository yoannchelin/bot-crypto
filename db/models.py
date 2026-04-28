"""
db/models.py
=============
Schéma de la base de données. Représente toutes les entités du système :
- Sessions de trading (un run = une session)
- Trades (une transaction complète d'achat puis vente)
- Positions (une position ouverte à un instant donné)
- Equity snapshots (capital total dans le temps)
- Régimes de marché (historique des changements)
- Performance par stratégie
- Logs/événements importants
"""

from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, DateTime, Boolean, Text, ForeignKey, Index
)
from sqlalchemy.orm import relationship, declarative_base


Base = declarative_base()


class Session(Base):
    """
    Une session = une instance du bot lancée. Permet de comparer plusieurs runs
    avec différentes configs ou périodes. ID auto-incrémenté.
    """
    __tablename__ = "sessions"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)              # ex: "live_2025_q4"
    mode = Column(String(20), nullable=False)               # "live" ou "backtest"
    initial_capital = Column(Float, nullable=False)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    ended_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    config_json = Column(Text)                               # snapshot de la config

    trades = relationship("Trade", back_populates="session", cascade="all, delete-orphan")
    positions = relationship("Position", back_populates="session", cascade="all, delete-orphan")
    snapshots = relationship("EquitySnapshot", back_populates="session", cascade="all, delete-orphan")
    events = relationship("Event", back_populates="session", cascade="all, delete-orphan")


class Trade(Base):
    """
    Un trade complet : entrée + sortie. C'est ce qui finit dans l'historique.
    Une position fermée → un trade créé.
    """
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)

    symbol = Column(String(20), nullable=False, index=True)
    strategy = Column(String(50), nullable=False, index=True)
    regime = Column(String(50))                              # régime au moment de l'entrée

    entry_time = Column(DateTime, nullable=False, index=True)
    exit_time = Column(DateTime, nullable=False)
    hold_hours = Column(Float, nullable=False)

    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=False)
    quantity = Column(Float, nullable=False)
    notional = Column(Float, nullable=False)                 # taille en USDT

    pnl = Column(Float, nullable=False)                      # gain/perte en USDT
    pnl_pct = Column(Float, nullable=False)                  # gain/perte en %
    fees_paid = Column(Float, default=0.0)

    confidence = Column(Float)                               # confiance du signal d'entrée
    exit_reason = Column(String(30))                         # signal/stop_loss/take_profit/end

    session = relationship("Session", back_populates="trades")

    __table_args__ = (
        Index("idx_trade_session_time", "session_id", "exit_time"),
    )


class Position(Base):
    """
    Position OUVERTE à l'instant courant. Une position ouverte n'est pas encore
    un trade — c'est un trade en cours.
    Quand elle se ferme, on supprime la Position et on crée un Trade.
    """
    __tablename__ = "positions"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)

    symbol = Column(String(20), nullable=False, unique=True)  # une seule pos par symbole
    strategy = Column(String(50), nullable=False)
    regime = Column(String(50))

    entry_time = Column(DateTime, nullable=False)
    entry_price = Column(Float, nullable=False)
    quantity = Column(Float, nullable=False)
    notional = Column(Float, nullable=False)

    stop_loss = Column(Float, nullable=False)
    take_profit = Column(Float, nullable=False)
    confidence = Column(Float)
    notes = Column(Text)

    session = relationship("Session", back_populates="positions")


class EquitySnapshot(Base):
    """
    Snapshot du capital à un instant T. Utilisé pour tracer l'equity curve
    et calculer les métriques (drawdown, Sharpe, etc.).
    """
    __tablename__ = "equity_snapshots"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    equity = Column(Float, nullable=False)                   # capital total (cash + positions)
    cash = Column(Float, nullable=False)                     # cash dispo seul
    n_positions = Column(Integer, default=0)
    drawdown_pct = Column(Float, default=0.0)                # vs peak

    session = relationship("Session", back_populates="snapshots")


class Event(Base):
    """
    Journal d'événements importants : changements de régime, circuit breakers,
    erreurs, retrainings ML. Utile pour debugging et pour le dashboard.
    """
    __tablename__ = "events"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    event_type = Column(String(50), nullable=False)         # regime_change, circuit_break, ml_retrain, error
    severity = Column(String(20), default="info")           # info, warning, error
    symbol = Column(String(20))                              # peut être null pour events globaux
    message = Column(Text, nullable=False)
    details_json = Column(Text)                              # détails structurés

    session = relationship("Session", back_populates="events")


class StrategyWeight(Base):
    """
    Historique des poids de chaque stratégie au cours du temps.
    Permet de visualiser comment l'ensemble adaptatif évolue.
    """
    __tablename__ = "strategy_weights"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)
    symbol = Column(String(20), nullable=False)             # poids différents par crypto
    strategy = Column(String(50), nullable=False)
    weight = Column(Float, nullable=False)


class MarketRegime(Base):
    """
    Snapshot du régime détecté pour chaque symbole, à chaque cycle.
    Permet de visualiser la frise temporelle des régimes sur le dashboard.
    """
    __tablename__ = "market_regimes"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    regime = Column(String(50), nullable=False)
    price = Column(Float, nullable=False)
