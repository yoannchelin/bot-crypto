"""
ml_model.py
============
Modèle de Machine Learning qui apprend à prédire si le prix va monter
ou descendre dans les N prochaines bougies.

Choix techniques :
- Gradient Boosting (équivalent simplifié de XGBoost via sklearn)
  → robuste, gère bien les features non-linéaires, peu d'overfitting
- Walk-forward training : on ré-entraîne au fur et à mesure
  → simule des conditions réelles, anti-overfitting
- Target : "le prix sera-t-il au-dessus dans 3 bougies ?" (classification binaire)
- Calibration de probabilités : on ne trade que quand la confiance est haute

⚠️ IMPORTANT : un modèle ML en trading n'est PAS magique. Il capture des
patterns subtils mais peut échouer drastiquement quand le marché change.
On l'utilise comme UN signal parmi d'autres, jamais seul.
"""

import warnings
warnings.filterwarnings('ignore')

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.calibration import CalibratedClassifierCV


# Features utilisées par le modèle (sous-ensemble des features disponibles)
ML_FEATURES = [
    'rsi_7', 'rsi_14', 'rsi_21',
    'macd_hist', 'macd_hist_change',
    'bb_position', 'bb_width',
    'atr_pct', 'realized_vol', 'parkinson_vol', 'vol_ratio',
    'price_vs_sma_20', 'price_vs_sma_50',
    'return_3', 'return_5', 'return_10', 'return_20',
    'volume_ratio', 'obv_change', 'mfi',
    'adx', 'hurst', 'autocorr_1', 'autocorr_5',
    'hl_range', 'close_position', 'gap',
]


class MLPredictor:
    """
    Prédit la probabilité que le prix monte de plus de X% dans les N prochaines bougies.
    """

    def __init__(self, lookahead: int = 3, threshold: float = 0.005):
        """
        lookahead : combien de bougies en avant on prédit
        threshold : seuil de "hausse significative" (0.5% par défaut)
        """
        self.lookahead = lookahead
        self.threshold = threshold
        self.model = None
        self.scaler = None
        self.feature_cols = None
        self.is_trained = False

    def make_target(self, df: pd.DataFrame) -> pd.Series:
        """
        Crée la variable cible : 1 si le prix monte de >threshold dans N bougies, 0 sinon.
        """
        future_return = df['close'].shift(-self.lookahead) / df['close'] - 1
        return (future_return > self.threshold).astype(int)

    def prepare_data(self, features_df: pd.DataFrame):
        """Prépare X et y pour l'entraînement."""
        # Features disponibles dans le df
        available = [c for c in ML_FEATURES if c in features_df.columns]
        self.feature_cols = available

        X = features_df[available].copy()
        y = self.make_target(features_df)

        # Aligne et nettoie
        valid = X.notna().all(axis=1) & y.notna()
        return X[valid], y[valid]

    def train(self, features_df: pd.DataFrame):
        """Entraîne le modèle sur l'historique fourni."""
        X, y = self.prepare_data(features_df)

        if len(X) < 100:
            return False  # Pas assez de données

        # Normalisation des features (important pour beaucoup de modèles)
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)

        # Gradient Boosting — moins de profondeur, moins d'estimateurs = plus rapide et moins d'overfit
        self.model = GradientBoostingClassifier(
            n_estimators=80,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.8,
            random_state=42,
        )
        self.model.fit(X_scaled, y)
        self.is_trained = True
        return True

    def predict_proba(self, features_row: pd.Series) -> float:
        """Retourne la probabilité que le prix monte."""
        if not self.is_trained:
            return 0.5

        x = features_row[self.feature_cols].values.reshape(1, -1)
        if np.isnan(x).any():
            return 0.5

        x_scaled = self.scaler.transform(x)
        proba = self.model.predict_proba(x_scaled)[0, 1]
        return float(proba)

    def signal(self, features_df: pd.DataFrame, min_confidence: float = 0.55):
        """
        Retourne un signal au format des stratégies.
        Confiance = écart par rapport à 50% × 2 (donc 70% de proba → confidence 0.4)
        """
        if not self.is_trained or len(features_df) == 0:
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'not_trained'}

        last = features_df.iloc[-1]
        if last[self.feature_cols].isna().any():
            return {'action': 'HOLD', 'confidence': 0, 'reason': 'nan_features'}

        proba_up = self.predict_proba(last)

        if proba_up >= min_confidence:
            confidence = (proba_up - 0.5) * 2
            return {'action': 'BUY', 'confidence': confidence, 'reason': f'ml_proba_{proba_up:.2f}'}
        elif proba_up <= (1 - min_confidence):
            confidence = (0.5 - proba_up) * 2
            return {'action': 'SELL', 'confidence': confidence, 'reason': f'ml_proba_{proba_up:.2f}'}

        return {'action': 'HOLD', 'confidence': 0, 'reason': f'ml_uncertain_{proba_up:.2f}'}

    def feature_importance(self) -> pd.Series:
        """Retourne l'importance des features (pour comprendre le modèle)."""
        if not self.is_trained:
            return pd.Series()
        return pd.Series(
            self.model.feature_importances_,
            index=self.feature_cols
        ).sort_values(ascending=False)
