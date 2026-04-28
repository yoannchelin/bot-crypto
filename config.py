"""
config.py
==========
Configuration centrale du système Phase 2.
Tous les paramètres importants sont ici, avec des defaults raisonnables.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class TradingConfig:
    # === CAPITAL ===
    initial_capital: float = 500.0

    # === UNIVERS ===
    symbols: List[str] = field(default_factory=lambda: [
        "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT",
        "XRP/USDT", "ADA/USDT", "AVAX/USDT", "DOT/USDT",
    ])

    # === TIMEFRAMES ===
    primary_timeframe: str = "1h"
    higher_timeframe: str = "4h"
    lower_timeframe: str = "15m"

    # === FRAIS RÉALISTES ===
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005

    # === RISK MANAGEMENT ===
    max_positions: int = 4
    max_position_pct: float = 0.30
    max_correlation: float = 0.85
    atr_stop_multiplier: float = 2.5
    atr_target_multiplier: float = 5.0
    max_daily_loss_pct: float = 5.0
    max_drawdown_pct: float = 20.0

    # === KELLY ===
    kelly_fraction: float = 0.25

    # === ML ===
    ml_lookback: int = 500
    ml_retrain_every: int = 250
    ml_min_confidence: float = 0.55

    # === ADAPTATION ===
    strategy_eval_window: int = 30
    strategy_min_weight: float = 0.1
    strategy_max_weight: float = 2.0

    # === LIVE ===
    cycle_seconds: int = 300  # Cycle de paper trading toutes les 5 min


@dataclass
class StorageConfig:
    """Configuration du stockage de données."""
    # SQLite par défaut — facile, zéro config, suffisant pour un user
    # Pour migrer vers Postgres : changer en "postgresql+asyncpg://user:pass@host/db"
    database_url: str = "sqlite+aiosqlite:///./quant_agent.db"
    # Aussi disponible en synchrone pour les scripts (backtest, etc.)
    database_url_sync: str = "sqlite:///./quant_agent.db"


@dataclass
class ApiConfig:
    """Configuration du serveur FastAPI."""
    host: str = "127.0.0.1"
    port: int = 8765
    cors_origins: List[str] = field(default_factory=lambda: [
        "http://localhost:3000",  # Next.js dev
        "http://localhost:8765",  # API elle-même
    ])


# Instances globales
TRADING = TradingConfig()
STORAGE = StorageConfig()
API = ApiConfig()

# Compatibilité avec Phase 1 — le code existant utilise CONFIG
CONFIG = TRADING

# Chemin racine du projet
ROOT = Path(__file__).resolve().parent
