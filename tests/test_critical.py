"""
tests/test_critical.py
=======================
Tests unitaires sur les composants critiques :
- Risk manager (Kelly, stops, circuit breakers)
- Portfolio (open/close, slippage, frais)
- DB (persistance des trades)

Lancer : pytest tests/ -v
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from datetime import datetime
import tempfile
from pathlib import Path

from config import TRADING
from risk import RiskManager
from portfolio import Portfolio


# ============================================================
# RISK MANAGER
# ============================================================

class TestRiskManager:
    def setup_method(self):
        self.config = TRADING
        self.risk = RiskManager(self.config)

    def test_kelly_basic(self):
        """Kelly sur edge typique."""
        # 60% de winrate avec ratio 2:1 → Kelly = (0.6 × 2 - 0.4) / 2 = 0.4
        # Fraction 0.25 → 10% du capital
        size = self.risk.kelly_position_size(
            win_prob=0.6, win_loss_ratio=2.0, available_capital=100
        )
        # 0.4 × 0.25 × 100 = 10
        assert 9 < size < 11

    def test_kelly_zero_edge(self):
        """Pas d'edge → pas de position."""
        size = self.risk.kelly_position_size(0.5, 1.0, 100)
        assert size == 0

    def test_kelly_negative_edge(self):
        """Edge négatif → 0 (Kelly capé à 0)."""
        size = self.risk.kelly_position_size(0.3, 1.0, 100)
        assert size == 0

    def test_kelly_capped(self):
        """Kelly ne doit jamais dépasser max_position_pct."""
        # Edge énorme : 90% winrate, ratio 5:1
        size = self.risk.kelly_position_size(0.9, 5.0, 100)
        max_allowed = 100 * self.config.max_position_pct
        assert size <= max_allowed

    def test_atr_stops_long(self):
        """Stop et target sur position long."""
        stop, target = self.risk.compute_stops(
            entry_price=100, atr_value=2.0, direction='long'
        )
        # Stop = 100 - 2.5*2 = 95
        # Target = 100 + 5.0*2 = 110
        assert stop == pytest.approx(95.0, rel=0.01)
        assert target == pytest.approx(110.0, rel=0.01)

    def test_circuit_breaker_drawdown(self):
        """Drawdown > 20% → circuit break."""
        # peak à 100, on descend à 79 → -21%
        self.risk.peak_equity = 100
        self.risk.update_circuit_breakers(79)
        assert self.risk.is_circuit_broken
        assert "drawdown" in self.risk.circuit_break_reason.lower()

    def test_circuit_breaker_daily_loss(self):
        """Daily loss > 5% → circuit break."""
        self.risk.daily_start_equity = 100
        self.risk.peak_equity = 100
        self.risk.update_circuit_breakers(94)  # -6%
        assert self.risk.is_circuit_broken
        assert "daily" in self.risk.circuit_break_reason.lower()

    def test_position_blocked_when_circuit_broken(self):
        """Aucune nouvelle position si circuit cassé."""
        self.risk.is_circuit_broken = True
        self.risk.circuit_break_reason = "test"
        ok, reason = self.risk.can_open_position("BTC/USDT", {}, None)
        assert not ok
        assert "Circuit" in reason

    def test_max_positions(self):
        """Pas plus de N positions ouvertes."""
        # Simule 4 positions ouvertes
        positions = {f"sym{i}": None for i in range(self.config.max_positions)}
        ok, reason = self.risk.can_open_position("BTC/USDT", positions, None)
        assert not ok

    def test_no_duplicate_position(self):
        """Pas de double position sur le même symbole."""
        positions = {"BTC/USDT": None}
        ok, reason = self.risk.can_open_position("BTC/USDT", positions, None)
        assert not ok


# ============================================================
# PORTFOLIO
# ============================================================

