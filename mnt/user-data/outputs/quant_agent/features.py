"""
features.py
============
Feature engineering avancé. Le succès en quant trading vient à 80%
de la qualité des features, pas des modèles ML compliqués.

Catégories :
1. Indicateurs techniques classiques (RSI, MACD, Bollinger, ATR)
2. Momentum multi-échelles (rendements sur 5/10/20/50 périodes)
3. Volatilité (réalisée, GARCH-like, Parkinson)
4. Microstructure (spread haut-bas, position dans la range)
5. Volume (OBV, MFI, volume relatif)
6. Régime de marché (tendance, volatilité, autocorrélation)
7. Cross-asset (corrélation BTC, beta vs marché)
"""

import pandas as pd
import numpy as np


# ============================================================
# INDICATEURS DE BASE
# ============================================================

def sma(s, n): return s.rolling(n).mean()
def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def rsi(s, n=14):
    delta = s.diff()
    gain = delta.clip(lower=0).rolling(n).mean()
    loss = (-delta.clip(upper=0)).rolling(n).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def macd(s, fast=12, slow=26, signal=9):
    line = ema(s, fast) - ema(s, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def bollinger(s, n=20, k=2):
    m = sma(s, n)
    sd = s.rolling(n).std()
    return m + k*sd, m, m - k*sd


def atr(df, n=14):
    """Average True Range - mesure la volatilité absolue."""
    h_l = df['high'] - df['low']
    h_c = (df['high'] - df['close'].shift()).abs()
    l_c = (df['low']  - df['close'].shift()).abs()
    return pd.concat([h_l, h_c, l_c], axis=1).max(axis=1).rolling(n).mean()


def adx(df, n=14):
    """Average Directional Index - force de la tendance (pas direction)."""
    up = df['high'].diff()
    dn = -df['low'].diff()
    plus_dm  = pd.Series(np.where((up > dn) & (up > 0),  up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0),  dn, 0.0), index=df.index)
    tr = pd.concat([
        df['high'] - df['low'],
        (df['high'] - df['close'].shift()).abs(),
        (df['low']  - df['close'].shift()).abs(),
    ], axis=1).max(axis=1)
    atr_ = tr.rolling(n).mean()
    plus_di  = 100 * (plus_dm.rolling(n).mean()  / atr_)
    minus_di = 100 * (minus_dm.rolling(n).mean() / atr_)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.rolling(n).mean()


# ============================================================
# VOLATILITÉ AVANCÉE
# ============================================================

def realized_vol(s, n=20):
    """Volatilité réalisée annualisée (sur returns log)."""
    log_ret = np.log(s / s.shift())
    return log_ret.rolling(n).std() * np.sqrt(365 * 24)


def parkinson_vol(df, n=20):
    """
    Estimateur de Parkinson - utilise high/low.
    Plus efficient que la volatilité simple sur les returns close-to-close.
    Utilisé par les traders pros.
    """
    hl = np.log(df['high'] / df['low']) ** 2
    return np.sqrt(hl.rolling(n).mean() / (4 * np.log(2))) * np.sqrt(365 * 24)


# ============================================================
# VOLUME
# ============================================================

def obv(df):
    """On-Balance Volume - cumul du volume signé par direction du prix."""
    direction = np.sign(df['close'].diff()).fillna(0)
    return (direction * df['volume']).cumsum()


def mfi(df, n=14):
    """Money Flow Index - RSI pondéré par le volume. Détecte la divergence."""
    tp = (df['high'] + df['low'] + df['close']) / 3
    raw_flow = tp * df['volume']
    pos = raw_flow.where(tp > tp.shift(), 0).rolling(n).sum()
    neg = raw_flow.where(tp < tp.shift(), 0).rolling(n).sum()
    ratio = pos / neg.replace(0, np.nan)
    return 100 - (100 / (1 + ratio))


# ============================================================
# RÉGIME DE MARCHÉ
# ============================================================

def hurst_exponent(s, lags=range(2, 50)):
    """
    Exposant de Hurst :
    - H < 0.5 → mean-reverting (le prix revient à sa moyenne)
    - H = 0.5 → random walk
    - H > 0.5 → trending (le prix continue dans sa direction)
    Outil utilisé par les hedge funds pour adapter leur stratégie au régime.
    """
    s = s.dropna()
    if len(s) < max(lags) + 1:
        return np.nan
    arr = s.values
    tau = [np.std(arr[lag:] - arr[:-lag]) for lag in lags]
    tau = np.array(tau)
    valid = tau > 0
    if valid.sum() < 5:
        return np.nan
    poly = np.polyfit(np.log(np.array(list(lags))[valid]), np.log(tau[valid]), 1)
    return poly[0]


def autocorr(s, lag=1):
    """Autocorrélation rolling — version optimisée."""
    # Calculée tous les 10 points pour éviter trop de coût
    out = pd.Series(np.nan, index=s.index)
    for i in range(50, len(s), 10):
        window = s.iloc[i-50:i].dropna()
        if len(window) > lag + 5:
            out.iloc[i] = window.autocorr(lag=lag)
    return out.ffill().fillna(0)


