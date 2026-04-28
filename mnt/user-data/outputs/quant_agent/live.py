"""
live.py
========
Paper trading en temps réel avec apprentissage continu.

À chaque cycle :
1. Récupère les dernières données pour toutes les paires
2. Construit features + détecte régime
3. Ré-entraîne le ML si nécessaire
4. Demande signal à l'ensemble pour chaque paire
5. Applique tous les filtres de risque
6. Exécute les trades virtuels
7. Update poids de l'ensemble selon performance récente
8. Sauvegarde l'état (reprend après redémarrage)

⚠️ Le code est en paper trading. Pour passer en réel, il faudrait :
- Ajouter des clés API
- Remplacer Portfolio par un wrapper d'ordres réels CCXT
- Tester encore plus longtemps
- Et même là, mes warnings restent valables : 95% des bots perdent.
"""

import time
import json
import pickle
from datetime import datetime
from pathlib import Path

from data import DataLayer
from features import build_features, label_market_regime
from strategies import ALL_STRATEGIES
from ml_model import MLPredictor
from ensemble import AdaptiveEnsemble
from portfolio import Portfolio
from risk import RiskManager


STATE_FILE = Path.home() / ".quant_agent_state.pkl"


class LiveAgent:
    def __init__(self, config):
        self.config = config
        self.data_layer = DataLayer()
        self.portfolio = Portfolio(
            initial_capital=config.initial_capital,
            fee_rate=config.fee_rate,
            slippage_rate=config.slippage_rate,
        )
        self.risk = RiskManager(config)
        self.strategies = ALL_STRATEGIES

        # ML par symbole + ensembles par symbole
        self.ml_models = {sym: MLPredictor() for sym in config.symbols}
        self.ensembles = {
            sym: AdaptiveEnsemble(self.strategies, self.ml_models[sym], config)
            for sym in config.symbols
        }
        self.cycle_count = 0
        self.last_ml_train = {sym: 0 for sym in config.symbols}

        self.load_state()

    def load_state(self):
        """Reprend l'état précédent si dispo."""
        if STATE_FILE.exists():
            try:
                state = pickle.loads(STATE_FILE.read_bytes())
                self.portfolio = state['portfolio']
                self.cycle_count = state['cycle_count']
                # Ensembles : on récupère juste les poids
                for sym, weights in state.get('ensemble_weights', {}).items():
                    if sym in self.ensembles:
                        self.ensembles[sym].weights = weights
                print(f"♻️  État repris : cycle {self.cycle_count}, "
                      f"capital {self.portfolio.cash:.2f}")
            except Exception as e:
                print(f"⚠️  Impossible de reprendre l'état : {e}")

    def save_state(self):
        state = {
            'portfolio': self.portfolio,
            'cycle_count': self.cycle_count,
            'ensemble_weights': {sym: e.weights for sym, e in self.ensembles.items()},
        }
        STATE_FILE.write_bytes(pickle.dumps(state))

    def run_cycle(self):
        self.cycle_count += 1
        now = datetime.now()
        print(f"\n{'═'*70}")
        print(f"🔄 Cycle #{self.cycle_count} — {now.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'═'*70}")

        # 1. Récupérer les données récentes (90j d'historique pour features stables)
        data = self.data_layer.fetch_universe(
            self.config.symbols, self.config.primary_timeframe, days=90
        )
        data = {k: v for k, v in data.items() if v is not None and len(v) > 200}
        if not data:
            print("❌ Pas de données disponibles.")
            return

        # 2. Construire features
        btc_df = data.get("BTC/USDT")
        prepared = {}
        regimes = {}
        for sym, df in data.items():
            feats = build_features(df, btc_df=btc_df if sym != "BTC/USDT" else None)
            prepared[sym] = feats
            regimes[sym] = label_market_regime(feats)

        # 3. Prix actuels
        prices = {sym: df.iloc[-1]['close'] for sym, df in prepared.items()}

        # 4. Vérifier les stops
        closed = self.portfolio.check_stops(prices)
        for trade in closed:
            print(f"  🛑 STOP: {trade['symbol']} {trade['reason']} "
                  f"PnL={trade['pnl_pct']:+.2f}%")

        # 5. Update circuit breakers
        equity = self.portfolio.total_equity(prices)
        self.risk.update_circuit_breakers(equity)
        if self.risk.is_circuit_broken:
            print(f"🚨 CIRCUIT BREAKER : {self.risk.circuit_break_reason}")
            print(f"   Trading suspendu. Equity = {equity:.4f}")
            self.portfolio.snapshot(prices)
            self.save_state()
            return

        # 6. Matrice de corrélation pour filtrage
        corr_matrix = self.risk.compute_correlation_matrix(data, window=50)

        # 7. Pour chaque symbole, décision
        for symbol in self.config.symbols:
            if symbol not in prepared:
                continue

            features_df = prepared[symbol]
            regime = regimes[symbol].iloc[-1]

            # Re-train ML si nécessaire
            if self.cycle_count - self.last_ml_train[symbol] >= self.config.ml_retrain_every:
                if self.ml_models[symbol].train(features_df.iloc[-self.config.ml_lookback:]):
                    self.last_ml_train[symbol] = self.cycle_count
                    print(f"  🧠 ML retrained: {symbol}")

            # Signal
            signal = self.ensembles[symbol].get_signal(features_df, regime)
            price = prices[symbol]

            # Logging du régime + signal
            print(f"\n  {symbol}: regime={regime:20s} signal={signal['action']:4s} "
                  f"conf={signal['confidence']:.2f} score={signal['weighted_score']:+.2f}")

            # Action
            if signal['action'] == 'BUY':
                can_open, reason = self.risk.can_open_position(
                    symbol, self.portfolio.positions, corr_matrix
                )
                if not can_open:
                    print(f"      ⏸️  {reason}")
                    continue

                # Sizing : Kelly si on a assez d'historique
                dominant = max(signal['votes'].items(),
                               key=lambda x: x[1]['confidence'] if x[1]['action'] == 'BUY' else 0)[0]
                win_p, wlr = self.portfolio.kelly_inputs(dominant)
                if win_p and wlr:
                    size = self.risk.kelly_position_size(win_p, wlr, self.portfolio.cash)
                    sizing_method = "Kelly"
                else:
                    size = self.risk.base_position_size(
                        self.portfolio.cash, len(self.portfolio.positions)
                    )
                    sizing_method = "base"

                size *= signal['confidence']
                if size < 1:
                    print(f"      ⏸️  Position size too small: {size:.2f}")
                    continue

                # Stops adaptatifs
                atr = features_df.iloc[-1]['atr']
                stop, target = self.risk.compute_stops(price, atr, 'long')

                if self.portfolio.open_position(
                    symbol, price, size, dominant, stop, target,
                    confidence=signal['confidence'], notes=f"regime={regime}"
                ):
                    print(f"      ✅ BUY {size:.2f} @ {price:.4f} "
                          f"({sizing_method}, stop={stop:.4f}, target={target:.4f})")

            elif signal['action'] == 'SELL' and symbol in self.portfolio.positions:
                trade = self.portfolio.close_position(symbol, price, "signal")
                if trade:
                    print(f"      💰 SELL @ {price:.4f} PnL={trade['pnl_pct']:+.2f}%")

        # 8. Snapshot
        self.portfolio.snapshot(prices)
        equity = self.portfolio.total_equity(prices)
        ret = (equity / self.portfolio.initial_capital - 1) * 100

        print(f"\n  💼 Equity: {equity:.4f} ({ret:+.2f}%) | "
              f"Cash: {self.portfolio.cash:.4f} | "
              f"Positions: {len(self.portfolio.positions)} | "
              f"Trades: {len(self.portfolio.trade_history)}")

        # 9. Update poids tous les 20 cycles
        if self.cycle_count % 20 == 0 and len(self.portfolio.trade_history) > 30:
            for ens in self.ensembles.values():
                ens.update_weights(self.portfolio)
            print(f"\n  ⚖️  Poids mis à jour : "
                  f"{self.ensembles[list(self.ensembles.keys())[0]].get_weights_summary()}")

        # 10. Save state
        self.save_state()

    def run_forever(self, cycle_seconds: int = 300):
        """Cycle toutes les N secondes (5 min par défaut pour timeframe 1h)."""
        print(f"🚀 Agent démarré.")
        print(f"   Capital : {self.portfolio.initial_capital}")
        print(f"   Symboles : {self.config.symbols}")
        print(f"   Cycle : {cycle_seconds}s")
        print(f"   Ctrl+C pour arrêter\n")

        try:
            while True:
                try:
                    self.run_cycle()
                except Exception as e:
                    print(f"❌ Erreur dans le cycle : {e}")
                    import traceback
                    traceback.print_exc()
                time.sleep(cycle_seconds)
        except KeyboardInterrupt:
            print("\n👋 Arrêt. État sauvegardé.")
            self.save_state()
            self._print_final_summary()

    def _print_final_summary(self):
        equity = self.portfolio.cash
        ret = (equity / self.portfolio.initial_capital - 1) * 100
        print(f"\n{'='*70}")
        print(f"📊 RÉSUMÉ FINAL")
        print(f"{'='*70}")
        print(f"  Cycles      : {self.cycle_count}")
        print(f"  Trades      : {len(self.portfolio.trade_history)}")
        print(f"  Capital     : {equity:.4f} ({ret:+.2f}%)")
        if self.portfolio.trade_history:
            print(f"\n  Stats par stratégie :")
            print(self.portfolio.strategy_stats())
