"""
live_db.py
===========
Live agent v2 — persistance DB complète.

Différences vs Phase 1 :
- Crée une session dans la DB au démarrage
- Utilise PersistentPortfolio (chaque action écrite en DB)
- Logue chaque événement important (régime change, circuit breaker, retrain ML)
- Snapshot des poids des stratégies
- Snapshot des régimes à chaque cycle
- Arrêt propre via SIGINT (Ctrl+C)
"""

import time
import signal
import sys
from datetime import datetime, timedelta
from dataclasses import asdict

from config import TRADING
from data import DataLayer
from features import build_features, label_market_regime
from strategies import ALL_STRATEGIES
from ml_model import MLPredictor
from ensemble import AdaptiveEnsemble
from risk import RiskManager

from db import init_db_sync, get_sync_session
from db.repository import create_session_sync, end_session_sync, add_event_sync
from db.persistent_portfolio import PersistentPortfolio
from notifications import get_notifier
from edge_data import get_market_context


class LiveAgentDB:
    def __init__(self, config, session_name: str = None):
        init_db_sync()

        if session_name is None:
            session_name = f"live_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        with get_sync_session() as db:
            sess = create_session_sync(
                db, session_name, "live",
                config.initial_capital,
                {k: v for k, v in asdict(config).items() if not callable(v)},
            )
            self.session_id = sess.id
            print(f"✅ Session DB créée : ID={self.session_id} ({session_name})")

        self.config = config
        self.data_layer = DataLayer()
        self.portfolio = PersistentPortfolio(
            initial_capital=config.initial_capital,
            session_id=self.session_id,
            fee_rate=config.fee_rate,
            slippage_rate=config.slippage_rate,
        )
        self.risk = RiskManager(config)
        self.strategies = ALL_STRATEGIES

        self.ml_models = {sym: MLPredictor() for sym in config.symbols}
        self.ensembles = {
            sym: AdaptiveEnsemble(self.strategies, self.ml_models[sym], config)
            for sym in config.symbols
        }
        self.cycle_count = 0
        self.last_ml_train = {sym: 0 for sym in config.symbols}
        self.last_regime = {sym: None for sym in config.symbols}

        # Notifications Telegram
        self.notifier = get_notifier()
        self.last_daily_summary = datetime.utcnow()

        signal.signal(signal.SIGINT, self._shutdown)
        signal.signal(signal.SIGTERM, self._shutdown)

        # Notification de démarrage
        self.notifier.session_start(
            self.session_id, config.initial_capital, config.symbols
        )

    def _shutdown(self, *_):
        print("\n👋 Arrêt demandé. Fermeture de la session...")
        equity = self.portfolio.cash + sum(
            p.quantity * p.entry_price for p in self.portfolio.positions.values()
        )
        ret = (equity / self.portfolio.initial_capital - 1) * 100

        with get_sync_session() as db:
            end_session_sync(db, self.session_id)
            add_event_sync(
                db, self.session_id, "session_end",
                "Session arrêtée par l'utilisateur", severity="info",
            )

        self.notifier.session_end(
            self.session_id, equity, ret, len(self.portfolio.trade_history)
        )
        sys.exit(0)

    def run_cycle(self):
        self.cycle_count += 1
        now = datetime.now()
        print(f"\n{'═'*70}")
        print(f"🔄 Cycle #{self.cycle_count} — {now.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'═'*70}")

        # 0. Contexte global du marché (Fear & Greed, funding rates)
        # Cache 30 min → pas trop de calls
        try:
            market_ctx = get_market_context()
            risk_mult = market_ctx.get('global_risk_multiplier', 1.0)
            if market_ctx.get('fear_greed'):
                fg = market_ctx['fear_greed']
                print(f"  📊 Fear & Greed: {fg['value']} ({fg['classification']}) "
                      f"| Risk mult: {risk_mult:.2f}")
        except Exception as e:
            print(f"  ⚠️  Market context unavailable: {e}")
            risk_mult = 1.0

        # 1. Données
        try:
            data = self.data_layer.fetch_universe(
                self.config.symbols, self.config.primary_timeframe, days=90
            )
        except Exception as e:
            self.portfolio.log_event("data_error", f"Fetch error: {e}", severity="error")
            return

        data = {k: v for k, v in data.items() if v is not None and len(v) > 200}
        if not data:
            self.portfolio.log_event("data_error", "No data available", severity="error")
            return

        # 2. Features + régimes
        btc_df = data.get("BTC/USDT")
        prepared, regimes = {}, {}
        for sym, df in data.items():
            feats = build_features(df, btc_df=btc_df if sym != "BTC/USDT" else None)
            prepared[sym] = feats
            regimes[sym] = label_market_regime(feats)

        prices = {sym: df.iloc[-1]['close'] for sym, df in prepared.items()}

        # 3. Stops
        closed = self.portfolio.check_stops(prices)
        for trade in closed:
            print(f"  🛑 STOP: {trade['symbol']} {trade['reason']} "
                  f"PnL={trade['pnl_pct']:+.2f}%")
            self.notifier.trade_closed(
                trade['symbol'], trade['strategy'],
                trade['entry_price'], trade['exit_price'],
                trade['pnl'], trade['pnl_pct'],
                trade['reason'], trade.get('hold_hours', 0)
            )

        # 4. Circuit breakers
        equity = self.portfolio.total_equity(prices)
        prev_broken = self.risk.is_circuit_broken
        self.risk.update_circuit_breakers(equity)

        if self.risk.is_circuit_broken and not prev_broken:
            self.portfolio.log_event(
                "circuit_break", self.risk.circuit_break_reason,
                severity="error",
                details={'equity': equity},
            )
            self.notifier.circuit_breaker(
                self.risk.circuit_break_reason, equity
            )

        if self.risk.is_circuit_broken:
            print(f"🚨 CIRCUIT BREAKER : {self.risk.circuit_break_reason}")
            self.portfolio.snapshot(prices)
            return

        corr_matrix = self.risk.compute_correlation_matrix(data, window=50)

        # 5. Décisions par symbole
        for symbol in self.config.symbols:
            if symbol not in prepared:
                continue

            features_df = prepared[symbol]
            regime = regimes[symbol].iloc[-1]
            self.portfolio.log_regime(symbol, regime, prices[symbol])

            # Changement de régime → événement
            if self.last_regime[symbol] and self.last_regime[symbol] != regime:
                self.portfolio.log_event(
                    "regime_change",
                    f"{symbol}: {self.last_regime[symbol]} → {regime}",
                    severity="info", symbol=symbol,
                    details={'from': self.last_regime[symbol], 'to': regime},
                )
                self.notifier.regime_change(symbol, self.last_regime[symbol], regime)
            self.last_regime[symbol] = regime

            # ML retrain
            if self.cycle_count - self.last_ml_train[symbol] >= self.config.ml_retrain_every:
                if self.ml_models[symbol].train(features_df.iloc[-self.config.ml_lookback:]):
                    self.last_ml_train[symbol] = self.cycle_count
                    self.portfolio.log_event(
                        "ml_retrain", f"ML retrained for {symbol}",
                        severity="info", symbol=symbol,
                    )

            # Signal
            signal_dict = self.ensembles[symbol].get_signal(features_df, regime)
            price = prices[symbol]

            print(f"\n  {symbol}: {regime:20s} {signal_dict['action']:4s} "
                  f"conf={signal_dict['confidence']:.2f}")

            if signal_dict['action'] == 'BUY':
                can_open, reason = self.risk.can_open_position(
                    symbol, self.portfolio.positions, corr_matrix
                )
                if not can_open:
                    print(f"      ⏸️  {reason}")
                    continue

                votes = signal_dict.get('votes', {})
                buy_votes = {k: v for k, v in votes.items() if v.get('action') == 'BUY'}
                if not buy_votes:
                    continue
                dominant = max(buy_votes.items(),
                               key=lambda x: x[1].get('confidence', 0))[0]

                win_p, wlr = self.portfolio.kelly_inputs(dominant)
                if win_p and wlr:
                    size = self.risk.kelly_position_size(win_p, wlr, self.portfolio.cash)
                else:
                    size = self.risk.base_position_size(
                        self.portfolio.cash, len(self.portfolio.positions)
                    )
                size *= signal_dict['confidence']
                size *= risk_mult  # Ajuste selon le contexte global du marché
                if size < 1:
                    continue

                atr = features_df.iloc[-1]['atr']
                if not atr or atr <= 0:
                    continue
                stop, target = self.risk.compute_stops(price, atr, 'long')

                if self.portfolio.open_position(
                    symbol, price, size, dominant, stop, target,
                    confidence=signal_dict['confidence'],
                    notes=f"regime={regime}",
                ):
                    print(f"      ✅ BUY {size:.2f} @ {price:.4f} "
                          f"(stop={stop:.4f}, target={target:.4f})")
                    self.notifier.trade_opened(
                        symbol, dominant, price, size, stop, target,
                        signal_dict['confidence']
                    )

            elif signal_dict['action'] == 'SELL' and symbol in self.portfolio.positions:
                trade = self.portfolio.close_position(symbol, price, "signal")
                if trade:
                    print(f"      💰 SELL @ {price:.4f} PnL={trade['pnl_pct']:+.2f}%")
                    self.notifier.trade_closed(
                        trade['symbol'], trade['strategy'],
                        trade['entry_price'], trade['exit_price'],
                        trade['pnl'], trade['pnl_pct'],
                        trade['reason'], trade.get('hold_hours', 0)
                    )

        # 6. Snapshot final
        self.portfolio.snapshot(prices)
        equity = self.portfolio.total_equity(prices)
        ret = (equity / self.portfolio.initial_capital - 1) * 100
        print(f"\n  💼 Equity: {equity:.4f} ({ret:+.2f}%) | "
              f"Cash: {self.portfolio.cash:.4f} | "
              f"Pos: {len(self.portfolio.positions)} | "
              f"Trades: {len(self.portfolio.trade_history)}")

        # Résumé quotidien automatique
        if datetime.utcnow() - self.last_daily_summary > timedelta(hours=24):
            wins = sum(1 for t in self.portfolio.trade_history if t['pnl'] > 0)
            n = len(self.portfolio.trade_history)
            wr = (wins / n * 100) if n else 0
            dd = ((equity - self.risk.peak_equity) / self.risk.peak_equity * 100) if self.risk.peak_equity > 0 else 0
            self.notifier.daily_summary(equity, ret, n, wr, dd)
            self.last_daily_summary = datetime.utcnow()

        # 7. Update poids
        if self.cycle_count % 20 == 0 and len(self.portfolio.trade_history) > 30:
            for sym, ens in self.ensembles.items():
                ens.update_weights(self.portfolio)
                self.portfolio.log_weights(sym, ens.weights)

    def run_forever(self, cycle_seconds: int = None):
        cycle_seconds = cycle_seconds or self.config.cycle_seconds
        print(f"🚀 Agent démarré (session {self.session_id})")
        print(f"   Capital : {self.portfolio.initial_capital}")
        print(f"   Symboles : {self.config.symbols}")
        print(f"   Cycle : {cycle_seconds}s | Ctrl+C pour arrêter\n")

        while True:
            try:
                self.run_cycle()
            except Exception as e:
                import traceback
                tb = traceback.format_exc()
                print(f"❌ Erreur: {e}")
                self.portfolio.log_event(
                    "error", f"Cycle error: {e}",
                    severity="error", details={'traceback': tb},
                )
            time.sleep(cycle_seconds)


if __name__ == "__main__":
    agent = LiveAgentDB(TRADING)
    agent.run_forever()
