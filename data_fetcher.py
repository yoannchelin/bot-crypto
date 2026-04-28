"""
data_fetcher.py
================
Récupère les données de prix depuis Binance via la librairie CCXT.
CCXT est une librairie qui unifie l'accès à 100+ exchanges crypto.
Pas besoin de clé API pour les données publiques (prix, volumes).
"""

import ccxt
import pandas as pd
import time
from datetime import datetime, timedelta


class DataFetcher:
    """
    Classe responsable de récupérer les données OHLCV (Open, High, Low, Close, Volume)
    pour différentes paires crypto et différentes périodes.
    """

    def __init__(self, exchange_name="binance"):
        # On crée une instance de l'exchange. Binance a la meilleure liquidité
        # et les meilleures données historiques gratuitement accessibles.
        self.exchange = getattr(ccxt, exchange_name)({
            'enableRateLimit': True,  # Respecte les limites de l'API automatiquement
        })

    def fetch_ohlcv(self, symbol="BTC/USDT", timeframe="1h", limit=500):
        """
        Récupère les bougies (candles) pour une paire donnée.

        - symbol : ex "BTC/USDT", "ETH/USDT", "SOL/USDT"
        - timeframe : "1m", "5m", "15m", "1h", "4h", "1d"
        - limit : nombre de bougies à récupérer (max ~1000 par requête)

        Retourne un DataFrame pandas avec les colonnes :
        timestamp, open, high, low, close, volume
        """
        try:
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            df = pd.DataFrame(
                ohlcv,
                columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']
            )
            # On convertit les timestamps en dates lisibles
            df['datetime'] = pd.to_datetime(df['timestamp'], unit='ms')
            df.set_index('datetime', inplace=True)
            return df
        except Exception as e:
            print(f"❌ Erreur lors de la récupération de {symbol}: {e}")
            return None

    def fetch_multiple(self, symbols, timeframe="1h", limit=500):
        """
        Récupère les données pour plusieurs paires en une fois.
        Retourne un dictionnaire { "BTC/USDT": DataFrame, "ETH/USDT": DataFrame, ... }
        """
        data = {}
        for symbol in symbols:
            print(f"📥 Téléchargement {symbol}...")
            df = self.fetch_ohlcv(symbol, timeframe, limit)
            if df is not None and len(df) > 0:
                data[symbol] = df
            time.sleep(0.2)  # Petite pause pour être gentil avec l'API
        return data

    def fetch_historical(self, symbol="BTC/USDT", timeframe="1h", days=90):
        """
        Récupère un historique long pour le backtesting.
        Fait plusieurs requêtes en boucle pour récupérer plus de bougies
        que la limite par requête.
        """
        # On calcule combien de bougies on veut selon le timeframe
        timeframe_minutes = {
            "1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440
        }
        minutes_per_candle = timeframe_minutes.get(timeframe, 60)
        total_candles_needed = (days * 24 * 60) // minutes_per_candle

        # Date de départ
        since = self.exchange.parse8601(
            (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%S')
        )

        all_candles = []
        while len(all_candles) < total_candles_needed:
            try:
                candles = self.exchange.fetch_ohlcv(
                    symbol, timeframe, since=since, limit=1000
                )
                if not candles:
                    break
                all_candles.extend(candles)
                # On avance le curseur de temps
                since = candles[-1][0] + 1
                time.sleep(0.3)  # Respecter les limites de l'exchange
            except Exception as e:
                print(f"⚠️  Pause après erreur: {e}")
                time.sleep(2)

        df = pd.DataFrame(
            all_candles,
            columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']
        )
        df['datetime'] = pd.to_datetime(df['timestamp'], unit='ms')
        df.set_index('datetime', inplace=True)
        df = df[~df.index.duplicated(keep='first')]  # Retire les doublons
        return df


# Test rapide si on lance ce fichier directement
if __name__ == "__main__":
    fetcher = DataFetcher()
    df = fetcher.fetch_ohlcv("BTC/USDT", "1h", 10)
    print("\n📊 Dernières bougies BTC/USDT (1h) :")
    print(df.tail())
