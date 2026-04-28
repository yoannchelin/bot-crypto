"""
test_system.py
===============
Test complet du système avec données synthétiques réalistes.
Simule un mélange de régimes (bull, bear, sideways, crash) pour
vérifier que les stratégies réagissent correctement à chaque régime.
"""

import sys
sys.path.insert(0, '/home/claude/quant_agent')

import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from config import CONFIG
from strategies import ALL_STRATEGIES
from backtest import run_backtest


def generate_realistic_crypto(symbol: str, n_candles: int = 3000,
                              base_price: float = 100,
                              start_time: datetime = None) -> pd.DataFrame:
    """
    Génère des données synthétiques avec des régimes réalistes :
    - Phase 1 : sideways calme (ranging_low_vol)
    - Phase 2 : breakout bullish (trending_bull)
    - Phase 3 : sideways volatile (ranging_high_vol)
    - Phase 4 : crash (volatile)
    - Phase 5 : recovery + bull
    """
    np.random.seed(hash(symbol) % 2**32)
    n_per_phase = n_candles // 5

    # Phase 1: Sideways calm
    p1_returns = np.random.normal(0.0001, 0.008, n_per_phase)
    # Phase 2: Bull trend
    p2_returns = np.random.normal(0.0015, 0.012, n_per_phase)
    # Phase 3: Volatile sideways (whipsaw)
    p3_returns = np.random.normal(0, 0.025, n_per_phase) + np.sin(np.arange(n_per_phase)/20) * 0.01
    # Phase 4: Crash
    p4_returns = np.random.normal(-0.001, 0.04, n_per_phase)
    if n_per_phase >= 120:
        p4_returns[100:120] = np.random.normal(-0.025, 0.05, 20)  # Capitulation
    # Phase 5: Recovery
    p5_returns = np.random.normal(0.001, 0.018, n_candles - 4*n_per_phase)

    returns = np.concatenate([p1_returns, p2_returns, p3_returns, p4_returns, p5_returns])
    prices = base_price * np.exp(np.cumsum(returns))

    if start_time is None:
        start_time = datetime(2024, 1, 1)
    timestamps = [start_time + timedelta(hours=i) for i in range(n_candles)]

    data = []
    for i, p in enumerate(prices):
        vol = abs(returns[i]) * p
        intra = abs(np.random.normal(0, 0.005)) * p
        high = p + max(intra, vol*0.3)
        low = p - max(intra, vol*0.3)
        open_p = prices[i-1] if i > 0 else p
        # Volume corrélé à la volatilité
        volume = np.random.uniform(500, 2000) * (1 + abs(returns[i]) * 50)
        data.append([int(timestamps[i].timestamp()*1000), open_p, high, low, p, volume])

    df = pd.DataFrame(data, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['ts'], unit='ms')
    df = df.set_index('datetime').drop(columns=['ts'])
    return df


print("="*70)
print(" 🧪 TEST DU SYSTÈME — Données synthétiques multi-régimes")
print("="*70)

# Génère 6 cryptos avec différents profils
data = {
    "BTC/USDT": generate_realistic_crypto("BTC", n_candles=1500, base_price=60000),
    "ETH/USDT": generate_realistic_crypto("ETH", n_candles=1500, base_price=3000),
    "SOL/USDT": generate_realistic_crypto("SOL", n_candles=1500, base_price=150),
    "BNB/USDT": generate_realistic_crypto("BNB", n_candles=1500, base_price=600),
}

for sym, df in data.items():
    ret = (df.iloc[-1]['close'] / df.iloc[0]['close'] - 1) * 100
    print(f"  {sym}: {len(df)} bougies, return total = {ret:+.1f}%")

print("\n🚀 Lancement du backtest avec ML...\n")

# On override les symboles dans le config pour matcher nos données
CONFIG.symbols = list(data.keys())

metrics = run_backtest(data, ALL_STRATEGIES, CONFIG, use_ml=True, verbose=True)
