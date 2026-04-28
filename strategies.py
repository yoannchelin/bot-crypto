"""
strategies.py
==============
Stratégies de trading SPÉCIALISÉES par régime de marché.

Principe clé : aucune stratégie ne marche dans tous les régimes.
- Momentum/trend-following marche en régime trending
- Mean-reversion marche en régime ranging
- Une stratégie utilisée hors de son régime perd de l'argent

Donc on associe stratégies → régimes, et on n'active une stratégie
que quand son régime est détecté.
"""

import pandas as pd
import numpy as np


class Strategy:
    name: str = "Base"
    suitable_regimes: list = []  # Régimes où cette strat fonctionne

    def signal(self, features: pd.DataFrame, regime: str) -> dict:
        """
        Retourne un dict :
        {
          'action': 'BUY' | 'SELL' | 'HOLD',
          'confidence': float [0..1],
          'reason': str
        }
        """
        return {'action': 'HOLD', 'confidence': 0, 'reason': 'base'}


# ============================================================
# TREND FOLLOWING
# ============================================================

class TrendFollowing(Strategy):
    """
    Suit la tendance dans les régimes trending.
    Triple confirmation : ADX fort + EMA crossing + RSI pas en surachat.
    """
    name = "TrendFollowing"
    suitable_regimes = ['trending_bull']

    def signal(self, features, regime):
        if regime not in self.suitable_regimes or len(features) < 50:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'wrong_regime'}

        last = features.iloc[-1]
        prev = features.iloc[-2]

        # Conditions d'entrée
        ema_cross_up = (prev['ema_12'] <= prev['ema_26']) and (last['ema_12'] > last['ema_26'])
        ema_aligned  = last['ema_12'] > last['ema_26']
        adx_strong   = last['adx'] > 25
        rsi_room     = last['rsi_14'] < 70
        price_above_sma = last['price_vs_sma_50'] > 0

        # Score de confiance
        score = 0
        if ema_cross_up: score += 0.4
        elif ema_aligned: score += 0.2
        if adx_strong: score += 0.3
        if rsi_room: score += 0.15
        if price_above_sma: score += 0.15

        if score >= 0.6:
            return {'action': 'BUY', 'confidence': min(1.0, score), 'reason': 'trend_up'}

        # Sortie : tendance qui s'essouffle
        if last['ema_12'] < last['ema_26'] or last['rsi_14'] > 75:
            return {'action': 'SELL', 'confidence': 0.7, 'reason': 'trend_exhausted'}

        return {'action': 'HOLD', 'confidence': 0, 'reason': 'wait'}


# ============================================================
# MEAN REVERSION
# ============================================================

class MeanReversion(Strategy):
    """
    Achète quand le prix est statistiquement "trop bas" et vend quand "trop haut".
    Marche uniquement en régime ranging avec faible volatilité.
    Si on l'utilise en bear market, on attrape des couteaux qui tombent.
    """
    name = "MeanReversion"
    suitable_regimes = ['ranging_low_vol']

    def signal(self, features, regime):
        if regime not in self.suitable_regimes or len(features) < 50:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'wrong_regime'}

        last = features.iloc[-1]

        # Score d'entrée long (prix bas dans la range)
        oversold_bb  = last['bb_position'] < 0.2
        oversold_rsi = last['rsi_14'] < 30
        oversold_mfi = last['mfi'] < 25
        hurst_mr     = last['hurst'] < 0.45  # Confirmé mean-reverting

        score = 0
        if oversold_bb: score += 0.35
        if oversold_rsi: score += 0.30
        if oversold_mfi: score += 0.15
        if hurst_mr: score += 0.20

        if score >= 0.5:
            return {'action': 'BUY', 'confidence': min(1.0, score), 'reason': 'oversold'}

        # Sortie : retour à la moyenne accompli
        if last['bb_position'] > 0.7 or last['rsi_14'] > 65:
            return {'action': 'SELL', 'confidence': 0.7, 'reason': 'mean_reverted'}

        return {'action': 'HOLD', 'confidence': 0, 'reason': 'wait'}


# ============================================================
# BREAKOUT
# ============================================================

