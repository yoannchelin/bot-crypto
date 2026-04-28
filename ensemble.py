"""
ensemble.py
============
Le "cerveau" du système : combine les signaux de toutes les stratégies
+ du modèle ML, en pondérant selon leur performance récente.

C'est le composant qui transforme un système amateur en système pro :
au lieu de suivre aveuglément une stratégie, on fait voter un comité
d'experts et on pondère leur voix selon leur track record.
"""

import numpy as np
import pandas as pd
from collections import defaultdict


class AdaptiveEnsemble:
    """
    Système d'ensemble adaptatif :
    - Chaque stratégie + le ML donnent un signal pondéré par leur poids
    - Les poids évoluent selon la performance récente
    - Décision finale : agrégation pondérée
    """

    def __init__(self, strategies: list, ml_model=None, config=None):
        self.strategies = strategies
        self.ml_model = ml_model
        self.config = config

        # Poids initiaux : chaque source vaut 1.0
        self.weights = {s.name: 1.0 for s in strategies}
        if ml_model:
            self.weights['ML'] = 1.0

    def get_signal(self, features_df: pd.DataFrame, regime: str,
                   active_only: bool = True) -> dict:
        """
        Combine tous les signaux et retourne une décision finale.
        Format de retour :
        {
          'action': 'BUY'|'SELL'|'HOLD',
          'confidence': float [0..1],
          'votes': dict des votes individuels,
          'weighted_score': float (positif = bullish, négatif = bearish)
        }
        """
        votes = {}
        weighted_score = 0.0
        total_weight = 0.0

        # Vote des stratégies
        for strat in self.strategies:
            if strat.name not in self.weights:
                continue
            w = self.weights[strat.name]
            if active_only and w < self.config.strategy_min_weight:
                continue

            sig = strat.signal(features_df, regime)
            votes[strat.name] = sig

            if sig['action'] == 'BUY':
                weighted_score += w * sig['confidence']
            elif sig['action'] == 'SELL':
                weighted_score -= w * sig['confidence']
            total_weight += w

        # Vote du ML
        if self.ml_model and self.ml_model.is_trained:
            w = self.weights.get('ML', 1.0)
            if not active_only or w >= self.config.strategy_min_weight:
                ml_sig = self.ml_model.signal(features_df,
                                              min_confidence=self.config.ml_min_confidence)
                votes['ML'] = ml_sig
                if ml_sig['action'] == 'BUY':
                    weighted_score += w * ml_sig['confidence']
                elif ml_sig['action'] == 'SELL':
                    weighted_score -= w * ml_sig['confidence']
                total_weight += w

        if total_weight == 0:
            return {'action': 'HOLD', 'confidence': 0, 'votes': votes,
                    'weighted_score': 0}

        # Score normalisé entre -1 et 1
        normalized = weighted_score / total_weight

        # Décision : il faut un consensus suffisant
        if normalized > 0.3:
            return {'action': 'BUY', 'confidence': min(1.0, normalized),
                    'votes': votes, 'weighted_score': normalized}
        elif normalized < -0.3:
            return {'action': 'SELL', 'confidence': min(1.0, abs(normalized)),
                    'votes': votes, 'weighted_score': normalized}
        return {'action': 'HOLD', 'confidence': 0, 'votes': votes,
                'weighted_score': normalized}

    def update_weights(self, portfolio):
        """
        Méta-apprentissage : ajuste les poids selon la performance récente.
        Une stratégie qui gagne voit son poids augmenter, celle qui perd diminuer.

        Mécanisme : on regarde l'expectancy (gain moyen attendu par trade) sur
        les N derniers trades. Positive → +. Négative → -.
        """
        if len(portfolio.trade_history) < self.config.strategy_eval_window:
            return

        df = pd.DataFrame(portfolio.trade_history)
        recent = df.tail(self.config.strategy_eval_window * 3)

        for strat_name in self.weights.keys():
            strat_trades = recent[recent['strategy'] == strat_name]
            if len(strat_trades) < 5:
                continue

            # Score = expectancy normalisé
            avg_pnl_pct = strat_trades['pnl_pct'].mean()
            win_rate = (strat_trades['pnl'] > 0).sum() / len(strat_trades)

            # Combinaison gain moyen + win rate
            score = avg_pnl_pct * 0.6 + (win_rate - 0.5) * 100 * 0.4

            # Ajustement progressif (pas brutal)
            old_w = self.weights[strat_name]
            if score > 0.5:
                new_w = min(self.config.strategy_max_weight, old_w * 1.15)
            elif score < -0.5:
                new_w = max(self.config.strategy_min_weight, old_w * 0.85)
            else:
                new_w = old_w  # Zone neutre, on ne change pas

            self.weights[strat_name] = round(new_w, 3)

    def get_weights_summary(self) -> str:
        """Pour le logging."""
        return ", ".join(f"{k}={v:.2f}" for k, v in sorted(self.weights.items()))
