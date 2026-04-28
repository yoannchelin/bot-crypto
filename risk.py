"""
risk.py
========
Risk management de niveau institutionnel.

Composants :
1. Position sizing basé sur Kelly criterion fractionné
2. Stops adaptatifs basés sur ATR (volatilité)
3. Limites de corrélation entre positions
4. Circuit breakers (arrêt automatique en cas de drawdown)
5. Limites de risque par position et par jour
"""

import numpy as np
import pandas as pd
from datetime import datetime, timedelta


class RiskManager:
    """
    Gère TOUS les aspects du risque. Un trader pro suit ces règles
    aveuglément, même quand il "sent" qu'il a raison de les ignorer.
    Discipline > intuition.
    """

    def __init__(self, config):
        self.config = config
        self.peak_equity = config.initial_capital
        self.daily_start_equity = config.initial_capital
        self.daily_start_time = datetime.now()
        self.is_circuit_broken = False
        self.circuit_break_reason = None

    # ============================================================
    # POSITION SIZING (KELLY FRACTIONNÉ)
    # ============================================================

    def kelly_position_size(self, win_prob: float, win_loss_ratio: float,
                            available_capital: float) -> float:
        """
        Formule de Kelly :
            f* = (p × b - q) / b
            où p = proba de gain, q = 1-p, b = ratio win/loss
        
        Ensuite on multiplie par kelly_fraction (typiquement 0.25)
        pour "Kelly fractionné" — moins agressif, moins volatile.
        """
        if win_loss_ratio <= 0 or win_prob <= 0:
            return 0
        kelly = (win_prob * win_loss_ratio - (1 - win_prob)) / win_loss_ratio
        kelly = max(0, min(1, kelly))
        fractional = kelly * self.config.kelly_fraction
        # Cap absolu pour éviter les positions trop grosses
        fractional = min(fractional, self.config.max_position_pct)
        return available_capital * fractional

    def base_position_size(self, available_capital: float, n_open_positions: int) -> float:
        """
        Sizing simple : capital divisé équitablement par les slots.
        Utilisé quand on n'a pas encore d'historique pour calculer Kelly.
        """
        slots_left = max(1, self.config.max_positions - n_open_positions)
        size = available_capital / slots_left
        return min(size, available_capital * self.config.max_position_pct)

    # ============================================================
    # STOPS ADAPTATIFS
    # ============================================================

    def compute_stops(self, entry_price: float, atr_value: float,
                      direction: str = 'long') -> tuple:
        """
        Calcule stop loss et take profit adaptés à la volatilité actuelle.
        Avantage vs stops en % fixe : on s'adapte aux conditions de marché.
        Marché calme → stops serrés. Marché volatile → stops larges.
        """
        if direction == 'long':
            stop = entry_price - self.config.atr_stop_multiplier * atr_value
            target = entry_price + self.config.atr_target_multiplier * atr_value
        else:
            stop = entry_price + self.config.atr_stop_multiplier * atr_value
            target = entry_price - self.config.atr_target_multiplier * atr_value
        return stop, target

    # ============================================================
    # CORRÉLATION
    # ============================================================

    def can_open_position(self, symbol: str, open_positions: dict,
                          correlation_matrix: pd.DataFrame = None) -> tuple:
        """
        Vérifie si on peut ouvrir une nouvelle position :
        - Pas trop de positions ouvertes
        - Pas de position déjà sur ce symbole
        - Pas trop corrélé avec positions existantes
        - Pas de circuit breaker actif
        """
        if self.is_circuit_broken:
            return False, f"Circuit breaker: {self.circuit_break_reason}"

        if symbol in open_positions:
            return False, "Already in position"

        if len(open_positions) >= self.config.max_positions:
            return False, "Max positions reached"

        # Vérification de corrélation
        if correlation_matrix is not None and len(open_positions) > 0:
            for open_sym in open_positions.keys():
                if symbol in correlation_matrix.index and open_sym in correlation_matrix.index:
                    corr = abs(correlation_matrix.loc[symbol, open_sym])
                    if corr > self.config.max_correlation:
                        return False, f"Too correlated with {open_sym} ({corr:.2f})"

        return True, "OK"

    # ============================================================
    # CIRCUIT BREAKERS
    # ============================================================

    def update_circuit_breakers(self, current_equity: float, current_time: datetime = None):
        """
        Vérifie les conditions d'arrêt automatique du bot.
        À appeler à chaque snapshot de capital.
        """
        if current_time is None:
            current_time = datetime.now()

        # Reset journalier
        if current_time - self.daily_start_time > timedelta(hours=24):
            self.daily_start_equity = current_equity
            self.daily_start_time = current_time

        # Update peak
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity

        # Drawdown global vs peak
        drawdown = (current_equity - self.peak_equity) / self.peak_equity * 100
        if drawdown <= -self.config.max_drawdown_pct:
            self.is_circuit_broken = True
            self.circuit_break_reason = f"Max drawdown: {drawdown:.1f}%"
            return

        # Drawdown journalier
        daily_return = (current_equity - self.daily_start_equity) / self.daily_start_equity * 100
        if daily_return <= -self.config.max_daily_loss_pct:
            self.is_circuit_broken = True
            self.circuit_break_reason = f"Daily loss: {daily_return:.1f}%"
            return

    def reset_circuit_breaker(self):
        """Manuel — l'utilisateur doit explicitement réactiver le bot."""
        self.is_circuit_broken = False
        self.circuit_break_reason = None
        self.daily_start_equity = self.peak_equity

    # ============================================================
    # MATRICE DE CORRÉLATION
    # ============================================================

    @staticmethod
    def compute_correlation_matrix(data_dict: dict, window: int = 50) -> pd.DataFrame:
        """
        Calcule la corrélation entre les rendements de chaque paire.
        Sert à éviter d'avoir 4 positions sur des cryptos qui bougent ensemble
        (par exemple BTC, ETH, SOL → en bear market elles tombent toutes).
        """
        returns = {}
        for symbol, df in data_dict.items():
            if len(df) >= window:
                returns[symbol] = df['close'].pct_change().tail(window)
        if len(returns) < 2:
            return None
        returns_df = pd.DataFrame(returns).dropna()
        return returns_df.corr()
