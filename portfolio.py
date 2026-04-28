"""
portfolio.py
=============
Gère le portefeuille virtuel avec tracking précis :
- Positions ouvertes avec leur stop/target adaptatifs
- Historique des trades
- Attribution de performance par stratégie
- Equity curve pour calculs de drawdown
"""

import pandas as pd
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Position:
    symbol: str
    entry_price: float
    quantity: float
    strategy_name: str
    entry_time: datetime
    stop_loss: float
    take_profit: float
    confidence: float = 0.5
    notes: str = ""

    def current_value(self, price: float) -> float:
        return self.quantity * price

    def pnl(self, price: float) -> float:
        return (price - self.entry_price) * self.quantity

    def pnl_pct(self, price: float) -> float:
        return (price / self.entry_price - 1) * 100


class Portfolio:
    """Portfolio virtuel avec tracking institutionnel."""

    def __init__(self, initial_capital: float, fee_rate: float = 0.001,
                 slippage_rate: float = 0.0005):
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.fee_rate = fee_rate
        self.slippage_rate = slippage_rate

        self.positions: dict = {}
        self.trade_history: list = []
        self.equity_history: list = []

    def total_equity(self, prices: dict) -> float:
        positions_value = sum(
            pos.current_value(prices.get(sym, pos.entry_price))
            for sym, pos in self.positions.items()
        )
        return self.cash + positions_value

    def open_position(self, symbol: str, price: float, size_usd: float,
                      strategy: str, stop: float, target: float,
                      confidence: float = 0.5, timestamp=None,
                      notes: str = "") -> bool:
        """Ouvre une position. size_usd = montant à investir."""
        if size_usd < 1 or size_usd > self.cash:
            return False

        # Slippage défavorable simulé (le prix réel à l'achat est légèrement plus haut)
        effective_price = price * (1 + self.slippage_rate)
        fee = size_usd * self.fee_rate
        quantity = (size_usd - fee) / effective_price

        if quantity * effective_price + fee > self.cash:
            return False

        self.cash -= (quantity * effective_price + fee)
        self.positions[symbol] = Position(
            symbol=symbol,
            entry_price=effective_price,
            quantity=quantity,
            strategy_name=strategy,
            entry_time=timestamp or datetime.now(),
            stop_loss=stop,
            take_profit=target,
            confidence=confidence,
            notes=notes,
        )
        return True

    def close_position(self, symbol: str, price: float, reason: str = "manual",
                       timestamp=None) -> Optional[dict]:
        if symbol not in self.positions:
            return None

        pos = self.positions[symbol]
        # Slippage défavorable à la vente
        effective_price = price * (1 - self.slippage_rate)
        proceeds = pos.quantity * effective_price
        fee = proceeds * self.fee_rate
        net = proceeds - fee

        pnl = net - (pos.quantity * pos.entry_price)
        pnl_pct = (effective_price / pos.entry_price - 1) * 100
        hold_time = (timestamp or datetime.now()) - pos.entry_time

        self.cash += net

        trade = {
            'symbol': symbol,
            'strategy': pos.strategy_name,
            'entry_time': pos.entry_time,
            'exit_time': timestamp or datetime.now(),
            'hold_hours': hold_time.total_seconds() / 3600,
            'entry_price': pos.entry_price,
            'exit_price': effective_price,
            'quantity': pos.quantity,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'reason': reason,
            'confidence': pos.confidence,
        }
        self.trade_history.append(trade)
        del self.positions[symbol]
        return trade

    def check_stops(self, prices: dict, timestamp=None) -> list:
        """Vérifie les stops/targets et ferme automatiquement si touchés."""
        closed = []
        for sym in list(self.positions.keys()):
            pos = self.positions[sym]
            price = prices.get(sym)
            if price is None:
                continue

            if price <= pos.stop_loss:
                trade = self.close_position(sym, price, "stop_loss", timestamp)
                if trade: closed.append(trade)
            elif price >= pos.take_profit:
                trade = self.close_position(sym, price, "take_profit", timestamp)
                if trade: closed.append(trade)
        return closed

    def snapshot(self, prices: dict, timestamp=None):
        equity = self.total_equity(prices)
        self.equity_history.append({
            'timestamp': timestamp or datetime.now(),
            'equity': equity,
            'cash': self.cash,
            'n_positions': len(self.positions),
        })

    # ============================================================
    # ATTRIBUTION DE PERFORMANCE
    # ============================================================

    def strategy_stats(self) -> pd.DataFrame:
        """Statistiques par stratégie : edge, win rate, expectancy."""
        if not self.trade_history:
            return pd.DataFrame()

        df = pd.DataFrame(self.trade_history)
        stats = df.groupby('strategy').agg(
            n_trades=('pnl', 'count'),
            total_pnl=('pnl', 'sum'),
            avg_pnl=('pnl', 'mean'),
            win_rate=('pnl', lambda x: (x > 0).sum() / len(x) * 100),
            avg_win=('pnl', lambda x: x[x > 0].mean() if (x > 0).any() else 0),
            avg_loss=('pnl', lambda x: x[x <= 0].mean() if (x <= 0).any() else 0),
            avg_hold_hours=('hold_hours', 'mean'),
        ).round(4)
        # Expectancy = (win_rate × avg_win) + (loss_rate × avg_loss)
        stats['expectancy'] = (
            stats['win_rate']/100 * stats['avg_win'] +
            (1 - stats['win_rate']/100) * stats['avg_loss']
        ).round(4)
        return stats

    def kelly_inputs(self, strategy: str, min_trades: int = 10) -> tuple:
        """Calcule (win_prob, win_loss_ratio) pour une stratégie."""
        if not self.trade_history:
            return None, None
        trades = [t for t in self.trade_history if t['strategy'] == strategy]
        if len(trades) < min_trades:
            return None, None

        wins = [t['pnl_pct'] for t in trades if t['pnl'] > 0]
        losses = [t['pnl_pct'] for t in trades if t['pnl'] <= 0]
        if not wins or not losses:
            return None, None

        win_prob = len(wins) / len(trades)
        avg_win = sum(wins) / len(wins)
        avg_loss = abs(sum(losses) / len(losses))
        wlr = avg_win / avg_loss if avg_loss > 0 else 1.0
        return win_prob, wlr
