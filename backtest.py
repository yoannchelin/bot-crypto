"""
backtest.py
============
Backtester de niveau institutionnel.

Différences clés vs un backtest amateur :
1. WALK-FORWARD : on entraîne le ML uniquement sur le passé, jamais sur le futur
2. NO LOOK-AHEAD : à chaque bougie, on n'utilise QUE les données passées
3. SLIPPAGE + FRAIS RÉALISTES : on simule les coûts de transaction
4. RÉGIME-AWARE : les stratégies ne s'activent que dans leur régime
5. ENSEMBLE ADAPTATIF : les poids évoluent au cours du backtest
6. MÉTRIQUES PROS : Sharpe, Sortino, Calmar, max DD, profit factor

Le walk-forward est CRUCIAL : sans lui, on a un faux sens de sécurité.
"""

import numpy as np
import pandas as pd
from datetime import datetime

from features import build_features, label_market_regime
from portfolio import Portfolio
from risk import RiskManager
from ensemble import AdaptiveEnsemble
from ml_model import MLPredictor


def run_backtest(data_dict: dict, strategies: list, config,
                 use_ml: bool = True, verbose: bool = True) -> dict:
    """
    Lance un backtest walk-forward complet.
    """
    # === 1. PRÉPARATION ===
    if verbose:
        print("📊 Construction des features pour chaque paire...")

    # BTC sert de référence pour les features cross-asset
    btc_df = data_dict.get("BTC/USDT")

    prepared = {}
    regimes = {}
    for symbol, df in data_dict.items():
        feats = build_features(df, btc_df=btc_df if symbol != "BTC/USDT" else None)
        prepared[symbol] = feats
        regimes[symbol] = label_market_regime(feats)

    # Index temporel commun
    common_idx = None
    for df in prepared.values():
        common_idx = df.index if common_idx is None else common_idx.intersection(df.index)
    common_idx = sorted(common_idx)

    if len(common_idx) < 200:
        print("⚠️  Pas assez de données.")
        return None

    # === 2. INITIALISATION ===
    portfolio = Portfolio(
        initial_capital=config.initial_capital,
        fee_rate=config.fee_rate,
        slippage_rate=config.slippage_rate,
    )
    risk = RiskManager(config)

    # Un modèle ML par symbole (chaque crypto a sa dynamique propre)
    ml_models = {}
    if use_ml:
        for symbol in data_dict.keys():
            ml_models[symbol] = MLPredictor(lookahead=3, threshold=0.005)

    # Un ensemble par symbole (poids adaptés à chaque crypto)
    ensembles = {
        symbol: AdaptiveEnsemble(strategies, ml_models.get(symbol), config)
        for symbol in data_dict.keys()
    }

    # === 3. BOUCLE PRINCIPALE WALK-FORWARD ===
    warmup = 150
    last_ml_train = {sym: 0 for sym in data_dict.keys()}

    if verbose:
        print(f"🔄 Backtest sur {len(common_idx) - warmup} bougies...")

    for i, ts in enumerate(common_idx):
        if i < warmup:
            continue

        # Prix actuels
        prices = {sym: prepared[sym].loc[ts, 'close']
                  for sym in prepared.keys() if ts in prepared[sym].index}

        # 3.1. Vérifier les stops
        portfolio.check_stops(prices, timestamp=ts)

        # 3.2. Update circuit breakers
        equity = portfolio.total_equity(prices)
        risk.update_circuit_breakers(equity, current_time=ts)

        # 3.3. Pour chaque symbole, décider d'agir
        if not risk.is_circuit_broken:
            # Matrice de corrélation pour les filtres de risque
            corr_matrix = risk.compute_correlation_matrix(
                {s: prepared[s].loc[:ts] for s in prepared.keys()},
                window=50
            )

            for symbol in data_dict.keys():
                if ts not in prepared[symbol].index:
                    continue

                # Données disponibles JUSQU'À ts (pas de look-ahead)
                hist_features = prepared[symbol].loc[:ts]
                if len(hist_features) < warmup:
                    continue

                # Régime actuel
                current_regime = regimes[symbol].loc[ts]

                # === RÉ-ENTRAÎNEMENT ML (walk-forward) ===
                if use_ml and ml_models[symbol]:
                    if i - last_ml_train[symbol] >= config.ml_retrain_every:
                        train_data = hist_features.iloc[-config.ml_lookback:]
                        if len(train_data) >= 200:
                            ml_models[symbol].train(train_data)
                            last_ml_train[symbol] = i

                # === SIGNAL DE L'ENSEMBLE ===
                signal = ensembles[symbol].get_signal(hist_features, current_regime)
                price = prices[symbol]

                # === EXÉCUTION ===
                if signal['action'] == 'BUY':
                    # Risk check
                    can_open, reason = risk.can_open_position(
                        symbol, portfolio.positions, corr_matrix
                    )
                    if not can_open:
                        continue

                    # Position sizing : Kelly si on a des stats, sinon basique
                    win_prob, wlr = portfolio.kelly_inputs(
                        next(iter(signal['votes'].keys())) if signal['votes'] else 'unknown'
                    )
                    if win_prob and wlr:
                        size = risk.kelly_position_size(win_prob, wlr, portfolio.cash)
                    else:
                        size = risk.base_position_size(portfolio.cash, len(portfolio.positions))

                    # Ajuste par la confiance du signal
                    size *= signal['confidence']
                    if size < 1:
                        continue

                    # Stops adaptatifs basés sur ATR
                    atr_val = hist_features.iloc[-1]['atr']
                    if pd.isna(atr_val) or atr_val <= 0:
                        continue
                    stop, target = risk.compute_stops(price, atr_val, 'long')

                    # Stratégie dominante (pour attribution)
                    dominant_strat = max(
                        signal['votes'].items(),
                        key=lambda x: x[1].get('confidence', 0) if x[1]['action'] == 'BUY' else 0
                    )[0]

                    portfolio.open_position(
                        symbol, price, size,
                        strategy=dominant_strat,
                        stop=stop, target=target,
                        confidence=signal['confidence'],
                        timestamp=ts,
                        notes=f"regime={current_regime}"
                    )

                elif signal['action'] == 'SELL' and symbol in portfolio.positions:
                    portfolio.close_position(symbol, price, "signal", timestamp=ts)

        # 3.4. Snapshot
        portfolio.snapshot(prices, timestamp=ts)

        # 3.5. Update poids de l'ensemble (tous les 50 trades)
        if len(portfolio.trade_history) > 0 and len(portfolio.trade_history) % 50 == 0:
            for ens in ensembles.values():
                ens.update_weights(portfolio)

    # === 4. CLÔTURE ===
    final_prices = {sym: prepared[sym].iloc[-1]['close'] for sym in prepared.keys()}
    for sym in list(portfolio.positions.keys()):
        portfolio.close_position(sym, final_prices[sym], "end", timestamp=common_idx[-1])

    # === 5. ANALYSE ===
    return analyze_performance(portfolio, ensembles, verbose=verbose)