class TestPortfolio:
    def setup_method(self):
        self.pf = Portfolio(initial_capital=100, fee_rate=0.001, slippage_rate=0.0005)

    def test_open_basic(self):
        """Ouverture position simple."""
        ok = self.pf.open_position(
            "BTC/USDT", 50000, 25, "test", 49000, 52000,
            timestamp=datetime.utcnow()
        )
        assert ok
        assert "BTC/USDT" in self.pf.positions
        assert self.pf.cash < 100

    def test_slippage_applied_on_open(self):
        """Slippage fait monter le prix d'achat effectif."""
        self.pf.open_position(
            "BTC/USDT", 100, 50, "test", 95, 110,
            timestamp=datetime.utcnow()
        )
        pos = self.pf.positions["BTC/USDT"]
        # Prix d'entrée = 100 × (1 + 0.0005) = 100.05
        assert pos.entry_price > 100

    def test_close_with_profit(self):
        """Fermeture profitable."""
        self.pf.open_position(
            "BTC/USDT", 100, 50, "test", 95, 110,
            timestamp=datetime.utcnow()
        )
        trade = self.pf.close_position("BTC/USDT", 110, "take_profit")
        assert trade is not None
        assert trade['pnl'] > 0
        assert trade['pnl_pct'] > 0
        assert "BTC/USDT" not in self.pf.positions

    def test_fees_reduce_pnl(self):
        """Les frais doivent réduire le PnL."""
        self.pf.open_position(
            "BTC/USDT", 100, 50, "test", 95, 110,
            timestamp=datetime.utcnow()
        )
        # Sortie au même prix → on devrait perdre les frais (entrée + sortie)
        trade = self.pf.close_position("BTC/USDT", 100, "manual")
        assert trade['pnl'] < 0  # Perte due aux frais + slippage

    def test_check_stops_triggers_stop_loss(self):
        """Stop loss déclenché auto."""
        self.pf.open_position(
            "BTC/USDT", 100, 50, "test", 95, 110,
            timestamp=datetime.utcnow()
        )
        closed = self.pf.check_stops({"BTC/USDT": 94})  # Sous le stop
        assert len(closed) == 1
        assert closed[0]['reason'] == 'stop_loss'

    def test_check_stops_triggers_take_profit(self):
        """Take profit déclenché auto."""
        self.pf.open_position(
            "BTC/USDT", 100, 50, "test", 95, 110,
            timestamp=datetime.utcnow()
        )
        closed = self.pf.check_stops({"BTC/USDT": 111})  # Au-dessus du target
        assert len(closed) == 1
        assert closed[0]['reason'] == 'take_profit'

    def test_total_equity_with_open_position(self):
        """Equity = cash + valeur des positions."""
        self.pf.open_position(
            "BTC/USDT", 100, 50, "test", 95, 110,
            timestamp=datetime.utcnow()
        )
        # Prix = 110 → position vaut plus
        equity = self.pf.total_equity({"BTC/USDT": 110})
        assert equity > 100  # Plus que capital initial (avant frais)


# ============================================================
# DB INTEGRATION
# ============================================================

class TestDatabase:
    """Tests d'intégration sur la DB. Utilise une DB temporaire."""

    @pytest.fixture(autouse=True)
    def setup_db(self, tmp_path, monkeypatch):
        """Setup une DB temporaire pour chaque test."""
        db_file = tmp_path / "test.db"
        monkeypatch.setattr(
            "config.STORAGE.database_url_sync",
            f"sqlite:///{db_file}"
        )
        # Recharge les modules pour prendre en compte la nouvelle DB
        from db import database
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        database.sync_engine = create_engine(f"sqlite:///{db_file}")
        database.SyncSessionLocal = sessionmaker(bind=database.sync_engine)
        from db.models import Base
        Base.metadata.create_all(database.sync_engine)
        yield

    def test_create_session(self):
        from db.repository import create_session_sync
        from db import get_sync_session
        with get_sync_session() as db:
            sess = create_session_sync(db, "test", "live", 10.0, {})
            assert sess.id is not None
            assert sess.is_active

    def test_persist_trade_via_portfolio(self):
        from db.repository import create_session_sync
        from db.persistent_portfolio import PersistentPortfolio
        from db import get_sync_session
        from db.models import Trade

        with get_sync_session() as db:
            sess = create_session_sync(db, "test", "live", 100.0, {})
            session_id = sess.id

        pf = PersistentPortfolio(100.0, session_id)
        pf.open_position("BTC/USDT", 100, 50, "test", 95, 110, timestamp=datetime.utcnow())
        pf.close_position("BTC/USDT", 105, "manual")

        # Vérifie en DB
        with get_sync_session() as db:
            trades = db.query(Trade).filter_by(session_id=session_id).all()
            assert len(trades) == 1
            assert trades[0].symbol == "BTC/USDT"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
