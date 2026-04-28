# 🤖 Crypto Trading Agent — Phase 1 MVP

Agent de trading crypto multi-stratégies en **paper trading** (simulation, aucun argent réel).
Construit pour apprendre, expérimenter, et éventuellement déployer en réel **après plusieurs mois de validation**.

---

## ⚠️ À LIRE AVANT TOUT

Ce système est un **outil pédagogique et de recherche**, pas une machine à fric.

- Aucune stratégie de trading retail ne bat les pros sur le long terme de manière fiable.
- ~95% des traders crypto retail perdent de l'argent.
- **Un backtest qui marche bien NE GARANTIT PAS** que la stratégie marchera dans le futur.
- Avant de mettre 1€ réel, il faut **3-6 mois minimum** de paper trading positif.

L'objectif de ce projet : apprendre la finance quantitative, le ML appliqué, et avoir un projet portfolio costaud.

---

## 📦 Installation

```bash
# Une seule fois
pip install ccxt pandas numpy
```

Pas besoin de clé API Binance pour les données publiques (prix, volumes).
Une clé sera nécessaire SEULEMENT si un jour tu veux passer en réel (ce qui n'est pas le but ici).

---

## 🚀 Utilisation

### 1. Démo rapide (backtest 30 jours)
```bash
python main.py demo
```

### 2. Backtest complet (90 jours d'historique)
```bash
python main.py backtest
```

### 3. Paper trading en temps réel
```bash
python main.py live
```
Le bot va trader virtuellement en récupérant les prix réels toutes les minutes.
Ctrl+C pour arrêter — l'état est sauvegardé dans `agent_state.json`.

---

## 🧠 Architecture

```
data_fetcher.py   → Récupère les prix depuis Binance (CCXT)
indicators.py     → Calcule RSI, MACD, Bollinger, ATR, etc.
strategies.py     → 4 stratégies de trading qui décident BUY/SELL/HOLD
portfolio.py      → Gère le capital virtuel, positions, stop loss
backtest.py       → Simule sur historique + métriques de perf
paper_trading.py  → Trading temps réel + apprentissage adaptatif
main.py           → Point d'entrée (demo / backtest / live)
```

### Les 4 stratégies en parallèle

1. **Momentum** — suit la tendance (croisement EMA + RSI)
2. **Mean Reversion** — achète bas, vend haut (Bollinger + RSI extrêmes)
3. **Breakout** — cassures de range avec confirmation de volume
4. **MACD** — changements de momentum

Chaque stratégie est testée sur **6 cryptos** (BTC, ETH, SOL, BNB, XRP, ADA).

### Apprentissage adaptatif

En mode live, tous les 10 cycles, le bot évalue la performance récente de chaque stratégie et :
- ↑ augmente le poids des stratégies qui gagnent
- ↓ diminue le poids des stratégies qui perdent
- 🛑 désactive complètement celles avec un poids < 0.3

C'est une forme simple de **méta-apprentissage** (apprendre quelle stratégie utiliser).

### Risk management intégré

- **Stop loss à -3%** : sortie auto si la position perd 3%
- **Take profit à +6%** : sortie auto à +6% (ratio risk/reward 1:2)
- **Position sizing** : max 4 positions simultanées, capital divisé équitablement
- **Frais simulés** : 0.1% par trade (taux Binance standard)

---

## 📊 Métriques calculées

| Métrique | Ce que ça veut dire |
|----------|---------------------|
| **Total return** | Rendement total en % |
| **Win rate** | % de trades gagnants |
| **Profit factor** | Total des gains / total des pertes (>1.5 = bon) |
| **Sharpe ratio** | Rendement ajusté au risque (>1 = bon, >2 = excellent) |
| **Max drawdown** | Pire baisse temporaire du capital (proche de 0 = bon) |

---

## 🔮 Prochaines étapes (Phase 2 et 3)

### Phase 2
- [ ] **Dashboard React** pour visualiser les trades en temps réel
- [ ] **Modèle ML** (Random Forest ou XGBoost) qui apprend des patterns historiques
- [ ] **Walk-forward optimization** : ré-entraînement périodique
- [ ] **Stockage PostgreSQL** au lieu de JSON

### Phase 3
- [ ] **Données on-chain** (Glassnode API) : flux d'ETH, volumes exchanges
- [ ] **Sentiment analysis** Twitter/Reddit
- [ ] **Reinforcement Learning** (PPO) qui apprend à trader from scratch
- [ ] **Détection de régimes de marché** (bull / bear / sideways) pour adapter les stratégies

---

## 💡 Conseils pour bien apprendre

1. **Lis chaque fichier** — les commentaires sont en français et expliquent les concepts.
2. **Modifie les stratégies** — change les seuils RSI, les périodes des EMA, vois ce qui change.
3. **Compare les backtests** sur différentes périodes (bull market, bear market, sideways).
4. **Note tes hypothèses** avant de lancer un test — c'est comme ça que tu apprends.

---

## 📚 Ressources pour creuser

- **Livre** : *Advances in Financial Machine Learning* — Marcos López de Prado (la bible du domaine)
- **Cours gratuit** : *Algorithmic Trading* sur Coursera (Indian School of Business)
- **Communauté** : r/algotrading sur Reddit
- **Données** : Binance API (gratuit), CoinGecko (gratuit), Glassnode (payant mais excellent)
