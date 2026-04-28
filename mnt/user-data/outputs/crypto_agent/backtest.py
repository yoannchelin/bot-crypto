"""
backtest.py
============
Le backtesting consiste à simuler la stratégie sur des données historiques
pour voir comment elle aurait performé dans le passé.

⚠️ ATTENTION : un backtest qui marche bien dans le passé NE GARANTIT PAS
que la stratégie marchera dans le futur. C'est pour cette raison qu'on
utilise plusieurs stratégies en parallèle et qu'on les réévalue régulièrement.

Métriques calculées :
- Rendement total (%)
- Sharpe ratio (rendement ajusté au risque)
- Max drawdown (la pire perte temporaire)
- Win rate (% de trades gagnants)
- Profit factor (gains totaux / pertes totales)
"""

import pandas as pd
import numpy as np
from portfolio import Portfolio
from indicators import add_all_indicators


def run_backtest(data_dict, strategies, initial_capital=10.0, verbose=True):
    """
    Lance un backtest sur les données fournies.

    data_dict : { "BTC/USDT": DataFrame, "ETH/USDT": DataFrame, ... }
                où chaque DataFrame contient l'historique de la paire
    strategies : liste d'objets Strategy à tester en parallèle
    initial_capital : capital virtuel de départ

    On simule l'évolution bougie par bougie, en synchronisant toutes les paires.
    """
    # Préparer les indicateurs pour chaque paire
    prepared = {}
    for symbol, df in data_dict.items():
        prepared[symbol] = add_all_indicators(df)

    # Trouver l'index commun à toutes les paires (synchronisation temporelle)
    common_index = None
    for df in prepared.values():
        if common_index is None:
            common_index = df.index
        else:
            common_index = common_index.intersection(df.index)
    common_index = sorted(common_index)

    if len(common_index) < 50:
        print("⚠️  Pas assez de données communes entre les paires.")
        return None

    portfolio = Portfolio(initial_capital=initial_capital)

    # On parcourt chaque bougie dans l'ordre chronologique
    for i, ts in enumerate(common_index):
        if i < 50:  # On laisse un warm-up pour que les indicateurs soient calculés
            continue

        # Prix actuels de toutes les paires
        current_prices = {
            symbol: df.loc[ts, 'close']
            for symbol, df in prepared.items()
            if ts in df.index
        }

        # 1. Vérifier les stops sur les positions ouvertes
        portfolio.check_stops(current_prices, timestamp=ts)

        # 2. Pour chaque paire et chaque stratégie, demander un signal
        for symbol, df in prepared.items():
            if ts not in df.index:
                continue
            sub_df = df.loc[:ts]  # Données jusqu'à maintenant (pas de look-ahead!)

            for strategy in strategies:
                signal = strategy.signal(sub_df)
                price = current_prices[symbol]

                if signal == "BUY":
                    portfolio.open_position(
                        symbol, price, strategy.name,
                        current_prices, timestamp=ts
                    )
                elif signal == "SELL" and symbol in portfolio.positions:
                    # Seulement si la position appartient à cette stratégie
                    if portfolio.positions[symbol].strategy_name == strategy.name:
                        portfolio.close_position(symbol, price, "signal", timestamp=ts)

        # 3. Snapshot du capital
        portfolio.snapshot(current_prices, timestamp=ts)

    # Fermer toutes les positions restantes au prix final
    final_prices = {
        symbol: df.iloc[-1]['close']
        for symbol, df in prepared.items()
    }
    for symbol in list(portfolio.positions.keys()):
        portfolio.close_position(symbol, final_prices[symbol], "end_of_backtest")

    return analyze_performance(portfolio, verbose=verbose)


def analyze_performance(portfolio, verbose=True):
    """Calcule les métriques de performance pros."""

    if not portfolio.trade_history:
        if verbose:
            print("⚠️  Aucun trade exécuté pendant le backtest.")
        return {
            'total_return_pct': 0,
            'final_equity': portfolio.cash,
            'num_trades': 0,
        }

    trades_df = pd.DataFrame(portfolio.trade_history)
    equity_df = pd.DataFrame(portfolio.equity_history)

    # Rendement total
    final_equity = portfolio.cash + sum(
        pos.current_value(pos.entry_price) for pos in portfolio.positions.values()
    )
    total_return = (final_equity / portfolio.initial_capital - 1) * 100

    # Win rate
    wins = trades_df[trades_df['pnl'] > 0]
    losses = trades_df[trades_df['pnl'] <= 0]
    win_rate = len(wins) / len(trades_df) * 100 if len(trades_df) > 0 else 0

    # Profit factor
    total_wins = wins['pnl'].sum() if len(wins) > 0 else 0
    total_losses = abs(losses['pnl'].sum()) if len(losses) > 0 else 0
    profit_factor = total_wins / total_losses if total_losses > 0 else float('inf')

    # Sharpe ratio (sur les rendements de l'equity)
    if len(equity_df) > 1:
        equity_df['returns'] = equity_df['equity'].pct_change()
        sharpe = (
            equity_df['returns'].mean() / equity_df['returns'].std() * np.sqrt(365 * 24)
            if equity_df['returns'].std() > 0 else 0
        )
    else:
        sharpe = 0

    # Max drawdown : pire baisse depuis un sommet
    if len(equity_df) > 1:
        equity_df['cummax'] = equity_df['equity'].cummax()
        equity_df['drawdown'] = (equity_df['equity'] - equity_df['cummax']) / equity_df['cummax'] * 100
        max_drawdown = equity_df['drawdown'].min()
    else:
        max_drawdown = 0

    # Performance par stratégie
    strat_perf = trades_df.groupby('strategy').agg(
        trades=('pnl', 'count'),
        total_pnl=('pnl', 'sum'),
        avg_pnl=('pnl', 'mean'),
        win_rate=('pnl', lambda x: (x > 0).sum() / len(x) * 100),
    ).round(3)

    metrics = {
        'initial_capital': portfolio.initial_capital,
        'final_equity': round(final_equity, 4),
        'total_return_pct': round(total_return, 2),
        'num_trades': len(trades_df),
        'win_rate_pct': round(win_rate, 2),
        'profit_factor': round(profit_factor, 2),
        'sharpe_ratio': round(sharpe, 2),
        'max_drawdown_pct': round(max_drawdown, 2),
        'strategy_performance': strat_perf,
    }

    if verbose:
        print("\n" + "="*60)
        print("📈 RÉSULTATS DU BACKTEST")
        print("="*60)
        print(f"Capital initial      : {portfolio.initial_capital:.2f} €")
        print(f"Capital final        : {final_equity:.4f} €")
        print(f"Rendement total      : {total_return:+.2f} %")
        print(f"Nombre de trades     : {len(trades_df)}")
        print(f"Win rate             : {win_rate:.1f} %")
        print(f"Profit factor        : {profit_factor:.2f}")
        print(f"Sharpe ratio         : {sharpe:.2f}")
        print(f"Max drawdown         : {max_drawdown:.2f} %")
        print("\n📊 Performance par stratégie :")
        print(strat_perf)
        print("="*60)

    return metrics
