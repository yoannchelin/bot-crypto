"""
config.py
==========
Configuration centrale du système. Tous les paramètres importants ici.
Ça évite d'avoir des "magic numbers" dispersés dans le code.
"""

from dataclasses import dataclass, field
from typing import List


@dataclass
class TradingConfig:
    # === CAPITAL ===
    initial_capital: float = 10.0         # Capital de départ en EUR/USDT
    
    # === UNIVERS DE TRADING ===
    # Top cryptos par liquidité — spreads minimaux, slippage faible
    symbols: List[str] = field(default_factory=lambda: [
        "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT",
        "XRP/USDT", "ADA/USDT", "AVAX/USDT", "DOT/USDT",
    ])
    
    # === TIMEFRAMES ===
    # Multi-timeframe = plus de robustesse
    primary_timeframe: str = "1h"         # Décisions principales
    higher_timeframe: str = "4h"          # Confirmation tendance
    lower_timeframe: str = "15m"          # Timing d'entrée précis
    
    # === FRAIS RÉALISTES ===
    # Binance taker fee = 0.1%, on ajoute 0.05% de slippage estimé
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    
    # === RISK MANAGEMENT ===
    max_positions: int = 4                # Max positions simultanées
    max_position_pct: float = 0.30        # Max 30% du capital par position
    max_correlation: float = 0.85         # Évite trader 2 cryptos trop corrélées
    
    # Stop loss / take profit basés sur ATR (volatilité)
    atr_stop_multiplier: float = 2.5      # Stop = entry - 2.5 × ATR
    atr_target_multiplier: float = 5.0    # Target = entry + 5.0 × ATR (ratio 1:2)
    
    # Circuit breakers — coupe le bot si ça part en couille
    max_daily_loss_pct: float = 5.0       # Stop trading si -5% sur la journée
    max_drawdown_pct: float = 20.0        # Stop trading si -20% du peak
    
    # === KELLY CRITERION ===
    # Fraction de Kelly à utiliser (1.0 = Kelly complet = trop agressif)
    # Les pros utilisent 0.25-0.5 (Kelly fractionné)
    kelly_fraction: float = 0.25
    
    # === ML ===
    ml_lookback: int = 500                # Bougies pour l'entraînement
    ml_retrain_every: int = 250           # Réentraîner toutes les N nouvelles bougies (assez pour être adaptatif, pas trop pour éviter overfitting court-terme)
    ml_min_confidence: float = 0.55       # Confiance minimale pour trader
    
    # === ADAPTATION ===
    strategy_eval_window: int = 30        # Trades pour évaluer une stratégie
    strategy_min_weight: float = 0.1      # Poids minimal (jamais désactiver complètement)
    strategy_max_weight: float = 2.0      # Poids maximal


# Instance globale
CONFIG = TradingConfig()
