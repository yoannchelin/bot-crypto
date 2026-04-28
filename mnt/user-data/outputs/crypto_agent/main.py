"""
main.py
========
Point d'entrée du programme. Lance soit un backtest, soit le paper trading live.

UTILISATION :
    python main.py backtest      → Lance un backtest sur 90 jours d'historique
    python main.py live          → Lance le paper trading en temps réel
    python main.py demo          → Démo rapide (backtest sur 30 jours)

ARCHITECTURE GLOBALE :
    data_fetcher.py   → Récupère les prix depuis Binance (gratuit, pas de clé API)
    indicators.py     → Calcule les indicateurs techniques (RSI, MACD, etc.)
    strategies.py     → Les "cerveaux" qui décident quand acheter/vendre
    portfolio.py      → Gère le capital virtuel et les positions
    backtest.py       → Simule les stratégies sur des données passées
    paper_trading.py  → Trade en temps réel avec capital virtuel + apprentissage
    main.py           → Ce fichier — orchestre le tout
"""

import sys
from data_fetcher import DataFetcher
from strategies import ALL_STRATEGIES
from backtest import run_backtest
from paper_trading import PaperTradingAgent


# Cryptos à trader. On choisit les plus liquides pour minimiser les spreads.
SYMBOLS = [
    "BTC/USDT",   # Bitcoin
    "ETH/USDT",   # Ethereum
    "SOL/USDT",   # Solana
    "BNB/USDT",   # Binance Coin
    "XRP/USDT",   # Ripple
    "ADA/USDT",   # Cardano
]


def run_backtest_mode(days=90, timeframe="1h"):
    """Lance un backtest complet sur historique."""
    print("="*60)
    print(f"🔬 BACKTEST — {days} jours, timeframe {timeframe}")
    print("="*60)
    print(f"Symboles : {SYMBOLS}")
    print(f"Capital initial : 10 €\n")

    fetcher = DataFetcher()
    data = {}
    for symbol in SYMBOLS:
        print(f"📥 Téléchargement historique {symbol}...")
        df = fetcher.fetch_historical(symbol, timeframe, days=days)
        if df is not None and len(df) > 50:
            data[symbol] = df
            print(f"   {len(df)} bougies récupérées")

    print(f"\n🧠 Test de {len(ALL_STRATEGIES)} stratégies en parallèle :")
    for s in ALL_STRATEGIES:
        print(f"  - {s.name}")

    metrics = run_backtest(data, ALL_STRATEGIES, initial_capital=10.0)
    return metrics


def run_demo():
    """Démo rapide pour valider l'installation."""
    print("="*60)
    print("🎬 DÉMO RAPIDE — backtest sur 30 jours")
    print("="*60)
    return run_backtest_mode(days=30, timeframe="1h")


def run_live():
    """Lance le paper trading en temps réel."""
    print("="*60)
    print("🚀 PAPER TRADING LIVE")
    print("="*60)
    print("⚠️  Capital virtuel — aucun argent réel n'est en jeu.\n")

    agent = PaperTradingAgent(
        symbols=SYMBOLS[:4],  # 4 paires pour commencer
        initial_capital=10.0,
        timeframe="15m",
    )
    # Cycle toutes les 60 secondes (largement assez pour du 15min)
    agent.run_forever(cycle_seconds=60)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "demo"

    if mode == "backtest":
        run_backtest_mode(days=90, timeframe="1h")
    elif mode == "live":
        run_live()
    elif mode == "demo":
        run_demo()
    else:
        print(f"Mode inconnu : {mode}")
        print("Modes disponibles : demo | backtest | live")
