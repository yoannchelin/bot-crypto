"""
paper_trading.py
=================
Le paper trading consiste à faire trader le bot sur les vrais prix en temps réel,
mais sans utiliser de vrai argent. C'est l'étape APRÈS le backtest pour valider
qu'une stratégie marche aussi en conditions réelles (qui sont différentes de
l'historique : latence, volume, news...).

⚠️ Quand le paper trading marche bien sur 3-6 MOIS minimum, alors et seulement
alors on peut éventuellement passer en réel. Avant, c'est suicidaire.

APPRENTISSAGE :
Le système calcule régulièrement la performance de chaque stratégie et désactive
automatiquement celles qui perdent de l'argent. Les stratégies survivantes
prennent une plus grosse part du capital. C'est un mécanisme darwinien simple
mais efficace.
"""

import time
import json
from datetime import datetime
from pathlib import Path

from data_fetcher import DataFetcher
from indicators import add_all_indicators
from strategies import ALL_STRATEGIES
from portfolio import Portfolio


class PaperTradingAgent:
    """
    Agent qui trade en temps réel avec capital virtuel.
    À chaque cycle :
    1. Récupère les nouvelles données
    2. Calcule les indicateurs
    3. Demande un signal à chaque stratégie active
    4. Exécute les trades virtuels
    5. Sauvegarde l'état pour reprendre plus tard
    """

    def __init__(
        self,
        symbols=("BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"),
        initial_capital=10.0,
        timeframe="15m",
        state_file="agent_state.json",
    ):
        self.symbols = list(symbols)
        self.timeframe = timeframe
        self.fetcher = DataFetcher()
        self.portfolio = Portfolio(initial_capital=initial_capital)
        self.strategies = list(ALL_STRATEGIES)
        # Poids initiaux : toutes les stratégies sont égales
        self.strategy_weights = {s.name: 1.0 for s in self.strategies}
        self.state_file = Path(state_file)
        self.cycle_count = 0

    def evaluate_strategies(self):
        """
        Méta-apprentissage : on regarde la performance récente de chaque stratégie
        et on ajuste leur poids. Les stratégies qui perdent voient leur poids
        baisser, celles qui gagnent voient leur poids monter.

        C'est une forme simple d'apprentissage par renforcement.
        """
        if len(self.portfolio.trade_history) < 10:
            return  # Pas assez de données pour évaluer

        import pandas as pd
        trades = pd.DataFrame(self.portfolio.trade_history)
        # On regarde uniquement les 30 derniers trades
        recent = trades.tail(30)

        for strat_name in self.strategy_weights.keys():
            strat_trades = recent[recent['strategy'] == strat_name]
            if len(strat_trades) < 3:
                continue

            avg_pnl_pct = strat_trades['pnl_pct'].mean()
            win_rate = (strat_trades['pnl'] > 0).sum() / len(strat_trades)

            # Score combiné : rendement moyen + win rate
            score = avg_pnl_pct * 0.5 + (win_rate - 0.5) * 100 * 0.5

            # On ajuste le poids progressivement (pas de changement brutal)
            old_weight = self.strategy_weights[strat_name]
            if score > 0:
                new_weight = min(2.0, old_weight * 1.1)
            else:
                new_weight = max(0.1, old_weight * 0.9)
            self.strategy_weights[strat_name] = new_weight

        print(f"🧠 Poids des stratégies ajustés : {self.strategy_weights}")

    def run_cycle(self):
        """Un cycle = une "tournée" de décisions sur toutes les paires."""
        self.cycle_count += 1
        print(f"\n🔄 Cycle #{self.cycle_count} — {datetime.now().strftime('%H:%M:%S')}")

        # 1. Récupérer les données fraîches
        data = self.fetcher.fetch_multiple(self.symbols, self.timeframe, limit=200)
        if not data:
            print("❌ Impossible de récupérer les données.")
            return

        # 2. Préparer les indicateurs
        prepared = {sym: add_all_indicators(df) for sym, df in data.items()}
        current_prices = {sym: df.iloc[-1]['close'] for sym, df in prepared.items()}

        # 3. Vérifier les stops sur positions ouvertes
        self.portfolio.check_stops(current_prices)

        # 4. Demander des signaux et exécuter
        for symbol, df in prepared.items():
            for strategy in self.strategies:
                # On skip les stratégies à faible poids (probabilistique)
                weight = self.strategy_weights.get(strategy.name, 1.0)
                if weight < 0.3:
                    continue

                signal = strategy.signal(df)
                price = current_prices[symbol]

                if signal == "BUY":
                    if self.portfolio.open_position(
                        symbol, price, strategy.name, current_prices
                    ):
                        print(f"  ✅ BUY {symbol} @ {price:.4f} ({strategy.name})")

                elif signal == "SELL" and symbol in self.portfolio.positions:
                    if self.portfolio.positions[symbol].strategy_name == strategy.name:
                        self.portfolio.close_position(symbol, price, "signal")
                        print(f"  💰 SELL {symbol} @ {price:.4f} ({strategy.name})")

        # 5. Snapshot du capital
        self.portfolio.snapshot(current_prices)
        equity = self.portfolio.total_equity(current_prices)
        return_pct = (equity / self.portfolio.initial_capital - 1) * 100
        print(f"  💼 Capital total : {equity:.4f} € ({return_pct:+.2f}%)")
        print(f"  📂 Positions ouvertes : {len(self.portfolio.positions)}")

        # 6. Apprentissage tous les 10 cycles
        if self.cycle_count % 10 == 0:
            self.evaluate_strategies()

        # 7. Sauvegarde
        self.save_state()

    def save_state(self):
        """Sauvegarde l'état pour pouvoir reprendre après un arrêt."""
        state = {
            'cycle_count': self.cycle_count,
            'cash': self.portfolio.cash,
            'strategy_weights': self.strategy_weights,
            'trade_history': [
                {**t, 'entry_time': str(t['entry_time']), 'exit_time': str(t['exit_time'])}
                for t in self.portfolio.trade_history
            ],
            'positions': {
                sym: {
                    'entry_price': p.entry_price,
                    'quantity': p.quantity,
                    'strategy': p.strategy_name,
                    'entry_time': str(p.entry_time),
                }
                for sym, p in self.portfolio.positions.items()
            },
        }
        self.state_file.write_text(json.dumps(state, indent=2, default=str))

    def run_forever(self, cycle_seconds=60):
        """
        Lance le bot en continu. À chaque cycle, attendre N secondes.
        Pour le timeframe 15m, un cycle toutes les 60s est suffisant
        (les bougies n'évoluent pas plus vite).
        """
        print(f"🚀 Agent démarré. Symboles : {self.symbols}, timeframe : {self.timeframe}")
        print(f"💰 Capital initial : {self.portfolio.initial_capital} €")
        print(f"⏱️  Cycle toutes les {cycle_seconds}s. Ctrl+C pour arrêter.\n")

        try:
            while True:
                self.run_cycle()
                time.sleep(cycle_seconds)
        except KeyboardInterrupt:
            print("\n\n👋 Arrêt demandé. État sauvegardé.")
            self.save_state()
