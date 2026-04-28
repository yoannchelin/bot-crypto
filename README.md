# 🤖 Quant Trading Agent v2.0 — Phase 2

Système de trading crypto **complet** avec dashboard temps réel, notifications mobile, base de données et données de marché enrichies.

> Phase 1 = le moteur de trading. Phase 2 = le **produit utilisable au quotidien**.

---

## 🎯 Ce qui est nouveau dans la Phase 2

| Composant | Description |
|-----------|-------------|
| 🗄️ **Base de données SQLite** | Toutes les données persistées (trades, positions, équity, événements) |
| 🌐 **API FastAPI** | 12 endpoints REST + WebSocket temps réel |
| 📊 **Dashboard PWA** | Interface web responsive style trading floor (mobile-friendly) |
| 📲 **Notifications Telegram** | Alertes mobile pour chaque trade, régime, circuit breaker |
| 📈 **Données enrichies** | Fear & Greed Index + Funding rates Binance (gratuits) |
| ✅ **Tests pytest** | 19 tests unitaires sur les composants critiques |

Tout marche en **local** sur ton PC. Pas besoin de VPS pour démarrer.

---

## ⚠️ AVERTISSEMENT IMPORTANT

Ce système reste un **outil pédagogique en paper trading**.

- 95% des bots de trading retail perdent de l'argent
- Avec 10€ réels sur Binance, le minimum d'ordre (5 USDT) rend le trading actif quasi-impossible
- Pour passer en réel, il faudra **3-6 mois de paper trading positif** avant de mettre **200€+ minimum**

Le but de la Phase 2 : t'offrir un produit complet pour **observer**, **comprendre**, et **apprendre** sans risque.

---

## 🚀 Démarrage rapide

### Installation
```bash
pip install ccxt pandas numpy scikit-learn scipy \
            fastapi 'uvicorn[standard]' sqlalchemy aiosqlite \
            pydantic httpx pytest

cd quant_v2
```

### Lancer le système complet
```bash
python start.py all
```
Ça lance :
- L'API FastAPI sur `http://localhost:8765`
- Le bot de trading en arrière-plan (qui écrit en DB)
- Le dashboard accessible directement à `http://localhost:8765`

**Ouvre `http://localhost:8765` dans ton navigateur.**

### Utiliser le dashboard sur mobile

1. Trouve l'IP locale de ton PC (`ipconfig` Windows / `ifconfig` Mac/Linux), ex: `192.168.1.42`
2. Modifie `config.py` :
   ```python
   class ApiConfig:
       host: str = "0.0.0.0"  # Au lieu de 127.0.0.1
   ```
3. Sur ton iPhone, ouvre Safari → `http://192.168.1.42:8765`
4. Partager → "Sur l'écran d'accueil" → ça crée une icône PWA

(Ton iPhone et ton PC doivent être sur le même WiFi.)

### Autres modes
```bash
python start.py api          # Juste l'API
python start.py bot          # Juste le bot
python start.py backtest 90  # Backtest 90 jours
python start.py demo         # Test offline
```

---

## 📲 Configurer Telegram (recommandé)

Permet de recevoir une notification mobile à chaque trade, changement de régime, circuit breaker.

