"""
data.py
========
Couche d'accès aux données avec cache disque.

Pourquoi un cache ?
- L'API Binance est rate-limited (1200 req/min)
- Re-télécharger 6 mois × 8 cryptos × 3 timeframes prend du temps
- Le cache évite de re-télécharger ce qu'on a déjà
"""

import ccxt
import pandas as pd
import time
import pickle
from datetime import datetime, timedelta
from pathlib import Path


CACHE_DIR = Path.home() / ".quant_agent_cache"
CACHE_DIR.mkdir(exist_ok=True)


class DataLayer:
    """Récupération de données avec cache, retry, et multi-timeframe."""

    def __init__(self, exchange_name: str = "binance"):
        self.exchange = getattr(ccxt, exchange_name)({
            'enableRateLimit': True,
            'options': {'defaultType': 'spot'},
        })

    def _cache_key(self, symbol: str, timeframe: str, days: int) -> Path:
        safe = symbol.replace("/", "_")
        return CACHE_DIR / f"{safe}_{timeframe}_{days}d.pkl"

    def fetch_ohlcv(self, symbol: str, timeframe: str = "1h",
                    days: int = 90, use_cache: bool = True) -> pd.DataFrame:
        """
        Récupère l'historique OHLCV avec cache.
        Si cache existe et < 1h vieux, on l'utilise. Sinon on re-télécharge.
        """
        cache_file = self._cache_key(symbol, timeframe, days)

        # Cache hit ?
        if use_cache and cache_file.exists():
            age_hours = (time.time() - cache_file.stat().st_mtime) / 3600
            if age_hours < 1:
                return pickle.loads(cache_file.read_bytes())

        # Téléchargement
        df = self._download(symbol, timeframe, days)
        if df is not None and len(df) > 0:
            cache_file.write_bytes(pickle.dumps(df))
        return df

    def _download(self, symbol: str, timeframe: str, days: int) -> pd.DataFrame:
        """Téléchargement bougie par bougie avec gestion des erreurs."""
        tf_minutes = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}
        minutes = tf_minutes.get(timeframe, 60)
        n_candles = (days * 24 * 60) // minutes

        since = int((datetime.now() - timedelta(days=days)).timestamp() * 1000)
        all_data = []
        retries = 0

        while len(all_data) < n_candles and retries < 3:
            try:
                batch = self.exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
                if not batch:
                    break
                all_data.extend(batch)
                since = batch[-1][0] + 1
                time.sleep(0.25)
                retries = 0
            except Exception as e:
                retries += 1
                print(f"⚠️  {symbol} retry {retries}: {e}")
                time.sleep(2 ** retries)

        if not all_data:
            return None

        df = pd.DataFrame(all_data, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
        df['datetime'] = pd.to_datetime(df['ts'], unit='ms')
        df = df.set_index('datetime').sort_index()
        df = df[~df.index.duplicated(keep='first')]
        return df.drop(columns=['ts'])

    def fetch_universe(self, symbols, timeframe: str, days: int) -> dict:
        """Télécharge plusieurs paires."""
        return {sym: self.fetch_ohlcv(sym, timeframe, days) for sym in symbols}

    def fetch_multi_timeframe(self, symbol: str, days: int = 90) -> dict:
        """
        Télécharge la même paire en 3 timeframes pour analyse multi-échelle.
        C'est crucial : un signal 15m confirmé en 1h confirmé en 4h
        est BEAUCOUP plus fiable qu'un signal solo 15m.
        """
        return {
            "15m": self.fetch_ohlcv(symbol, "15m", min(days, 30)),
            "1h":  self.fetch_ohlcv(symbol, "1h",  days),
            "4h":  self.fetch_ohlcv(symbol, "4h",  days * 2),
        }
