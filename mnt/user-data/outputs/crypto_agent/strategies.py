"""
strategies.py
==============
Définit plusieurs stratégies de trading.
Chaque stratégie reçoit un DataFrame avec les indicateurs et retourne
un signal pour la dernière bougie : "BUY", "SELL", ou "HOLD".

Une stratégie = un ensemble de règles. C'est le "cerveau" qui décide.
On en implémente plusieurs pour ne pas mettre tous nos œufs dans le
même panier — c'est le principe de diversification.
"""


class Strategy:
    """Classe de base. Chaque stratégie hérite de celle-ci."""

    name = "BaseStrategy"

    def signal(self, df):
        """Retourne 'BUY', 'SELL' ou 'HOLD' pour la dernière bougie."""
        raise NotImplementedError


class MomentumStrategy(Strategy):
    """
    Stratégie de momentum : on suit la tendance.
    "The trend is your friend" — un classique du trading.

    Règles :
    - BUY si l'EMA courte (12) croise au-dessus de l'EMA longue (26) ET RSI < 70
    - SELL si l'EMA courte croise en dessous OU RSI > 75
    """

    name = "Momentum"

    def signal(self, df):
        if len(df) < 30:
            return "HOLD"

        last = df.iloc[-1]
        prev = df.iloc[-2]

        # Détection de croisement haussier
        cross_up = (prev['ema_12'] <= prev['ema_26']) and (last['ema_12'] > last['ema_26'])
        cross_down = (prev['ema_12'] >= prev['ema_26']) and (last['ema_12'] < last['ema_26'])

        if cross_up and last['rsi'] < 70:
            return "BUY"
        if cross_down or last['rsi'] > 75:
            return "SELL"
        return "HOLD"


class MeanReversionStrategy(Strategy):
    """
    Stratégie de retour à la moyenne : le prix revient toujours vers sa moyenne.
    On achète quand le prix est "trop bas" et on vend quand il est "trop haut".

    Règles :
    - BUY si le prix touche la bande de Bollinger inférieure ET RSI < 30
    - SELL si le prix touche la bande supérieure OU RSI > 70
    """

    name = "MeanReversion"

    def signal(self, df):
        if len(df) < 30:
            return "HOLD"

        last = df.iloc[-1]

        if last['close'] <= last['bb_lower'] and last['rsi'] < 35:
            return "BUY"
        if last['close'] >= last['bb_upper'] or last['rsi'] > 70:
            return "SELL"
        return "HOLD"


class BreakoutStrategy(Strategy):
    """
    Stratégie de cassure : on achète quand le prix casse un range vers le haut.
    Idée : un prix qui sort de sa fourchette habituelle a souvent du momentum.

    Règles :
    - BUY si le prix dépasse le plus haut des 20 dernières bougies avec volume élevé
    - SELL si le prix casse le plus bas des 20 dernières bougies
    """

    name = "Breakout"

    def signal(self, df):
        if len(df) < 25:
            return "HOLD"

        last = df.iloc[-1]
        # Plus haut/bas des 20 dernières bougies (excluant la dernière)
        recent = df.iloc[-21:-1]
        high_20 = recent['high'].max()
        low_20 = recent['low'].min()
        avg_volume = recent['volume'].mean()

        # Cassure haussière avec volume confirmé
        if last['close'] > high_20 and last['volume'] > avg_volume * 1.5:
            return "BUY"
        if last['close'] < low_20:
            return "SELL"
        return "HOLD"


class MACDStrategy(Strategy):
    """
    Stratégie basée sur le MACD.
    Le MACD est très utilisé par les traders pros pour détecter les
    changements de momentum.

    Règles :
    - BUY si l'histogramme MACD passe de négatif à positif
    - SELL si l'histogramme passe de positif à négatif
    """

    name = "MACD"

    def signal(self, df):
        if len(df) < 30:
            return "HOLD"

        last = df.iloc[-1]
        prev = df.iloc[-2]

        if prev['macd_hist'] <= 0 and last['macd_hist'] > 0:
            return "BUY"
        if prev['macd_hist'] >= 0 and last['macd_hist'] < 0:
            return "SELL"
        return "HOLD"


# Liste de toutes les stratégies disponibles
ALL_STRATEGIES = [
    MomentumStrategy(),
    MeanReversionStrategy(),
    BreakoutStrategy(),
    MACDStrategy(),
]
