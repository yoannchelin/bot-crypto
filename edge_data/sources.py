"""
edge_data/sources.py
=====================
Sources de données alternatives qui apportent un edge au-dessus du retail :

1. Fear & Greed Index (alternative.me — GRATUIT)
   → Indicateur de sentiment marché, range 0-100 (extreme fear → extreme greed)
   → Contrarian signal : extreme fear = potentiel d'achat

2. Binance Funding Rates (Binance API — GRATUIT)
   → Sur les contrats perpétuels, le funding rate indique la position des traders
   → Funding très positif = trop de longs = potentiel de retournement baissier
   → Funding très négatif = trop de shorts = potentiel de retournement haussier

3. Binance Long/Short Ratio (Binance API — GRATUIT)
   → Ratio des positions long vs short des traders
   → Indicateur similaire au funding rate

Ces sources sont GRATUITES et ne nécessitent pas de clé API.
Pour Glassnode (on-chain), il faut un abonnement payant — non inclus ici.
"""

import time
import httpx
import pickle
from pathlib import Path
from typing import Optional


CACHE_DIR = Path.home() / ".quant_agent_cache" / "edge_data"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _cache_get(key: str, max_age_minutes: int = 60) -> Optional[dict]:
    """Cache simple disque-based pour ne pas spammer les APIs."""
    f = CACHE_DIR / f"{key}.pkl"
    if not f.exists():
        return None
    age_min = (time.time() - f.stat().st_mtime) / 60
    if age_min > max_age_minutes:
        return None
    try:
        return pickle.loads(f.read_bytes())
    except Exception:
        return None


def _cache_set(key: str, data):
    f = CACHE_DIR / f"{key}.pkl"
    f.write_bytes(pickle.dumps(data))


# ============================================================
# FEAR & GREED INDEX
# ============================================================

def fetch_fear_greed() -> Optional[dict]:
    """
    Récupère le Fear & Greed Index actuel et historique.
    Mis à jour 1× par jour, donc cache 6h suffit.

    Retourne :
    {
      'value': int (0-100),
      'classification': str ('Extreme Fear', 'Fear', 'Neutral', 'Greed', 'Extreme Greed'),
      'timestamp': iso str,
      'history_30d': [int, ...]  # 30 derniers jours
    }
    """
    cached = _cache_get("fear_greed", max_age_minutes=360)
    if cached:
        return cached

    try:
        # API gratuite alternative.me, pas de clé
        r = httpx.get("https://api.alternative.me/fng/?limit=30", timeout=10)
        if r.status_code != 200:
            return None
        raw = r.json()
        data = raw.get('data', [])
        if not data:
            return None

        latest = data[0]
        result = {
            'value': int(latest['value']),
            'classification': latest['value_classification'],
            'timestamp': latest['timestamp'],
            'history_30d': [int(d['value']) for d in data],
        }
        _cache_set("fear_greed", result)
        return result
    except Exception as e:
        print(f"⚠️  Fear & Greed fetch error: {e}")
        return None


def fear_greed_signal(value: int) -> dict:
    """
    Convertit un score F&G en signal contrarian.
    Extreme fear (< 25) → signal d'achat fort
    Extreme greed (> 75) → signal de prudence/sortie
    """
    if value < 20:
        return {'bias': 'strong_buy', 'multiplier': 1.5,
                'reason': f'Extreme Fear ({value}) — contrarian buy opportunity'}
    elif value < 35:
        return {'bias': 'buy', 'multiplier': 1.2,
                'reason': f'Fear ({value}) — favorable for entries'}
    elif value > 80:
        return {'bias': 'strong_caution', 'multiplier': 0.5,
                'reason': f'Extreme Greed ({value}) — high risk of correction'}
    elif value > 65:
        return {'bias': 'caution', 'multiplier': 0.8,
                'reason': f'Greed ({value}) — be selective'}
    return {'bias': 'neutral', 'multiplier': 1.0,
            'reason': f'Neutral ({value})'}


# ============================================================
# BINANCE FUNDING RATES
# ============================================================

