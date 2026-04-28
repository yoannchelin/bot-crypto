"""
db/persistent_portfolio.py
===========================
Wrapper du Portfolio existant qui persiste TOUT en base de données.

Pourquoi un wrapper ?
- Le code existant (backtest.py, etc.) utilise Portfolio
- On ne veut pas tout réécrire
- On hérite de Portfolio et on override les méthodes pour ajouter la persistance

Pattern : Decorator + Observer.
"""

from datetime import datetime
from portfolio import Portfolio, Position
from db.database import get_sync_session
from db.repository import (
    add_trade_sync, upsert_position_sync, remove_position_sync,
    add_equity_snapshot_sync, add_event_sync, add_regime_sync, add_weights_sync,
)


class PersistentPortfolio(Portfolio):
    """
    Portfolio qui sauvegarde chaque action dans la base.

    Usage :
        portfolio = PersistentPortfolio(initial_capital=10, session_id=1)
        portfolio.open_position(...)  # → INSERT en DB automatique
    """

    def __init__(self, initial_capital: float, session_id: int,
                 fee_rate: float = 0.001, slippage_rate: float = 0.0005):
        super().__init__(initial_capital, fee_rate, slippage_rate)
        self.session_id = session_id
        self.peak_equity = initial_capital  # Pour calcul du drawdown

    def open_position(self, symbol, price, size_usd, strategy,
                      stop, target, confidence=0.5, timestamp=None,
                      notes=""):
        """Ouvre une position et persiste."""
        ok = super().open_position(symbol, price, size_usd, strategy,
                                   stop, target, confidence, timestamp, notes)
        if ok:
            pos = self.positions[symbol]
            with get_sync_session() as db:
                # Extrait le régime depuis les notes si présent (format "regime=...")
                regime = None
                if 'regime=' in (notes or ''):
                    regime = notes.split('regime=')[1].split()[0]

                upsert_position_sync(db, self.session_id, {
                    'symbol': symbol,
                    'strategy': strategy,
                    'regime': regime,
                    'entry_time': pos.entry_time,
                    'entry_price': pos.entry_price,
                    'quantity': pos.quantity,
                    'notional': pos.quantity * pos.entry_price,
                    'stop_loss': stop,
                    'take_profit': target,
                    'confidence': confidence,
                    'notes': notes,
                })
                add_event_sync(
                    db, self.session_id, "trade_open",
                    f"BUY {symbol} @ {price:.4f} ({strategy})",
                    severity="info",
                    symbol=symbol,
                    details={
                        'strategy': strategy,
                        'price': price,
                        'size_usd': size_usd,
                        'confidence': confidence,
                    },
                )
        return ok

    def close_position(self, symbol, price, reason="manual", timestamp=None):
        """Ferme une position et persiste."""
        trade = super().close_position(symbol, price, reason, timestamp)
        if trade:
            with get_sync_session() as db:
                add_trade_sync(db, self.session_id, trade)
                remove_position_sync(db, self.session_id, symbol)
                pnl_emoji = "✅" if trade['pnl'] > 0 else "❌"
                add_event_sync(
                    db, self.session_id, "trade_close",
                    f"{pnl_emoji} SELL {symbol} @ {price:.4f} "
                    f"({reason}) PnL={trade['pnl_pct']:+.2f}%",
                    severity="info" if trade['pnl'] > 0 else "warning",
                    symbol=symbol,
                    details=trade,
                )
        return trade

    def snapshot(self, prices, timestamp=None):
        """Snapshot du capital + persistance."""
        super().snapshot(prices, timestamp)

        # Calcul du drawdown
        equity = self.total_equity(prices)
        if equity > self.peak_equity:
            self.peak_equity = equity
        drawdown = (equity - self.peak_equity) / self.peak_equity * 100

        with get_sync_session() as db:
            add_equity_snapshot_sync(
                db, self.session_id,
                equity=equity,
                cash=self.cash,
                n_positions=len(self.positions),
                drawdown_pct=drawdown,
            )

    def log_event(self, event_type: str, message: str,
                  severity: str = "info", symbol: str = None,
                  details: dict = None):
        """Helper pour logger un événement custom (régime change, circuit breaker, etc.)."""
        with get_sync_session() as db:
            add_event_sync(
                db, self.session_id, event_type, message,
                severity=severity, symbol=symbol, details=details,
            )

    def log_regime(self, symbol: str, regime: str, price: float):
        """Snapshot du régime actuel."""
        with get_sync_session() as db:
            add_regime_sync(db, self.session_id, symbol, regime, price)

    def log_weights(self, symbol: str, weights: dict):
        """Snapshot des poids des stratégies."""
        with get_sync_session() as db:
            add_weights_sync(db, self.session_id, symbol, weights)
