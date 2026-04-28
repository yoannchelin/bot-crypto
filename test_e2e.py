"""
test_e2e.py
============
Test end-to-end du pipeline complet :
1. Init DB
2. Crée une session
3. Lance un mini-backtest avec PersistentPortfolio
4. Vérifie via l'API que tout est bien remonté
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import time
import random
from datetime import datetime, timedelta
import numpy as np
import pandas as pd

# Reset DB pour ce test
from pathlib import Path
db_file = Path("quant_agent.db")
if db_file.exists():
    db_file.unlink()

from db import init_db_sync, get_sync_session
from db.repository import create_session_sync, end_session_sync
from db.persistent_portfolio import PersistentPortfolio


def main():
    print("="*70)
    print(" 🧪 TEST END-TO-END Phase 2")
    print("="*70)

    # 1. Init DB
    print("\n[1/5] Init DB...")
    init_db_sync()

    # 2. Crée session
    print("[2/5] Création session...")
    with get_sync_session() as db:
        sess = create_session_sync(
            db, "e2e_test", "live", 10.0,
            {'symbols': ['BTC/USDT', 'ETH/USDT']}
        )
        session_id = sess.id

    # 3. Simule trading
    print("[3/5] Simulation de 30 cycles de trading...")
    pf = PersistentPortfolio(initial_capital=10.0, session_id=session_id)
    np.random.seed(42)

    btc_price = 60000
    eth_price = 3000

    for i in range(30):
        # Walk aléatoire des prix
        btc_price *= (1 + np.random.normal(0, 0.01))
        eth_price *= (1 + np.random.normal(0, 0.015))
        prices = {"BTC/USDT": btc_price, "ETH/USDT": eth_price}

        # Check stops
        pf.check_stops(prices)

        # Logge le régime
        regime = random.choice(['trending_bull', 'ranging_low_vol', 'volatile'])
        pf.log_regime("BTC/USDT", regime, btc_price)

        # Tente d'ouvrir une position aléatoirement
        if i % 5 == 0 and "BTC/USDT" not in pf.positions and pf.cash > 2:
            stop = btc_price * 0.97
            target = btc_price * 1.06
            pf.open_position(
                "BTC/USDT", btc_price, 2.5, "TestStrat",
                stop, target, confidence=0.7,
                timestamp=datetime.utcnow(),
                notes=f"regime={regime}"
            )

        # Tente de fermer aléatoirement
        if i % 7 == 0 and "BTC/USDT" in pf.positions:
            pf.close_position("BTC/USDT", btc_price, "signal")

        pf.snapshot(prices)

    # Ferme la session
    with get_sync_session() as db:
        end_session_sync(db, session_id)

    print(f"  Trades exécutés: {len(pf.trade_history)}")
    print(f"  Capital final: {pf.cash:.4f}")

    # 4. Vérifie via l'API
    print("\n[4/5] Vérification via l'API...")
    from fastapi.testclient import TestClient
    from api.server import app
    client = TestClient(app)

    r = client.get("/health")
    assert r.status_code == 200
    print(f"  /health             → OK")

    r = client.get(f"/sessions/{session_id}/summary")
    assert r.status_code == 200
    summary = r.json()
    print(f"  Summary             → equity={summary['current_equity']:.4f} "
          f"return={summary['total_return_pct']:+.2f}% "
          f"trades={summary['n_trades']} "
          f"DD={summary['max_drawdown_pct']:.2f}%")

    r = client.get(f"/sessions/{session_id}/trades")
    assert r.status_code == 200
    print(f"  Trades              → {len(r.json())} trades en DB")

    r = client.get(f"/sessions/{session_id}/equity")
    assert r.status_code == 200
    equity_curve = r.json()
    print(f"  Equity curve        → {len(equity_curve)} points")

    r = client.get(f"/sessions/{session_id}/events")
    assert r.status_code == 200
    print(f"  Events              → {len(r.json())} événements")

    r = client.get(f"/sessions/{session_id}/regimes")
    assert r.status_code == 200
    print(f"  Regimes             → {len(r.json())} snapshots de régime")

    r = client.get(f"/sessions/{session_id}/strategy-stats")
    assert r.status_code == 200
    stats = r.json()
    print(f"  Strategy stats      → {len(stats)} stratégies")
    for s in stats:
        print(f"     {s['strategy']:20s} trades={s['n_trades']:3d} "
              f"PnL={s['total_pnl']:+.4f} winrate={s['win_rate']:.0f}%")

    print("\n[5/5] ✅ Tous les tests passent !")
    print("="*70)
    print()
    print("Pour lancer le système :")
    print("  python start.py all")
    print()
    print("Puis ouvre http://localhost:8765/docs")
    print("="*70)


if __name__ == "__main__":
    main()