# ============================================================
# AGRÉGATION
# ============================================================

def build_features(df: pd.DataFrame, btc_df: pd.DataFrame = None) -> pd.DataFrame:
    """
    Construit l'ensemble complet des features sur un DataFrame OHLCV.
    Si btc_df fourni, ajoute aussi les features cross-asset (corrélation BTC).
    """
    f = df.copy()
    c = f['close']
    log_ret = np.log(c / c.shift())

    # === MOYENNES MOBILES ===
    for n in (10, 20, 50, 100):
        f[f'sma_{n}'] = sma(c, n)
        f[f'price_vs_sma_{n}'] = c / f[f'sma_{n}'] - 1
    f['ema_12'] = ema(c, 12)
    f['ema_26'] = ema(c, 26)

    # === MOMENTUM MULTI-ÉCHELLES ===
    for n in (3, 5, 10, 20, 50):
        f[f'return_{n}'] = c.pct_change(n)
        f[f'log_return_{n}'] = np.log(c / c.shift(n))

    # === RSI multi-périodes ===
    for n in (7, 14, 21):
        f[f'rsi_{n}'] = rsi(c, n)

    # === MACD ===
    macd_line, signal_line, hist = macd(c)
    f['macd'] = macd_line
    f['macd_signal'] = signal_line
    f['macd_hist'] = hist
    f['macd_hist_change'] = hist.diff()

    # === BOLLINGER ===
    upper, middle, lower = bollinger(c)
    f['bb_upper'] = upper
    f['bb_lower'] = lower
    f['bb_position'] = (c - lower) / (upper - lower)  # 0=touche bas, 1=touche haut
    f['bb_width'] = (upper - lower) / middle

    # === VOLATILITÉ ===
    f['atr'] = atr(f)
    f['atr_pct'] = f['atr'] / c
    f['realized_vol'] = realized_vol(c)
    f['parkinson_vol'] = parkinson_vol(f)
    f['vol_ratio'] = f['realized_vol'] / f['realized_vol'].rolling(50).mean()

    # === MICROSTRUCTURE ===
    f['hl_range'] = (f['high'] - f['low']) / c
    f['close_position'] = (c - f['low']) / (f['high'] - f['low']).replace(0, np.nan)
    f['gap'] = (f['open'] - c.shift()) / c.shift()

    # === VOLUME ===
    f['volume_sma_20'] = f['volume'].rolling(20).mean()
    f['volume_ratio'] = f['volume'] / f['volume_sma_20']
    f['obv'] = obv(f)
    f['obv_change'] = f['obv'].pct_change(10)
    f['mfi'] = mfi(f)

    # === FORCE DE TENDANCE ===
    f['adx'] = adx(f)

    # === RÉGIME ===
    # Hurst exponent : on le calcule moins fréquemment car coûteux
    # On le recalcule tous les 20 points et on forward-fill entre
    hurst_sparse = pd.Series(np.nan, index=f.index)
    step = 20
    for i in range(100, len(f), step):
        window = c.iloc[max(0, i-100):i]
        h = hurst_exponent(window)
        hurst_sparse.iloc[i] = h
    f['hurst'] = hurst_sparse.ffill().fillna(0.5)
    f['autocorr_1'] = autocorr(log_ret, 1)
    f['autocorr_5'] = autocorr(log_ret, 5)

    # === CROSS-ASSET (vs BTC) ===
    if btc_df is not None and not df.equals(btc_df):
        btc_ret = btc_df['close'].pct_change()
        own_ret = c.pct_change()
        f['btc_corr_50'] = own_ret.rolling(50).corr(btc_ret)
        f['btc_beta_50'] = (own_ret.rolling(50).cov(btc_ret) /
                            btc_ret.rolling(50).var())
        f['relative_strength'] = (c.pct_change(20) - btc_df['close'].pct_change(20))

    return f


def label_market_regime(features: pd.DataFrame) -> pd.Series:
    """
    Classifie chaque bougie dans un régime :
    - 'trending_bull'  : tendance haussière forte
    - 'trending_bear'  : tendance baissière forte
    - 'ranging_low_vol' : range latéral, faible volatilité
    - 'ranging_high_vol' : range latéral, forte volatilité (chop)
    - 'volatile' : très forte volatilité (crash ou pump)

    Cette classification permet d'activer LES BONNES stratégies selon
    le régime — c'est ce que font les hedge funds sérieux.
    """
    regime = pd.Series('ranging_low_vol', index=features.index)

    vol_high = features['vol_ratio'] > 1.5
    vol_extreme = features['vol_ratio'] > 2.5
    trend_strong = features['adx'] > 25
    trend_up = features['price_vs_sma_50'] > 0.02
    trend_down = features['price_vs_sma_50'] < -0.02

    regime.loc[trend_strong & trend_up & ~vol_extreme] = 'trending_bull'
    regime.loc[trend_strong & trend_down & ~vol_extreme] = 'trending_bear'
    regime.loc[~trend_strong & vol_high] = 'ranging_high_vol'
    regime.loc[vol_extreme] = 'volatile'

    return regime
