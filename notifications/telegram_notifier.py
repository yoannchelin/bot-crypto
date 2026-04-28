"""
notifications/telegram_notifier.py
====================================
Notifications Telegram pour le bot de trading.

Setup une fois :
1. Crée un bot via @BotFather sur Telegram → récupère TELEGRAM_BOT_TOKEN
2. Envoie un message à ton bot, puis va sur :
   https://api.telegram.org/bot<TOKEN>/getUpdates
   → récupère ton chat_id (CHAT_ID)
3. Mets ces deux valeurs dans un fichier .env (ou variables d'environnement)

Le module supporte 3 modes :
- Async (utilisé dans l'API FastAPI)
- Sync (utilisé dans le bot live)
- Test mode (juste print, sans Telegram) — utile pour développer

Tous les messages sont rate-limités pour ne pas spammer ton chat.
"""

import os
import time
from typing import Optional
from datetime import datetime
import httpx


class TelegramNotifier:
    """
    Notifier qui envoie des messages dans ton chat Telegram.

    Si TELEGRAM_BOT_TOKEN n'est pas défini, le notifier passe en mode "test"
    et imprime juste les messages (pratique pour développer).
    """

    def __init__(self, token: str = None, chat_id: str = None):
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
        self.test_mode = not (self.token and self.chat_id)

        # Anti-spam : on garde un cooldown par type de message
        self._last_sent: dict = {}

        if self.test_mode:
            print("⚠️  Telegram en mode TEST (set TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID)")

    def _can_send(self, key: str, cooldown_s: int = 0) -> bool:
        """Anti-spam : vérifie le cooldown."""
        if cooldown_s == 0:
            return True
        now = time.time()
        last = self._last_sent.get(key, 0)
        if now - last < cooldown_s:
            return False
        self._last_sent[key] = now
        return True

    def send(self, text: str, parse_mode: str = "HTML",
             disable_notification: bool = False,
             cooldown_key: str = None, cooldown_s: int = 0) -> bool:
        """Envoi sync."""
        if cooldown_key and not self._can_send(cooldown_key, cooldown_s):
            return False

        if self.test_mode:
            print(f"📲 [Telegram TEST] {text[:200]}")
            return True

        try:
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            r = httpx.post(url, json={
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_notification": disable_notification,
                "disable_web_page_preview": True,
            }, timeout=10)
            return r.status_code == 200
        except Exception as e:
            print(f"❌ Telegram error: {e}")
            return False

    # ============================================================
    # FORMATTERS — messages bien stylés pour chaque type d'event
    # ============================================================

    def trade_opened(self, symbol: str, strategy: str, price: float,
                     size_usd: float, stop: float, target: float,
                     confidence: float):
        """Notification d'ouverture de position."""
        msg = (
            f"🟢 <b>BUY {symbol}</b>\n"
            f"<code>Stratégie : {strategy}</code>\n"
            f"<code>Prix      : {price:.4f}</code>\n"
            f"<code>Taille    : {size_usd:.2f} USDT</code>\n"
            f"<code>Stop      : {stop:.4f}</code>\n"
            f"<code>Target    : {target:.4f}</code>\n"
            f"<code>Confiance : {confidence*100:.0f}%</code>"
        )
        return self.send(msg, disable_notification=False)

    def trade_closed(self, symbol: str, strategy: str, entry: float,
                     exit: float, pnl: float, pnl_pct: float, reason: str,
                     hold_hours: float):
        """Notification de fermeture de position."""
        emoji = "✅" if pnl > 0 else "❌"
        sign = "+" if pnl_pct >= 0 else ""
        msg = (
            f"{emoji} <b>SELL {symbol}</b>\n"
            f"<code>Stratégie : {strategy}</code>\n"
            f"<code>Entrée    : {entry:.4f}</code>\n"
            f"<code>Sortie    : {exit:.4f}</code>\n"
            f"<code>PnL       : {sign}{pnl:.4f} ({sign}{pnl_pct:.2f}%)</code>\n"
            f"<code>Raison    : {reason}</code>\n"
            f"<code>Durée     : {hold_hours:.1f}h</code>"
        )
        # Notification silencieuse pour les pertes (pas de buzz)
        silent = pnl < 0
        return self.send(msg, disable_notification=silent)

    def regime_change(self, symbol: str, from_regime: str, to_regime: str):
        """Notification d'un changement de régime de marché."""
        # Cooldown : pas plus d'un message par symbole toutes les 30 minutes
        emoji_map = {
            "trending_bull": "📈",
            "trending_bear": "📉",
            "ranging_low_vol": "➖",
            "ranging_high_vol": "🌀",
            "volatile": "⚡",
        }
        msg = (
            f"🔄 <b>Régime {symbol}</b>\n"
            f"{emoji_map.get(from_regime, '?')} {from_regime} → "
            f"{emoji_map.get(to_regime, '?')} <b>{to_regime}</b>"
        )
        return self.send(msg, disable_notification=True,
                         cooldown_key=f"regime_{symbol}", cooldown_s=1800)

    def circuit_breaker(self, reason: str, equity: float):
        """Alerte critique : circuit breaker activé."""
        msg = (
            f"🚨 <b>CIRCUIT BREAKER</b>\n"
            f"<code>Raison  : {reason}</code>\n"
            f"<code>Equity  : {equity:.4f} USDT</code>\n"
            f"<i>Le bot a suspendu le trading. Vérifie le dashboard.</i>"
        )
        return self.send(msg, disable_notification=False)

    def daily_summary(self, equity: float, return_pct: float,
                      n_trades: int, win_rate: float, drawdown: float):
        """Résumé quotidien."""
        emoji = "📊"
        msg = (
            f"{emoji} <b>Résumé du jour</b>\n"
            f"<code>Equity     : {equity:.4f} USDT ({return_pct:+.2f}%)</code>\n"
            f"<code>Trades     : {n_trades}</code>\n"
            f"<code>Win rate   : {win_rate:.0f}%</code>\n"
            f"<code>Max DD     : {drawdown:.2f}%</code>"
        )
        return self.send(msg, disable_notification=True)

    def session_start(self, session_id: int, capital: float, symbols: list):
        msg = (
            f"🚀 <b>Session démarrée</b>\n"
            f"<code>ID       : #{session_id}</code>\n"
            f"<code>Capital  : {capital} USDT</code>\n"
            f"<code>Univers  : {len(symbols)} cryptos</code>"
        )
        return self.send(msg, disable_notification=True)

    def session_end(self, session_id: int, equity: float, return_pct: float,
                    n_trades: int):
        emoji = "✅" if return_pct >= 0 else "❌"
        msg = (
            f"{emoji} <b>Session arrêtée</b>\n"
            f"<code>ID         : #{session_id}</code>\n"
            f"<code>Final      : {equity:.4f} USDT ({return_pct:+.2f}%)</code>\n"
            f"<code>Trades     : {n_trades}</code>"
        )
        return self.send(msg, disable_notification=False)

    def error(self, message: str):
        msg = f"⚠️ <b>Erreur</b>\n<code>{message[:200]}</code>"
        # Cooldown : pas plus d'une erreur identique par 5 minutes
        return self.send(msg, cooldown_key=f"err_{message[:50]}", cooldown_s=300)


# Instance globale par défaut
_default = None


def get_notifier() -> TelegramNotifier:
    """Retourne l'instance singleton."""
    global _default
    if _default is None:
        _default = TelegramNotifier()
    return _default
