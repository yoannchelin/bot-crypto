"""
portfolio.py
=============
Gère le portefeuille virtuel : positions ouvertes, capital disponible,
profit/perte, et l'historique de toutes les transactions.

Implémente aussi le risk management :
- Position sizing : combien investir par trade (en % du capital)
- Stop loss : sortie automatique en cas de perte
- Take profit : sortie automatique en cas de gain
"""

import pandas as pd
from datetime import datetime


class Position:
    """Représente une position ouverte sur une crypto."""

    def __init__(self, symbol, entry_price, quantity, strategy_name, timestamp):
        self.symbol = symbol
        self.entry_price = entry_price
        self.quantity = quantity
        self.strategy_name = strategy_name
        self.entry_time = timestamp
        # Stop loss à -3% et take profit à +6% par défaut (ratio risk/reward 1:2)
        self.stop_loss = entry_price * 0.97
        self.take_profit = entry_price * 1.06

    def current_value(self, current_price):
        return self.quantity * current_price

    def unrealized_pnl(self, current_price):
        """Profit/perte non réalisé en USD."""
        return (current_price - self.entry_price) * self.quantity

    def unrealized_pnl_pct(self, current_price):
        """Profit/perte non réalisé en pourcentage."""
        return (current_price - self.entry_price) / self.entry_price * 100


class Portfolio:
    """
    Gère le capital virtuel, les positions et l'historique.
    Toutes les transactions sont simulées — aucun argent réel n'est en jeu.
    """

    def __init__(self, initial_capital=10.0, fee_rate=0.001):
        # Capital de départ (10€ comme tu voulais — mais virtuel !)
        self.initial_capital = initial_capital
        self.cash = initial_capital
        # Frais Binance standard : 0.1% par trade
        self.fee_rate = fee_rate

        self.positions = {}  # { "BTC/USDT": Position, ... }
        self.trade_history = []  # Liste de tous les trades fermés
        self.equity_history = []  # Évolution du capital total dans le temps

    def total_equity(self, current_prices):
        """
        Capital total = cash + valeur des positions ouvertes.
        current_prices : dict { "BTC/USDT": prix, "ETH/USDT": prix, ... }
        """
        positions_value = sum(
            pos.current_value(current_prices.get(symbol, pos.entry_price))
            for symbol, pos in self.positions.items()
        )
        return self.cash + positions_value

    def position_size(self, current_prices, max_positions=4):
        """
        Calcule combien investir dans une nouvelle position.
        On divise le capital total disponible par le nombre max de positions.
        Ça garantit la diversification et limite le risque par trade.
        """
        equity = self.total_equity(current_prices)
        slots_used = len(self.positions)
        slots_left = max(1, max_positions - slots_used)
        # On utilise une fraction du cash, pas tout d'un coup
        return min(self.cash * 0.95, equity / max_positions) if slots_left > 0 else 0

    def open_position(self, symbol, price, strategy_name, current_prices, timestamp=None):
        """Ouvre une position d'achat."""
        if symbol in self.positions:
            return False  # Déjà une position ouverte sur cette crypto

        amount_usd = self.position_size(current_prices)
        if amount_usd < 1:  # Trop petit pour ouvrir une position
            return False

        # On déduit les frais
        fee = amount_usd * self.fee_rate
        quantity = (amount_usd - fee) / price

        if quantity * price > self.cash:
            return False

        self.cash -= (quantity * price + fee)
        self.positions[symbol] = Position(
            symbol, price, quantity, strategy_name,
            timestamp or datetime.now()
        )
        return True

    def close_position(self, symbol, price, reason="manual", timestamp=None):
        """Ferme une position et enregistre le résultat."""
        if symbol not in self.positions:
            return False

        pos = self.positions[symbol]
        proceeds = pos.quantity * price
        fee = proceeds * self.fee_rate
        net_proceeds = proceeds - fee

        pnl = net_proceeds - (pos.quantity * pos.entry_price)
        pnl_pct = (price / pos.entry_price - 1) * 100

        self.cash += net_proceeds

        # On garde une trace pour l'analyse de performance
        self.trade_history.append({
            'symbol': symbol,
            'strategy': pos.strategy_name,
            'entry_time': pos.entry_time,
            'exit_time': timestamp or datetime.now(),
            'entry_price': pos.entry_price,
            'exit_price': price,
            'quantity': pos.quantity,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'reason': reason,
        })
        del self.positions[symbol]
        return True

    def check_stops(self, current_prices, timestamp=None):
        """
        Vérifie si un stop loss ou take profit a été atteint.
        À appeler à chaque nouvelle bougie.
        """
        for symbol in list(self.positions.keys()):
            pos = self.positions[symbol]
            current_price = current_prices.get(symbol)
            if current_price is None:
                continue

            if current_price <= pos.stop_loss:
                self.close_position(symbol, current_price, "stop_loss", timestamp)
            elif current_price >= pos.take_profit:
                self.close_position(symbol, current_price, "take_profit", timestamp)

    def snapshot(self, current_prices, timestamp=None):
        """Enregistre un instantané du capital pour le suivi temporel."""
        self.equity_history.append({
            'timestamp': timestamp or datetime.now(),
            'equity': self.total_equity(current_prices),
            'cash': self.cash,
            'positions_count': len(self.positions),
        })
