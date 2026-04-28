"""
indicators.py
==============
Calcule les indicateurs techniques classiques utilisés en trading.
On les implémente "à la main" avec pandas/numpy pour éviter de dépendre
de TA-Lib (qui nécessite une compilation C compliquée).

Indicateurs inclus :
- SMA / EMA (moyennes mobiles)
- RSI (Relative Strength Index, mesure de surachat/survente)
- MACD (croisement de moyennes mobiles, mesure de momentum)
- Bollinger Bands (canaux de volatilité)
- ATR (Average True Range, mesure de volatilité absolue)
"""

import pandas as pd
import numpy as np


def sma(series, period):
    """Simple Moving Average — moyenne mobile simple."""
    return series.rolling(window=period).mean()


def ema(series, period):
    """Exponential Moving Average — moyenne mobile exponentielle.
    Donne plus de poids aux prix récents."""
    return series.ewm(span=period, adjust=False).mean()


def rsi(series, period=14):
    """
    RSI — Relative Strength Index.
    Indicateur entre 0 et 100 :
    - >70 = surachat (potentiel de baisse)
    - <30 = survente (potentiel de hausse)
    """
    delta = series.diff()
    gain = delta.where(delta > 0, 0)
    loss = -delta.where(delta < 0, 0)

    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()

    rs = avg_gain / avg_loss
    rsi_values = 100 - (100 / (1 + rs))
    return rsi_values


def macd(series, fast=12, slow=26, signal=9):
    """
    MACD — Moving Average Convergence Divergence.
    Retourne (macd_line, signal_line, histogramme).
    Quand macd_line croise signal_line vers le haut → signal d'achat.
    """
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, signal)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def bollinger_bands(series, period=20, std_dev=2):
    """
    Bandes de Bollinger.
    Bande supérieure et inférieure à N écarts-types de la moyenne.
    Le prix qui touche la bande inférieure peut indiquer un rebond.
    """
    middle = sma(series, period)
    std = series.rolling(window=period).std()
    upper = middle + (std * std_dev)
    lower = middle - (std * std_dev)
    return upper, middle, lower


def atr(df, period=14):
    """
    ATR — Average True Range.
    Mesure la volatilité absolue (en $).
    Très utile pour calculer la taille de stop-loss.
    """
    high_low = df['high'] - df['low']
    high_close = (df['high'] - df['close'].shift()).abs()
    low_close = (df['low'] - df['close'].shift()).abs()

    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return true_range.rolling(window=period).mean()


def add_all_indicators(df):
    """
    Ajoute tous les indicateurs au DataFrame d'un coup.
    Pratique pour préparer les données avant de tester une stratégie.
    """
    df = df.copy()
    df['sma_20'] = sma(df['close'], 20)
    df['sma_50'] = sma(df['close'], 50)
    df['ema_12'] = ema(df['close'], 12)
    df['ema_26'] = ema(df['close'], 26)
    df['rsi'] = rsi(df['close'], 14)

    macd_line, signal_line, histogram = macd(df['close'])
    df['macd'] = macd_line
    df['macd_signal'] = signal_line
    df['macd_hist'] = histogram

    upper, middle, lower = bollinger_bands(df['close'])
    df['bb_upper'] = upper
    df['bb_middle'] = middle
    df['bb_lower'] = lower

    df['atr'] = atr(df)

    # Volatilité réalisée sur 24 périodes (utile pour le risk management)
    df['returns'] = df['close'].pct_change()
    df['volatility'] = df['returns'].rolling(window=24).std()

    return df


if __name__ == "__main__":
    # Test rapide
    from data_fetcher import DataFetcher
    fetcher = DataFetcher()
    df = fetcher.fetch_ohlcv("BTC/USDT", "1h", 100)
    df = add_all_indicators(df)
    print("\n📊 Indicateurs calculés (5 dernières lignes) :")
    print(df[['close', 'rsi', 'macd', 'bb_upper', 'bb_lower', 'atr']].tail())
