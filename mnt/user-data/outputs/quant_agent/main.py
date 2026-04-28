"""
main.py
========
Point d'entrée du système.

Modes :
    python main.py demo              → backtest 30j (validation rapide)
    python main.py backtest          → backtest 180j complet
    python main.py backtest 365      → backtest sur N jours
    python main.py live              → paper trading temps réel
    python main.py compare           → compare avec/sans ML
"""

import sys
from config import CONFIG
from data import DataLayer
from strategies import ALL_STRATEGIES
from backtest import run_backtest


def cmd_backtest(days: int = 180, use_ml: bool = True):
    print(f"\n{'='*70}")
    print(f" 🔬 BACKTEST — {days} jours, ML={'ON' if use_ml else 'OFF'}")
    print(f"{'='*70}")
    print(f" Symboles : {CONFIG.symbols}")
    print(f" Capital initial : {CONFIG.initial_capital}\n")

    dl = DataLayer()
    print("📥 Téléchargement des données (utilise le cache si dispo)...")
    data = {}
    for sym in CONFIG.symbols:
        df = dl.fetch_ohlcv(sym, CONFIG.primary_timeframe, days=days)
        if df is not None and len(df) > 200:
            data[sym] = df
            print(f"   {sym}: {len(df)} bougies")

    if len(data) < 2:
        print("❌ Pas assez de données.")
        return

    return run_backtest(data, ALL_STRATEGIES, CONFIG, use_ml=use_ml)


def cmd_compare(days: int = 180):
    """Compare la performance avec/sans ML pour mesurer l'apport du modèle."""
    print("\n🔬 Comparaison AVEC vs SANS ML\n")

    print(">>> SANS ML <<<")
    metrics_no_ml = cmd_backtest(days, use_ml=False)

    print("\n\n>>> AVEC ML <<<")
    metrics_ml = cmd_backtest(days, use_ml=True)

    if metrics_no_ml and metrics_ml:
        print("\n" + "="*70)
        print(" 📊 COMPARAISON")
        print("="*70)
        print(f" {'Métrique':<25} {'Sans ML':>15} {'Avec ML':>15} {'Delta':>15}")
        print(" " + "-"*68)
        for key in ['total_return_pct', 'sharpe_ratio', 'win_rate_pct',
                    'profit_factor', 'max_drawdown_pct', 'num_trades']:
            v1 = metrics_no_ml.get(key, 0)
            v2 = metrics_ml.get(key, 0)
            delta = v2 - v1
            arrow = "↑" if delta > 0 else "↓" if delta < 0 else "="
            print(f" {key:<25} {v1:>15.2f} {v2:>15.2f} {arrow}{delta:>14.2f}")
        print("="*70)


def cmd_live():
    from live import LiveAgent
    agent = LiveAgent(CONFIG)
    agent.run_forever(cycle_seconds=300)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "demo":
        cmd_backtest(30)
    elif cmd == "backtest":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 180
        cmd_backtest(days)
    elif cmd == "compare":
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 180
        cmd_compare(days)
    elif cmd == "live":
        cmd_live()
    else:
        print(f"Commande inconnue : {cmd}")
        print(__doc__)