class Breakout(Strategy):
    """
    Cassure de range avec confirmation de volume.
    Très efficace en sortie de consolidation (low volatility → high volatility).
    """
    name = "Breakout"
    suitable_regimes = ['ranging_low_vol', 'trending_bull']

    def signal(self, features, regime):
        if regime not in self.suitable_regimes or len(features) < 50:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'wrong_regime'}

        last = features.iloc[-1]
        recent = features.iloc[-21:-1]
        high_20 = recent['high'].max()
        low_20  = recent['low'].min()

        breakout_up   = last['close'] > high_20
        volume_spike  = last['volume_ratio'] > 1.5
        volatility_expansion = last['vol_ratio'] > 1.0
        confirms_trend = last['price_vs_sma_50'] > 0

        score = 0
        if breakout_up: score += 0.4
        if volume_spike: score += 0.3
        if volatility_expansion: score += 0.15
        if confirms_trend: score += 0.15

        if score >= 0.7 and breakout_up:
            return {'action': 'BUY', 'confidence': min(1.0, score), 'reason': 'breakout'}

        # Faux breakout → sortie rapide
        if last['close'] < low_20:
            return {'action': 'SELL', 'confidence': 0.8, 'reason': 'breakdown'}

        return {'action': 'HOLD', 'confidence': 0, 'reason': 'wait'}


# ============================================================
# VOLATILITY HARVESTING (acheter dans les dips de panique)
# ============================================================

class VolatilityHarvest(Strategy):
    """
    Achète sur les pics de volatilité extrême (capitulation).
    Hypothèse : un -10% en quelques heures = panique → rebond probable.
    Risqué mais potentiellement très rentable. À utiliser avec position size réduite.
    """
    name = "VolatilityHarvest"
    suitable_regimes = ['volatile']

    def signal(self, features, regime):
        if regime not in self.suitable_regimes or len(features) < 50:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'wrong_regime'}

        last = features.iloc[-1]

        # On veut une chute brutale + survente extrême
        big_drop = last['return_5'] < -0.07  # -7% sur 5 bougies
        extreme_oversold = last['rsi_7'] < 20
        capitulation_volume = last['volume_ratio'] > 2.0
        bb_extreme_low = last['bb_position'] < 0.1

        score = 0
        if big_drop: score += 0.35
        if extreme_oversold: score += 0.30
        if capitulation_volume: score += 0.20
        if bb_extreme_low: score += 0.15

        if score >= 0.7:
            return {'action': 'BUY', 'confidence': min(1.0, score), 'reason': 'capitulation'}

        if last['rsi_7'] > 60:
            return {'action': 'SELL', 'confidence': 0.7, 'reason': 'bounce_done'}

        return {'action': 'HOLD', 'confidence': 0, 'reason': 'wait'}


# ============================================================
# MOMENTUM CROSS-SECTIONNEL
# ============================================================

class CrossSectionalMomentum(Strategy):
    """
    Achète les cryptos les plus fortes relatives à BTC.
    Approche utilisée par AQR et autres hedge funds : ils achètent
    le top quartile de momentum, vendent le bottom quartile.

    Ici on simplifie : on achète si la crypto surperforme BTC depuis 20 périodes.
    """
    name = "CrossSectionalMomentum"
    suitable_regimes = ['trending_bull', 'ranging_high_vol']

    def signal(self, features, regime):
        if regime not in self.suitable_regimes or len(features) < 50:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'wrong_regime'}

        last = features.iloc[-1]

        # Si on n'a pas la donnée cross-asset, on skip
        if 'relative_strength' not in features.columns:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'no_cross_data'}

        rel_strength = last.get('relative_strength', 0)
        if pd.isna(rel_strength):
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'nan'}

        own_momentum = last['return_20']
        adx_ok = last['adx'] > 20
        rsi_room = last['rsi_14'] < 70

        score = 0
        if rel_strength > 0.05: score += 0.4    # +5% vs BTC
        elif rel_strength > 0.02: score += 0.2
        if own_momentum > 0.05: score += 0.2
        if adx_ok: score += 0.2
        if rsi_room: score += 0.2

        if score >= 0.6:
            return {'action': 'BUY', 'confidence': min(1.0, score), 'reason': 'rel_strength'}

        # Sortie si la force relative s'inverse
        if rel_strength < -0.02:
            return {'action': 'SELL', 'confidence': 0.7, 'reason': 'underperform'}

        return {'action': 'HOLD', 'confidence': 0, 'reason': 'wait'}


# ============================================================
# DÉFENSE EN BEAR MARKET
# ============================================================

class BearDefense(Strategy):
    """
    En régime trending_bear, on ne va PAS short (trop risqué pour un retail).
    On va simplement signaler de ne rien acheter et de fermer les positions.
    Cette "stratégie" est en fait un mécanisme de protection.
    """
    name = "BearDefense"
    suitable_regimes = ['trending_bear']

    def signal(self, features, regime):
        if regime != 'trending_bear':
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'wrong_regime'}
        # En bear market, on ferme tout
        return {'action': 'SELL', 'confidence': 1.0, 'reason': 'bear_market_defense'}


ALL_STRATEGIES = [
    TrendFollowing(),
    MeanReversion(),
    Breakout(),
    VolatilityHarvest(),
    CrossSectionalMomentum(),
    BearDefense(),
]