def analyze_performance(portfolio: Portfolio, ensembles: dict = None,
                        verbose: bool = True) -> dict:
    """Métriques de performance institutionnelles."""

    if not portfolio.trade_history:
        if verbose:
            print("⚠️  Aucun trade exécuté.")
        return {'num_trades': 0, 'final_equity': portfolio.cash}

    trades = pd.DataFrame(portfolio.trade_history)
    equity_df = pd.DataFrame(portfolio.equity_history)

    final_equity = portfolio.cash
    total_return = (final_equity / portfolio.initial_capital - 1) * 100

    # Win/loss
    wins = trades[trades['pnl'] > 0]
    losses = trades[trades['pnl'] <= 0]
    win_rate = len(wins) / len(trades) * 100 if len(trades) else 0

    # Profit factor
    gross_win = wins['pnl'].sum() if len(wins) else 0
    gross_loss = abs(losses['pnl'].sum()) if len(losses) else 0
    profit_factor = gross_win / gross_loss if gross_loss > 0 else float('inf')

    # Sharpe & Sortino
    if len(equity_df) > 1:
        equity_df['ret'] = equity_df['equity'].pct_change()
        rets = equity_df['ret'].dropna()
        if rets.std() > 0:
            sharpe = rets.mean() / rets.std() * np.sqrt(365 * 24)
        else:
            sharpe = 0
        # Sortino : ne pénalise que la volatilité à la baisse
        downside = rets[rets < 0]
        if len(downside) > 0 and downside.std() > 0:
            sortino = rets.mean() / downside.std() * np.sqrt(365 * 24)
        else:
            sortino = 0
    else:
        sharpe = sortino = 0

    # Max drawdown
    equity_df['cummax'] = equity_df['equity'].cummax()
    equity_df['dd'] = (equity_df['equity'] - equity_df['cummax']) / equity_df['cummax'] * 100
    max_dd = equity_df['dd'].min() if len(equity_df) > 0 else 0

    # Calmar : return annualisé / max DD
    n_days = (equity_df['timestamp'].iloc[-1] - equity_df['timestamp'].iloc[0]).days if len(equity_df) > 1 else 1
    annualized_return = total_return * 365 / max(n_days, 1)
    calmar = annualized_return / abs(max_dd) if max_dd < 0 else 0

    metrics = {
        'initial_capital': portfolio.initial_capital,
        'final_equity': round(final_equity, 4),
        'total_return_pct': round(total_return, 2),
        'annualized_return_pct': round(annualized_return, 2),
        'num_trades': len(trades),
        'win_rate_pct': round(win_rate, 2),
        'profit_factor': round(profit_factor, 2),
        'sharpe_ratio': round(sharpe, 2),
        'sortino_ratio': round(sortino, 2),
        'calmar_ratio': round(calmar, 2),
        'max_drawdown_pct': round(max_dd, 2),
        'avg_hold_hours': round(trades['hold_hours'].mean(), 1),
        'strategy_stats': portfolio.strategy_stats(),
    }

    if verbose:
        print("\n" + "="*70)
        print(" 📈 RÉSULTATS DU BACKTEST")
        print("="*70)
        print(f" Capital initial          : {portfolio.initial_capital:.2f}")
        print(f" Capital final            : {final_equity:.4f}")
        print(f" Rendement total          : {total_return:+.2f} %")
        print(f" Rendement annualisé      : {annualized_return:+.2f} %")
        print(f" Période                  : {n_days} jours")
        print()
        print(f" Trades                   : {len(trades)}")
        print(f" Win rate                 : {win_rate:.1f} %")
        print(f" Profit factor            : {profit_factor:.2f}")
        print(f" Avg hold time            : {trades['hold_hours'].mean():.1f}h")
        print()
        print(f" Sharpe ratio             : {sharpe:.2f}   {'✅' if sharpe > 1 else '⚠️ ' if sharpe > 0 else '❌'}")
        print(f" Sortino ratio            : {sortino:.2f}")
        print(f" Calmar ratio             : {calmar:.2f}")
        print(f" Max drawdown             : {max_dd:.2f} %  {'✅' if max_dd > -15 else '❌'}")
        print()
        print(" 📊 Performance par stratégie :")
        print(metrics['strategy_stats'])
        if ensembles:
            print("\n ⚖️  Poids finaux de l'ensemble (BTC/USDT) :")
            print(f"   {ensembles[list(ensembles.keys())[0]].get_weights_summary()}")
        print("="*70)

    return metrics
