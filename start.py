"""
start.py
=========
Point d'entrée principal de la Phase 2.

Modes :
    python start.py api          → Lance uniquement l'API FastAPI
    python start.py bot          → Lance uniquement le bot live
    python start.py all          → Lance API + bot en parallèle (multiprocessing)
    python start.py backtest 90  → Backtest sur N jours (sans DB pour l'instant)
    python start.py demo         → Test offline avec données simulées
"""

import sys
import multiprocessing as mp
import time


def run_api():
    """Lance le serveur FastAPI."""
    from api.server import run
    run()


def run_bot():
    """Lance le live agent avec persistance DB."""
    from config import TRADING
    from live_db import LiveAgentDB
    agent = LiveAgentDB(TRADING)
    agent.run_forever()


def run_all():
    """Lance API + bot ensemble (chaque processus indépendant)."""
    print("🚀 Démarrage du système complet...")
    print("   API     → http://localhost:8765")
    print("   Docs    → http://localhost:8765/docs")
    print("   Bot     → tourne en arrière-plan, écrit en DB")
    print()
    print("   Ouvre http://localhost:8765/docs dans ton navigateur")
    print("   Ctrl+C pour tout arrêter")
    print()

    api_proc = mp.Process(target=run_api, name="api")
    bot_proc = mp.Process(target=run_bot, name="bot")

    api_proc.start()
    time.sleep(2)  # Laisse l'API démarrer en premier
    bot_proc.start()

    try:
        api_proc.join()
        bot_proc.join()
    except KeyboardInterrupt:
        print("\n👋 Arrêt global...")
        api_proc.terminate()
        bot_proc.terminate()
        api_proc.join(timeout=5)
        bot_proc.join(timeout=5)


def run_backtest(days: int = 90):
    """Backtest classique (Phase 1, sans DB pour l'instant)."""
    from config import TRADING
    from data import DataLayer
    from strategies import ALL_STRATEGIES
    from backtest import run_backtest as bt

    print(f"📊 Backtest sur {days} jours...")
    dl = DataLayer()
    data = {}
    for sym in TRADING.symbols:
        df = dl.fetch_ohlcv(sym, TRADING.primary_timeframe, days=days)
        if df is not None and len(df) > 200:
            data[sym] = df
    bt(data, ALL_STRATEGIES, TRADING, use_ml=True)


def run_demo():
    """Test offline avec données synthétiques."""
    import subprocess
    subprocess.run([sys.executable, "test_system.py"])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "api":
        run_api()
    elif cmd == "bot":
        run_bot()
    elif cmd == "all":
        run_all()
    elif cmd == "backtest":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 90
        run_backtest(days)
    elif cmd == "demo":
        run_demo()
    else:
        print(f"Mode inconnu: {cmd}")
        print(__doc__)