def fetch_funding_rate(symbol: str = "BTCUSDT") -> Optional[dict]:
    """
    Funding rate du contrat perpétuel sur Binance Futures.

    Symbol format : "BTCUSDT" (sans le "/" du spot)

    Retourne :
    {
      'symbol': str,
      'funding_rate': float,  # ex 0.0001 = 0.01% par 8h
      'annualized_rate': float,  # extrapolation annuelle
      'timestamp': int
    }
    """
    cached = _cache_get(f"funding_{symbol}", max_age_minutes=30)
    if cached:
        return cached

    try:
        url = f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbol}"
        r = httpx.get(url, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
        rate = float(data['lastFundingRate'])
        result = {
            'symbol': symbol,
            'funding_rate': rate,
            'annualized_rate': rate * 3 * 365,  # 3 fundings par jour
            'timestamp': int(data['time']),
        }
        _cache_set(f"funding_{symbol}", result)
        return result
    except Exception as e:
        print(f"⚠️  Funding rate fetch error for {symbol}: {e}")
        return None


def funding_signal(rate: float) -> dict:
    """
    Interprète un funding rate.
    Funding très positif → trop de longs → potentiel de short squeeze à la baisse
    Funding très négatif → trop de shorts → potentiel de short squeeze à la hausse
    """
    annual = rate * 3 * 365
    if rate < -0.0005:  # < -0.05% per 8h
        return {'bias': 'bullish', 'multiplier': 1.3,
                'reason': f'Negative funding ({annual:.0%} APR) — shorts overcrowded'}
    elif rate > 0.001:  # > 0.1% per 8h
        return {'bias': 'bearish', 'multiplier': 0.6,
                'reason': f'High funding ({annual:.0%} APR) — longs overcrowded'}
    return {'bias': 'neutral', 'multiplier': 1.0,
            'reason': f'Funding normal ({annual:.0%} APR)'}


# ============================================================
# LONG/SHORT RATIO
# ============================================================

def fetch_long_short_ratio(symbol: str = "BTCUSDT", period: str = "1h") -> Optional[dict]:
    """
    Ratio long/short de tous les comptes Binance Futures pour un symbole.
    """
    cached = _cache_get(f"lsr_{symbol}_{period}", max_age_minutes=30)
    if cached:
        return cached

    try:
        url = f"https://fapi.binance.com/futures/data/globalLongShortAccountRatio"
        r = httpx.get(url, params={"symbol": symbol, "period": period, "limit": 1}, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
        if not data:
            return None
        latest = data[0]
        result = {
            'symbol': symbol,
            'long_short_ratio': float(latest['longShortRatio']),
            'long_account': float(latest['longAccount']),
            'short_account': float(latest['shortAccount']),
            'timestamp': int(latest['timestamp']),
        }
        _cache_set(f"lsr_{symbol}_{period}", result)
        return result
    except Exception as e:
        print(f"⚠️  L/S ratio error: {e}")
        return None


# ============================================================
# AGRÉGATEUR
# ============================================================

def get_market_context() -> dict:
    """
    Récupère tout le contexte de marché en un appel.
    À utiliser au début de chaque cycle pour avoir les conditions générales.
    """
    fg = fetch_fear_greed()
    btc_funding = fetch_funding_rate("BTCUSDT")
    btc_lsr = fetch_long_short_ratio("BTCUSDT", "1h")

    context = {
        'fear_greed': fg,
        'fear_greed_signal': fear_greed_signal(fg['value']) if fg else None,
        'btc_funding': btc_funding,
        'btc_funding_signal': funding_signal(btc_funding['funding_rate']) if btc_funding else None,
        'btc_lsr': btc_lsr,
    }

    # Multiplicateur global de risque (par rapport au scénario "neutre")
    multipliers = []
    if context['fear_greed_signal']:
        multipliers.append(context['fear_greed_signal']['multiplier'])
    if context['btc_funding_signal']:
        multipliers.append(context['btc_funding_signal']['multiplier'])

    if multipliers:
        # Moyenne géométrique des multiplicateurs
        prod = 1.0
        for m in multipliers:
            prod *= m
        context['global_risk_multiplier'] = prod ** (1.0 / len(multipliers))
    else:
        context['global_risk_multiplier'] = 1.0

    return context


if __name__ == "__main__":
    print("="*70)
    print("📊 MARKET CONTEXT")
    print("="*70)
    ctx = get_market_context()

    if ctx['fear_greed']:
        fg = ctx['fear_greed']
        print(f"\n😨 Fear & Greed: {fg['value']} ({fg['classification']})")
        print(f"   Signal: {ctx['fear_greed_signal']['reason']}")

    if ctx['btc_funding']:
        f = ctx['btc_funding']
        print(f"\n💰 BTC Funding: {f['funding_rate']*100:.4f}% ({f['annualized_rate']:.0%} APR)")
        print(f"   Signal: {ctx['btc_funding_signal']['reason']}")

    if ctx['btc_lsr']:
        l = ctx['btc_lsr']
        print(f"\n⚖️  BTC L/S Ratio: {l['long_short_ratio']:.2f} "
              f"({l['long_account']*100:.0f}% long / {l['short_account']*100:.0f}% short)")

    print(f"\n🎯 Global risk multiplier: {ctx['global_risk_multiplier']:.2f}")
    print("   (>1 = augmenter taille positions, <1 = réduire)")