### Créer le bot
1. Sur Telegram, parle à [@BotFather](https://t.me/BotFather)
2. `/newbot` → choisis un nom et un username
3. Récupère le **token** (genre `123456:ABC-DEF...`)

### Récupérer ton chat_id
1. Envoie un message à ton nouveau bot
2. Va sur `https://api.telegram.org/bot<TON_TOKEN>/getUpdates`
3. Cherche `"chat":{"id":XXXXX}` → c'est ton chat_id

### Configurer
```bash
export TELEGRAM_BOT_TOKEN="123456:ABC-DEF..."
export TELEGRAM_CHAT_ID="XXXXX"
```

(Ajoute-les dans `~/.bashrc` ou `~/.zshrc` pour qu'ils soient permanents.)

Si non configuré, le système passe en mode "test" — les notifications s'impriment juste dans le terminal.

### Notifications envoyées
- 🟢 BUY {symbole} — ouverture position
- ✅/❌ SELL {symbole} — fermeture position
- 🔄 Régime {symbole} change
- 🚨 CIRCUIT BREAKER (alerte critique)
- 📊 Résumé quotidien automatique
- 🚀/✅ Démarrage/arrêt de session

---

## 📊 Données enrichies (le edge)

### Fear & Greed Index
Indicateur de sentiment crypto (0 = panique → 100 = euphorie). Utilisé en **contrarian** :
- Score < 25 → on **augmente** la taille des positions de 50%
- Score > 80 → on **réduit** la taille des positions de 50%

Source : [alternative.me](https://alternative.me/crypto/fear-and-greed-index/) (gratuit, sans clé)

### Binance Funding Rates
Sur les contrats perpétuels, le funding indique si trop de monde est long ou short :
- Funding très positif → trop de longs → réduction taille
- Funding très négatif → trop de shorts → augmentation taille

Source : Binance Futures API (gratuit, sans clé)

---

## 🏗️ Architecture

```
quant_v2/
├── config.py                     # Tous les paramètres
│
├── # === PHASE 1 (moteur) ===
├── data.py, features.py, strategies.py, ml_model.py
├── ensemble.py, risk.py, portfolio.py, backtest.py
│
├── # === PHASE 2 (produit) ===
├── db/                           # Couche persistance
│   ├── models.py                 # 7 tables SQLAlchemy
│   ├── database.py               # Connexions sync/async
│   ├── repository.py             # Couche d'accès (CRUD)
│   └── persistent_portfolio.py   # Portfolio qui persiste auto
│
├── api/                          # API REST + WebSocket
│   ├── server.py
│   └── schemas.py
│
├── dashboard/
│   ├── index.html                # Dashboard standalone
│   └── manifest.json             # PWA manifest
│
├── notifications/                # Telegram
│   └── telegram_notifier.py
│
├── edge_data/                    # Sources externes
│   └── sources.py                # Fear&Greed, Funding rates
│
├── tests/
│   └── test_critical.py          # 19 tests pytest
│
├── live_db.py                    # Bot live (avec DB + notif + edge data)
├── start.py                      # Lanceur multi-mode
└── test_e2e.py                   # Test end-to-end pipeline
```

---

## 🧪 Tests

```bash
pytest tests/ -v
```

19 tests sur :
- Risk Manager : Kelly criterion, stops adaptatifs, circuit breakers
- Portfolio : ouvertures/fermetures, slippage, frais
- Database : persistence des sessions et trades

```bash
python test_e2e.py
```

Test end-to-end qui simule 30 cycles et vérifie via l'API.

---

## 🗄️ Schéma DB

| Table | Description |
|-------|-------------|
| `sessions` | Une session = un run du bot |
| `trades` | Historique complet des trades fermés |
| `positions` | Positions actuellement ouvertes |
| `equity_snapshots` | Capital total à chaque cycle |
| `events` | Log : régimes, circuit breakers, erreurs |
| `market_regimes` | Régime détecté par symbole |
| `strategy_weights` | Évolution des poids stratégies |

Tu peux aussi ouvrir `quant_agent.db` avec [DB Browser for SQLite](https://sqlitebrowser.org/) pour tes propres analyses.

---

## 📈 Workflow recommandé

1. **Configure Telegram** (5 min) — rend le mobile vraiment utile
2. **Lance le système** (`python start.py all`)
3. **Ouvre le dashboard** dans Safari iOS, ajoute à ton écran d'accueil
4. **Laisse tourner** quelques jours. Reviens regarder.
5. **Observe** quand le bot trade, ce qu'il préfère, ses régimes
6. **Modifie une stratégie**, relance, compare. C'est comme ça qu'on apprend.

---

## 🔮 Phase 3 (futur)

Quand tu seras prêt :
- Reinforcement Learning (agent qui apprend from scratch)
- Données on-chain Glassnode (payant)
- Sentiment Twitter/Reddit réel
- Optimisation hyperparamètres (Optuna)
- Migration Postgres
- Bridge vers exchange réel (CCXT live trading)

---

## 💬 Note finale

Tu as maintenant un système de trading crypto complet, observable, et utilisable au quotidien depuis ton téléphone.

**Ce qu'il fait bien :**
- Architecture propre, testée, extensible
- Beau dashboard temps réel
- Notifications mobile
- Données enrichies gratuites
- Stockage durable

**Ce qu'il ne fera pas tout seul :**
- Te rendre riche (statistiquement, non)
- Battre les hedge funds quants
- Garantir des gains

**Mais il fera ce qui compte** : te permettre d'apprendre la finance quantitative en pratique, en observant un vrai système qui réagit aux marchés réels. C'est un projet portfolio impressionnant pour ta carrière de growth partner future, et un outil d'apprentissage exceptionnel.

Bonne observation Yoann 🚀
