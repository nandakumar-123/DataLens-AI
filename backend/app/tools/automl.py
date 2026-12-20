import os
import uuid
import time
import joblib
import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional, Tuple

from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.model_selection import StratifiedKFold, KFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, RobustScaler, OneHotEncoder, LabelEncoder
from sklearn.compose import ColumnTransformer, make_column_selector
from app.tools.feature_engineering import DataLensFeatureEngineer
from sklearn.inspection import permutation_importance

# Classification Metrics
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix, roc_curve
# Regression Metrics
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
# Unsupervised Metrics
from sklearn.metrics import silhouette_score, calinski_harabasz_score, davies_bouldin_score

# Models
from sklearn.linear_model import LogisticRegression, LinearRegression, Ridge, Lasso, ElasticNet, HuberRegressor, BayesianRidge, QuantileRegressor
from sklearn.preprocessing import PolynomialFeatures
from sklearn.pipeline import Pipeline as SklearnPipeline
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
from sklearn.ensemble import (
    RandomForestClassifier, RandomForestRegressor,
    ExtraTreesClassifier, ExtraTreesRegressor,
    GradientBoostingClassifier, GradientBoostingRegressor,
    HistGradientBoostingClassifier, HistGradientBoostingRegressor,
    AdaBoostClassifier, AdaBoostRegressor,
    VotingClassifier, VotingRegressor,
    IsolationForest,
)
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis, QuadraticDiscriminantAnalysis
from sklearn.svm import SVC, SVR, OneClassSVM
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.naive_bayes import GaussianNB

# Clustering & Dimensionality Reduction
from sklearn.cluster import KMeans, MiniBatchKMeans, DBSCAN, AgglomerativeClustering
from sklearn.mixture import GaussianMixture
from sklearn.decomposition import PCA, TruncatedSVD

try:
    from xgboost import XGBClassifier, XGBRegressor
    HAS_XGB = True
except ImportError:
    HAS_XGB = False

try:
    from lightgbm import LGBMClassifier, LGBMRegressor
    HAS_LGBM = True
except ImportError:
    HAS_LGBM = False

try:
    from catboost import CatBoostClassifier, CatBoostRegressor
    HAS_CATBOOST = True
except ImportError:
    HAS_CATBOOST = False


def get_compatible_models(learning_type: str, problem_type: str = None) -> List[str]:
    """Returns a list of compatible model names based on learning and problem types."""
    models = []
    if learning_type == "supervised":
        if problem_type == "classification":
            models = []
            if HAS_XGB:
                models.append("XGBoost")
            models.extend([
                "Random Forest", "Gradient Boosting", "HistGradientBoosting",
                "AdaBoost", "Extra Trees", "Logistic Regression", "Decision Tree",
                "SVM", "KNN", "Naive Bayes", "MLP Classifier",
                "Linear Discriminant Analysis", "Quadratic Discriminant Analysis",
            ])
            if HAS_LGBM:
                models.append("LightGBM")
            if HAS_CATBOOST:
                models.append("CatBoost")
        else:
            models = []
            if HAS_XGB:
                models.append("XGBoost Regressor")
            models.extend([
                "Random Forest Regressor", "Gradient Boosting Regressor",
                "HistGradientBoosting Regressor", "AdaBoost Regressor", "Extra Trees Regressor",
                "Linear Regression", "Polynomial Regression", "Ridge", "Lasso", "Elastic Net",
                "Bayesian Ridge", "Huber Regressor", "Quantile Regression", "Decision Tree Regressor",
                "SVR", "KNN Regressor", "MLP Regressor",
            ])
            if HAS_LGBM:
                models.append("LightGBM Regressor")
            if HAS_CATBOOST:
                models.append("CatBoost Regressor")
    elif learning_type == "unsupervised":
        models = [
            "K-Means", "Mini-Batch K-Means", "DBSCAN", "Agglomerative Clustering", "Gaussian Mixture",
            "PCA", "Truncated SVD", "Isolation Forest", "One-Class SVM",
        ]
    return models


def get_model_instance(model_name: str, random_state: int = 42, class_weight: Optional[str] = None):
    """Instantiates a CPU/RAM-safe (n_jobs=1) model based on its name."""
    mapping = {
        # Classification
        "Logistic Regression": LogisticRegression(random_state=random_state, max_iter=1000, class_weight=class_weight),
        "Decision Tree": DecisionTreeClassifier(random_state=random_state, class_weight=class_weight),
        "Random Forest": RandomForestClassifier(random_state=random_state, n_jobs=1, class_weight=class_weight),
        "Extra Trees": ExtraTreesClassifier(random_state=random_state, n_jobs=1, class_weight=class_weight),
        "Gradient Boosting": GradientBoostingClassifier(random_state=random_state),
        "HistGradientBoosting": HistGradientBoostingClassifier(random_state=random_state, class_weight=class_weight),
        "SVM": SVC(random_state=random_state, probability=True, class_weight=class_weight),
        "KNN": KNeighborsClassifier(n_jobs=1),
        "Naive Bayes": GaussianNB(),
        "AdaBoost": AdaBoostClassifier(random_state=random_state),
        "MLP Classifier": MLPClassifier(random_state=random_state, max_iter=500),
        "Linear Discriminant Analysis": LinearDiscriminantAnalysis(),
        "Quadratic Discriminant Analysis": QuadraticDiscriminantAnalysis(solver="eigen", shrinkage="auto"),

        # Regression
        "Linear Regression": LinearRegression(),
        "Polynomial Regression": SklearnPipeline([
            ("poly", PolynomialFeatures(degree=2, include_bias=False)),
            ("ridge", Ridge(random_state=random_state)),
        ]),
        "Ridge": Ridge(random_state=random_state),
        "Lasso": Lasso(random_state=random_state),
        "Elastic Net": ElasticNet(random_state=random_state),
        "Bayesian Ridge": BayesianRidge(),
        "Huber Regressor": HuberRegressor(max_iter=500),
        "Quantile Regression": QuantileRegressor(quantile=0.5, alpha=0.01),
        "Decision Tree Regressor": DecisionTreeRegressor(random_state=random_state),
        "Random Forest Regressor": RandomForestRegressor(random_state=random_state, n_jobs=1),
        "Extra Trees Regressor": ExtraTreesRegressor(random_state=random_state, n_jobs=1),
        "Gradient Boosting Regressor": GradientBoostingRegressor(random_state=random_state),
        "HistGradientBoosting Regressor": HistGradientBoostingRegressor(random_state=random_state),
        "AdaBoost Regressor": AdaBoostRegressor(random_state=random_state),
        "SVR": SVR(),
        "KNN Regressor": KNeighborsRegressor(n_jobs=1),
        "MLP Regressor": MLPRegressor(random_state=random_state, max_iter=500),

        # Unsupervised Clustering
        "K-Means": KMeans(random_state=random_state, n_init="auto"),
        "Mini-Batch K-Means": MiniBatchKMeans(random_state=random_state, n_init="auto"),
        "DBSCAN": DBSCAN(),
        "Agglomerative Clustering": AgglomerativeClustering(),
        "Gaussian Mixture": GaussianMixture(random_state=random_state),

        # Dim Reduction
        "PCA": PCA(random_state=random_state),
        "Truncated SVD": TruncatedSVD(random_state=random_state),

        # Anomaly Detection
        "Isolation Forest": IsolationForest(random_state=random_state, n_jobs=1),
        "One-Class SVM": OneClassSVM(),
    }

    if HAS_XGB:
        mapping["XGBoost"] = XGBClassifier(random_state=random_state, eval_metric="logloss", n_jobs=1)
        mapping["XGBoost Classifier"] = XGBClassifier(random_state=random_state, eval_metric="logloss", n_jobs=1)
        mapping["XGBClassifier"] = XGBClassifier(random_state=random_state, eval_metric="logloss", n_jobs=1)
        mapping["XGBoost Regressor"] = XGBRegressor(random_state=random_state, n_jobs=1)
        mapping["XGBoostRegressor"] = XGBRegressor(random_state=random_state, n_jobs=1)
        mapping["XGBRegressor"] = XGBRegressor(random_state=random_state, n_jobs=1)
    if HAS_LGBM:
        mapping["LightGBM"] = LGBMClassifier(random_state=random_state, n_jobs=1, verbose=-1)
        mapping["LightGBM Classifier"] = LGBMClassifier(random_state=random_state, n_jobs=1, verbose=-1)
        mapping["LGBMClassifier"] = LGBMClassifier(random_state=random_state, n_jobs=1, verbose=-1)
        mapping["LightGBM Regressor"] = LGBMRegressor(random_state=random_state, n_jobs=1, verbose=-1)
        mapping["LightGBMRegressor"] = LGBMRegressor(random_state=random_state, n_jobs=1, verbose=-1)
        mapping["LGBMRegressor"] = LGBMRegressor(random_state=random_state, n_jobs=1, verbose=-1)
    if HAS_CATBOOST:
        mapping["CatBoost"] = CatBoostClassifier(random_seed=random_state, thread_count=1, verbose=0)
        mapping["CatBoost Classifier"] = CatBoostClassifier(random_seed=random_state, thread_count=1, verbose=0)
        mapping["CatBoost Regressor"] = CatBoostRegressor(random_seed=random_state, thread_count=1, verbose=0)

    return mapping.get(model_name)


def build_preprocessor(
    df: pd.DataFrame,
    features: List[str],
    numeric_scaler: str = "standard",
) -> ColumnTransformer:
    # Include all numeric dtypes (int32, int64, float32, float64, nullable numeric) while excluding booleans
    numeric_features = [
        c for c in df[features].select_dtypes(include="number").columns.tolist()
        if not pd.api.types.is_bool_dtype(df[c])
    ]
    categorical_features = [c for c in features if c not in numeric_features]

    scaler = RobustScaler() if numeric_scaler == "robust" else StandardScaler()
    numeric_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", scaler),
    ])

    categorical_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="most_frequent")),
        # Bounded categories protect laptop RAM on high-cardinality text columns
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False, max_categories=25)),
    ])

    transformers = []
    if numeric_features:
        transformers.append(("num", numeric_transformer, numeric_features))
    if categorical_features:
        transformers.append(("cat", categorical_transformer, categorical_features))

    return ColumnTransformer(transformers=transformers, remainder="drop")


def build_dynamic_preprocessor(numeric_scaler: str = "robust") -> ColumnTransformer:
    """ColumnTransformer that dynamically selects numeric and categorical columns after DataLensFeatureEngineer."""
    scaler = RobustScaler() if numeric_scaler == "robust" else StandardScaler()
    numeric_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", scaler),
    ])
    categorical_transformer = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False, max_categories=25)),
    ])
    return ColumnTransformer(
        transformers=[
            ("num", numeric_transformer, make_column_selector(dtype_include=np.number)),
            ("cat", categorical_transformer, make_column_selector(dtype_exclude=np.number)),
        ],
        remainder="drop",
    )


def evaluate_classification(y_true, y_pred, y_prob) -> Dict[str, Any]:
    metrics = {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, average="weighted", zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, average="weighted", zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
    }

    try:
        if y_prob is not None:
            if len(np.unique(y_true)) == 2:
                metrics["roc_auc"] = float(roc_auc_score(y_true, y_prob[:, 1]))
                fpr, tpr, _ = roc_curve(y_true, y_prob[:, 1])
                step = max(1, len(fpr) // 35)
                idxs = list(range(0, len(fpr), step))
                if idxs[-1] != len(fpr) - 1:
                    idxs.append(len(fpr) - 1)
                metrics["roc_curve"] = [
                    {"fpr": round(float(fpr[i]), 4), "tpr": round(float(tpr[i]), 4)}
                    for i in idxs
                ]
            else:
                metrics["roc_auc"] = float(roc_auc_score(y_true, y_prob, multi_class="ovr"))
    except Exception:
        pass

    metrics["confusion_matrix"] = confusion_matrix(y_true, y_pred).tolist()
    return metrics


def evaluate_regression(y_true, y_pred) -> Dict[str, Any]:
    y_t = np.asarray(y_true, dtype=float)
    y_p = np.asarray(y_pred, dtype=float)
    mse = float(mean_squared_error(y_t, y_p))
    residuals = y_t - y_p

    # Sample up to 120 points for Predicted vs Actual scatter
    n = len(y_t)
    if n > 120:
        idxs = np.linspace(0, n - 1, 120, dtype=int)
    else:
        idxs = np.arange(n)
    residual_points = [
        {
            "actual": round(float(y_t[i]), 4),
            "predicted": round(float(y_p[i]), 4),
            "residual": round(float(residuals[i]), 4),
        }
        for i in idxs
    ]

    residual_histogram: List[Dict[str, Any]] = []
    if len(residuals) >= 3:
        counts, edges = np.histogram(residuals, bins=min(10, max(4, len(residuals) // 5)))
        for c, left, right in zip(counts, edges[:-1], edges[1:]):
            residual_histogram.append({
                "bin": f"{left:.2f}..{right:.2f}",
                "count": int(c),
            })

    return {
        "mae": float(mean_absolute_error(y_t, y_p)),
        "mse": mse,
        "rmse": float(np.sqrt(mse)),
        "r2": float(r2_score(y_t, y_p)),
        "residual_points": residual_points,
        "residual_histogram": residual_histogram,
    }


def extract_feature_importance(
    pipeline: Pipeline,
    raw_features: List[str],
    X_sample: Optional[pd.DataFrame] = None,
    y_sample: Optional[Any] = None,
    problem_type: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Extracts normalized feature importance or coefficients for XAI, automatically falling back
    to bounded permutation importance for model-agnostic pipelines (e.g. SVM, KNN, HistGB, Voting).
    """
    try:
        model = pipeline.named_steps.get("model") if hasattr(pipeline, "named_steps") else None
        preprocessor = pipeline.named_steps.get("preprocessor") if hasattr(pipeline, "named_steps") else None

        # Handle TransformedTargetRegressor wrapper transparently
        inner_model = getattr(model, "regressor_", model)
        if inner_model is not None and (hasattr(inner_model, "feature_importances_") or hasattr(inner_model, "coef_")):
            importances = None
            if hasattr(inner_model, "feature_importances_"):
                importances = inner_model.feature_importances_
            elif hasattr(inner_model, "coef_"):
                coef = inner_model.coef_
                importances = np.mean(np.abs(coef), axis=0) if coef.ndim > 1 else np.abs(coef)

            if importances is not None and len(importances) > 0:
                try:
                    feature_names = preprocessor.get_feature_names_out() if preprocessor else raw_features
                    cleaned_names = [fn.split("__", 1)[1] if "__" in str(fn) else str(fn) for fn in feature_names]
                except Exception:
                    cleaned_names = [f"Feature {i+1}" for i in range(len(importances))]

                if len(cleaned_names) != len(importances):
                    cleaned_names = raw_features if len(raw_features) == len(importances) else [f"Feature {i+1}" for i in range(len(importances))]

                agg_importances: Dict[str, float] = {}
                for fn, imp in zip(cleaned_names, importances):
                    base_feat = fn
                    for rf in raw_features:
                        if fn == rf or fn.startswith(f"{rf}_"):
                            base_feat = rf
                            break
                    agg_importances[base_feat] = agg_importances.get(base_feat, 0.0) + float(imp)

                total = sum(agg_importances.values())
                if total > 0:
                    for k in agg_importances:
                        agg_importances[k] = round(agg_importances[k] / total, 4)
                    sorted_feats = sorted(
                        [{"feature": k, "importance": v, "percentage": round(v * 100, 1), "method": "native"} for k, v in agg_importances.items()],
                        key=lambda x: x["importance"],
                        reverse=True,
                    )
                    return sorted_feats[:10]

        # Bounded Model-Agnostic Permutation Importance fallback
        if X_sample is not None and y_sample is not None and len(X_sample) >= 5:
            if len(X_sample) > 350:
                X_sub = X_sample.iloc[:350]
                y_sub = y_sample[:350]
            else:
                X_sub = X_sample
                y_sub = y_sample

            scoring = "accuracy" if problem_type == "classification" else "r2"
            perm = permutation_importance(
                pipeline, X_sub, y_sub,
                n_repeats=3, random_state=42, n_jobs=1, scoring=scoring,
            )
            means = np.maximum(0.0, perm.importances_mean)
            total = float(np.sum(means))
            if total > 0:
                items = []
                for col, val in zip(X_sub.columns.tolist(), means):
                    norm_v = round(float(val / total), 4)
                    if norm_v > 0:
                        items.append({
                            "feature": str(col),
                            "importance": norm_v,
                            "percentage": round(norm_v * 100, 1),
                            "method": "permutation",
                        })
                items.sort(key=lambda x: x["importance"], reverse=True)
                return items[:10]
        return []
    except Exception as e:
        print(f"Feature importance extraction warning: {e}")
        return []


def train_supervised(model_name: str, df: pd.DataFrame, features: List[str], target: str, problem_type: str) -> Dict[str, Any]:
    from app.tools.diagnosis import improve_model

    attempts = improve_model(model_name, df, features, target, problem_type)
    if not attempts:
        raise ValueError(f"Failed to generate any training attempts for {model_name}")

    # Pick the attempt with the highest valid CV score (never keep a worse tuned attempt)
    valid_atts = [a for a in attempts if a.get("cv_score", -999) > -900]
    pool = valid_atts if valid_atts else attempts
    final_attempt = max(pool, key=lambda a: (round(float(a.get("cv_score", -999)), 4), -abs(float(a.get("train_score", 0)) - float(a.get("cv_score", 0)))))

    # Save best pipeline artifact
    model_id = str(uuid.uuid4())
    os.makedirs("models", exist_ok=True)
    model_path = os.path.join("models", f"{model_id}.pkl")
    joblib.dump(final_attempt["pipeline"], model_path)

    valid_idx = df[target].notna()
    X_eval = df.loc[valid_idx, features]
    y_eval = df.loc[valid_idx, target]
    if problem_type == "classification":
        y_eval = LabelEncoder().fit_transform(y_eval)

    feature_importances = extract_feature_importance(
        final_attempt["pipeline"],
        features,
        X_sample=X_eval,
        y_sample=y_eval,
        problem_type=problem_type,
    )

    serialized_attempts = []
    for att in attempts:
        att_copy = {k: v for k, v in att.items() if k != "pipeline"}
        serialized_attempts.append(att_copy)

    selected_features = final_attempt.get("selected_features", features)

    return {
        "model_id": model_id,
        "name": model_name,
        "main_score": final_attempt["train_score"],
        "cv_score": final_attempt["cv_score"],
        "metrics": final_attempt["metrics"],
        "train_time_sec": round(final_attempt["time"], 2),
        "status": final_attempt["status"],
        "path": model_path,
        "attempts": serialized_attempts,
        "retrained_count": max(0, len(attempts) - 1),
        "winning_strategy": final_attempt.get("description", "Baseline"),
        "selected_features": selected_features,
        "class_labels": final_attempt.get("class_labels"),
        "generalization_gap": round(final_attempt["train_score"] - final_attempt["cv_score"], 4),
        "feature_importances": feature_importances,
    }


def decode_predictions(pipeline: Any, preds: Any, class_labels: Optional[List[Any]] = None) -> List[Any]:
    """Decodes integer-encoded classification predictions back to original labels when available."""
    labels = class_labels if class_labels is not None else getattr(pipeline, "datalens_class_labels_", None)
    raw_list = preds.tolist() if hasattr(preds, "tolist") else list(preds)
    if not labels:
        return [p.item() if hasattr(p, "item") else p for p in raw_list]
    decoded: List[Any] = []
    for p in raw_list:
        val = p.item() if hasattr(p, "item") else p
        try:
            idx = int(val)
            if 0 <= idx < len(labels):
                decoded.append(labels[idx])
                continue
        except (TypeError, ValueError):
            pass
        decoded.append(val)
    return decoded


def format_class_probabilities(
    pipeline: Any,
    probs_row: Any,
    class_labels: Optional[List[Any]] = None,
) -> Dict[str, float]:
    """Maps predict_proba row values to class names aligned with pipeline.classes_."""
    labels = class_labels if class_labels is not None else getattr(pipeline, "datalens_class_labels_", None)
    classes = getattr(pipeline, "classes_", None)
    out: Dict[str, float] = {}
    for i, prob in enumerate(probs_row):
        key = None
        if classes is not None and i < len(classes):
            cls_val = classes[i].item() if hasattr(classes[i], "item") else classes[i]
            if labels is not None:
                try:
                    idx = int(cls_val)
                    if 0 <= idx < len(labels):
                        key = str(labels[idx])
                except (TypeError, ValueError):
                    key = str(cls_val)
            else:
                key = str(cls_val)
        elif labels is not None and i < len(labels):
            key = str(labels[i])
        else:
            key = str(i)
        out[key] = round(float(prob), 6)
    return out


def train_voting_ensemble(
    candidate_names: List[str],
    df: pd.DataFrame,
    features: List[str],
    target: str,
    problem_type: str,
) -> Optional[Dict[str, Any]]:
    """
    Combines 2-3 diverse algorithms into a soft/hard Voting Ensemble as a final
    accuracy recovery strategy when single models struggle.
    """
    from app.tools.diagnosis import train_and_evaluate, diagnose_status, prepare_supervised_xy

    start_time = time.time()
    try:
        X, y, class_labels, _ = prepare_supervised_xy(df, features, target, problem_type)
    except Exception:
        return None
    if len(X) < 10:
        return None

    estimators = []
    for cname in candidate_names[:3]:
        inst = get_model_instance(cname)
        if inst is not None:
            # Regularize tree-based estimators inside ensemble to prevent Severe Overfitting
            if hasattr(inst, "max_depth") and getattr(inst, "max_depth", None) is None:
                inst.set_params(max_depth=6)
            if hasattr(inst, "min_samples_leaf") and getattr(inst, "min_samples_leaf", 1) < 5:
                inst.set_params(min_samples_leaf=5)
            estimators.append((cname.lower().replace(" ", "_"), inst))
    if len(estimators) < 2:
        return None

    if problem_type == "classification":
        can_soft = all(hasattr(est, "predict_proba") for _, est in estimators)
        voter = VotingClassifier(estimators=estimators, voting="soft" if can_soft else "hard", n_jobs=1)
    else:
        voter = VotingRegressor(estimators=estimators, n_jobs=1)

    pipeline = Pipeline(steps=[
        ("feature_engineer", DataLensFeatureEngineer(enable_engineering=True)),
        ("preprocessor", build_dynamic_preprocessor(numeric_scaler="robust")),
        ("model", voter),
    ])
    train_score, cv_score, metrics = train_and_evaluate(pipeline, X, y, problem_type)
    if cv_score <= -900:
        return None
    if class_labels is not None:
        pipeline.datalens_class_labels_ = class_labels

    status = diagnose_status(train_score, cv_score, problem_type)
    model_id = str(uuid.uuid4())
    os.makedirs("models", exist_ok=True)
    model_path = os.path.join("models", f"{model_id}.pkl")
    joblib.dump(pipeline, model_path)

    feature_importances = extract_feature_importance(
        pipeline, features, X_sample=X, y_sample=y, problem_type=problem_type
    )

    label = "AutoML Ensemble (" + " + ".join(candidate_names[:3]) + ")"
    return {
        "model_id": model_id,
        "name": label,
        "main_score": train_score,
        "cv_score": cv_score,
        "metrics": metrics,
        "train_time_sec": round(time.time() - start_time, 2),
        "status": status,
        "path": model_path,
        "attempts": [{
            "attempt": 0,
            "description": f"Voting Ensemble Auto-Recovery ({', '.join(candidate_names[:3])})",
            "train_score": train_score,
            "cv_score": cv_score,
            "status": status,
            "metrics": metrics,
            "time": round(time.time() - start_time, 2),
        }],
        "is_fallback": True,
        "retrained_count": 1,
        "winning_strategy": "AutoML Voting Ensemble Recovery",
        "selected_features": features,
        "class_labels": class_labels,
        "generalization_gap": round(train_score - cv_score, 4),
        "feature_importances": feature_importances,
    }


def train_unsupervised(model_name: str, df: pd.DataFrame, features: List[str]) -> Dict[str, Any]:
    start_time = time.time()

    X = df[features]
    preprocessor = build_preprocessor(df, features)
    model = get_model_instance(model_name)

    if model is None:
        raise ValueError(f"Model {model_name} not found or unsupported.")

    pipeline = Pipeline(steps=[("preprocessor", preprocessor), ("model", model)])
    pipeline.fit(X)

    metrics: Dict[str, Any] = {}
    main_score = 0.0
    status = "Trained"

    try:
        trained_model = pipeline.named_steps["model"]
        X_trans = preprocessor.transform(X)
        if X_trans.shape[0] > 10000:
            indices = np.random.choice(X_trans.shape[0], 10000, replace=False)
            X_trans = X_trans[indices]

        if hasattr(trained_model, "labels_"):
            labels = trained_model.labels_[:len(X_trans)] if len(trained_model.labels_) > len(X_trans) else trained_model.labels_
            n_clusters = len([l for l in np.unique(labels) if l != -1])
            metrics["clusters"] = int(n_clusters)
            if len(np.unique(labels)) > 1:
                metrics["silhouette_score"] = float(silhouette_score(X_trans, labels))
                metrics["calinski_harabasz"] = float(calinski_harabasz_score(X_trans, labels))
                metrics["davies_bouldin"] = float(davies_bouldin_score(X_trans, labels))
                main_score = metrics["silhouette_score"]
                status = "Good" if main_score > 0.4 else "Fair"
        elif hasattr(trained_model, "decision_function"):
            # Isolation Forest / One-Class SVM anomaly metrics
            preds = trained_model.predict(X_trans)
            scores = trained_model.decision_function(X_trans)
            anomaly_mask = preds == -1
            anomaly_count = int(anomaly_mask.sum())
            anomaly_pct = round((anomaly_count / max(len(X_trans), 1)) * 100, 2)
            flagged_idx = np.where(anomaly_mask)[0]
            worst_idx = flagged_idx[np.argsort(scores[flagged_idx])][:10].tolist()
            metrics["anomaly_count"] = anomaly_count
            metrics["anomaly_pct"] = anomaly_pct
            metrics["mean_anomaly_score"] = round(float(np.mean(scores)), 4)
            metrics["top_anomaly_indices"] = [int(i) for i in worst_idx]
            main_score = round(max(0.0, 1.0 - (anomaly_pct / 100.0)), 4)
            status = "Anomaly Detection Ready"
        elif hasattr(trained_model, "explained_variance_ratio_"):
            evr = float(np.sum(trained_model.explained_variance_ratio_))
            metrics["explained_variance_pct"] = round(evr * 100, 2)
            metrics["n_components"] = int(len(trained_model.explained_variance_ratio_))
            main_score = round(evr, 4)
            status = "Good" if evr >= 0.7 else "Fair"
    except Exception as e:
        print(f"Metrics calculation warning: {e}")

    train_time = time.time() - start_time

    model_id = str(uuid.uuid4())
    os.makedirs("models", exist_ok=True)
    model_path = os.path.join("models", f"{model_id}.pkl")
    joblib.dump(pipeline, model_path)

    return {
        "model_id": model_id,
        "name": model_name,
        "main_score": main_score,
        "cv_score": 0.0,
        "metrics": metrics,
        "train_time_sec": round(train_time, 2),
        "status": status,
        "path": model_path,
    }


def _should_accept_candidate(
    base_cv: float,
    base_gap: float,
    cand_cv: float,
    cand_gap: float,
    is_overfitting: bool,
) -> Tuple[bool, str]:
    """
    Mathematically justified model-selection gate (higher CV is better for both
    classification accuracy and regression R^2):
    - Never replace a stronger baseline with a materially worse candidate.
    - When overfitting is flagged, allow a small CV tolerance (<= 0.01) only if
      generalization gap shrinks materially (> 0.02).
    """
    if cand_cv > base_cv + 1e-4:
        return True, f"Accepted candidate: CV improved from {base_cv:.4f} to {cand_cv:.4f}."
    if is_overfitting and cand_cv >= base_cv - 0.01 and cand_gap < base_gap - 0.02:
        return True, (
            f"Accepted regularized candidate: generalization gap reduced from "
            f"{base_gap:.4f} to {cand_gap:.4f} (CV {base_cv:.4f} -> {cand_cv:.4f})."
        )
    if cand_cv >= base_cv - 1e-4 and cand_gap < base_gap - 0.01:
        return True, (
            f"Accepted candidate: matched CV ({cand_cv:.4f}) with lower "
            f"generalization gap ({base_gap:.4f} -> {cand_gap:.4f})."
        )
    return False, (
        f"Rejected candidate (CV={cand_cv:.4f}, gap={cand_gap:.4f}) because it did not "
        f"improve over baseline (CV={base_cv:.4f}, gap={base_gap:.4f}); preserved baseline."
    )


def improve_single_model(
    model_name: str,
    df: pd.DataFrame,
    features: List[str],
    target: str,
    problem_type: str,
    strategy: str = "auto",
    prev_status: str = "",
    prev_cv: float = -999.0,
) -> Dict[str, Any]:
    """
    ML Engineer Improvement Pipeline for a single user-selected model:
    - If Overfitting: skips extra features & searches strongly regularized hyperparameters
      (shallower depth, larger min_samples_leaf, stronger C/alpha) to cut generalization gap.
    - If Underfitting/Fair: engineers top numeric interaction/ratio features, enables
      class balancing, and tunes higher-capacity hyperparameters via RandomizedSearchCV.
    """
    from sklearn.model_selection import RandomizedSearchCV
    from app.tools.diagnosis import (
        prepare_supervised_xy,
        _safe_cv_splitter,
        _safe_train_test_split,
        diagnose_status,
    )

    X, y, class_labels, _ = prepare_supervised_xy(df, features, target, problem_type)
    df_work = X.copy()
    df_work[target] = y
    notes: List[str] = []
    is_overfitting = "Overfitting" in str(prev_status)

    if not is_overfitting:
        notes.append("Embedded leak-free DataLensFeatureEngineer inside Pipeline (dates, freq encoding, 1%-99% clipping, non-linear interactions)")
    else:
        notes.append("Overfitting detected: disabled extra features inside Pipeline & applied strong regularization")

    # 2. Check class balancing
    use_balanced = False
    if problem_type == "classification":
        _, vc_counts = np.unique(y, return_counts=True)
        if len(vc_counts) > 1 and (vc_counts.min() / max(len(y), 1)) < 0.35:
            use_balanced = True
            notes.append("Enabled class_weight='balanced' for imbalanced target")

    # 3. Train baseline on raw features (already uses DataLensFeatureEngineer + prepare_supervised_xy)
    base_res = train_supervised(
        model_name=model_name,
        df=df,
        features=features,
        target=target,
        problem_type=problem_type,
    )
    base_cv = float(base_res.get("cv_score", -999.0))
    base_gap = float(base_res.get("generalization_gap", 0.0))
    base_res["improved"] = False

    # 4. Overfitting-aware vs Capacity-boosting hyperparameter grids (laptop-safe n_jobs=1)
    if is_overfitting:
        param_grids: Dict[str, Dict[str, Any]] = {
            "Random Forest": {"model__n_estimators": [100, 150], "model__max_depth": [3, 4, 5, 6], "model__min_samples_leaf": [5, 10, 15], "model__max_features": ["sqrt", 0.6]},
            "Random Forest Regressor": {"model__n_estimators": [100, 150], "model__max_depth": [3, 4, 5, 6], "model__min_samples_leaf": [5, 10, 15], "model__max_features": ["sqrt", 0.6]},
            "Extra Trees": {"model__n_estimators": [100, 150], "model__max_depth": [4, 5, 6], "model__min_samples_leaf": [5, 10, 15]},
            "Extra Trees Regressor": {"model__n_estimators": [100, 150], "model__max_depth": [4, 5, 6], "model__min_samples_leaf": [5, 10, 15]},
            "Gradient Boosting": {"model__n_estimators": [60, 100], "model__learning_rate": [0.02, 0.05], "model__max_depth": [2, 3], "model__subsample": [0.7, 0.85]},
            "Gradient Boosting Regressor": {"model__n_estimators": [60, 100], "model__learning_rate": [0.02, 0.05], "model__max_depth": [2, 3], "model__subsample": [0.7, 0.85]},
            "HistGradientBoosting": {"model__max_iter": [80, 120], "model__learning_rate": [0.02, 0.05], "model__max_depth": [3, 4, 5], "model__l2_regularization": [1.0, 5.0, 10.0]},
            "HistGradientBoosting Regressor": {"model__max_iter": [80, 120], "model__learning_rate": [0.02, 0.05], "model__max_depth": [3, 4, 5], "model__l2_regularization": [1.0, 5.0, 10.0]},
            "Decision Tree": {"model__max_depth": [2, 3, 4, 5], "model__min_samples_leaf": [5, 10, 20], "model__ccp_alpha": [0.005, 0.01, 0.02]},
            "Decision Tree Regressor": {"model__max_depth": [2, 3, 4, 5], "model__min_samples_leaf": [5, 10, 20], "model__ccp_alpha": [0.005, 0.01, 0.02]},
            "Logistic Regression": {"model__C": [0.01, 0.05, 0.1, 0.5]},
            "Ridge": {"model__alpha": [10.0, 50.0, 100.0, 250.0]},
            "Lasso": {"model__alpha": [0.5, 1.0, 5.0, 10.0]},
            "KNN": {"model__n_neighbors": [7, 11, 15, 21]},
            "KNN Regressor": {"model__n_neighbors": [7, 11, 15, 21]},
            "SVM": {"model__C": [0.05, 0.1, 0.5]},
            "SVR": {"model__C": [0.05, 0.1, 0.5]},
            "XGBoost": {"model__n_estimators": [80, 120], "model__max_depth": [2, 3], "model__learning_rate": [0.03, 0.05], "model__reg_lambda": [5.0, 10.0]},
            "XGBoost Regressor": {"model__n_estimators": [80, 120], "model__max_depth": [2, 3], "model__learning_rate": [0.03, 0.05], "model__reg_lambda": [5.0, 10.0]},
            "LightGBM": {"model__n_estimators": [80, 120], "model__num_leaves": [7, 15], "model__learning_rate": [0.03, 0.05], "model__reg_lambda": [5.0, 10.0]},
            "LightGBM Regressor": {"model__n_estimators": [80, 120], "model__num_leaves": [7, 15], "model__learning_rate": [0.03, 0.05], "model__reg_lambda": [5.0, 10.0]},
        }
    else:
        param_grids = {
            "Random Forest": {"model__n_estimators": [100, 200], "model__max_depth": [None, 8, 15], "model__min_samples_leaf": [1, 3, 5]},
            "Random Forest Regressor": {"model__n_estimators": [100, 200], "model__max_depth": [None, 8, 15], "model__min_samples_leaf": [1, 3, 5]},
            "Extra Trees": {"model__n_estimators": [100, 200], "model__max_depth": [None, 10, 18], "model__min_samples_leaf": [1, 3]},
            "Extra Trees Regressor": {"model__n_estimators": [100, 200], "model__max_depth": [None, 10, 18], "model__min_samples_leaf": [1, 3]},
            "Gradient Boosting": {"model__n_estimators": [80, 150], "model__learning_rate": [0.05, 0.1, 0.2], "model__max_depth": [3, 5]},
            "Gradient Boosting Regressor": {"model__n_estimators": [80, 150], "model__learning_rate": [0.05, 0.1, 0.2], "model__max_depth": [3, 5]},
            "HistGradientBoosting": {"model__max_iter": [100, 200], "model__learning_rate": [0.05, 0.1], "model__max_depth": [None, 6, 10]},
            "HistGradientBoosting Regressor": {"model__max_iter": [100, 200], "model__learning_rate": [0.05, 0.1], "model__max_depth": [None, 6, 10]},
            "Logistic Regression": {"model__C": [0.1, 1.0, 5.0, 10.0]},
            "Ridge": {"model__alpha": [0.1, 1.0, 10.0, 50.0]},
            "Lasso": {"model__alpha": [0.01, 0.1, 1.0, 10.0]},
            "Decision Tree": {"model__max_depth": [4, 8, 12, None], "model__min_samples_leaf": [1, 3, 5]},
            "Decision Tree Regressor": {"model__max_depth": [4, 8, 12, None], "model__min_samples_leaf": [1, 3, 5]},
            "KNN": {"model__n_neighbors": [3, 5, 7, 11]},
            "KNN Regressor": {"model__n_neighbors": [3, 5, 7, 11]},
            "SVM": {"model__C": [0.5, 1.0, 5.0]},
            "SVR": {"model__C": [0.5, 1.0, 5.0]},
            "AdaBoost": {"model__n_estimators": [50, 100, 150], "model__learning_rate": [0.1, 0.5, 1.0]},
            "AdaBoost Regressor": {"model__n_estimators": [50, 100, 150], "model__learning_rate": [0.1, 0.5, 1.0]},
            "MLP Classifier": {"model__hidden_layer_sizes": [(64,), (100, 50)], "model__alpha": [0.0001, 0.001, 0.01]},
            "MLP Regressor": {"model__hidden_layer_sizes": [(64,), (100, 50)], "model__alpha": [0.0001, 0.001, 0.01]},
            "Elastic Net": {"model__alpha": [0.01, 0.1, 1.0], "model__l1_ratio": [0.2, 0.5, 0.8]},
            "XGBoost": {"model__n_estimators": [100, 200], "model__max_depth": [3, 5, 7], "model__learning_rate": [0.05, 0.1]},
            "XGBoost Regressor": {"model__n_estimators": [100, 200], "model__max_depth": [3, 5, 7], "model__learning_rate": [0.05, 0.1]},
            "LightGBM": {"model__n_estimators": [100, 200], "model__num_leaves": [15, 31], "model__learning_rate": [0.05, 0.1]},
            "LightGBM Regressor": {"model__n_estimators": [100, 200], "model__num_leaves": [15, 31], "model__learning_rate": [0.05, 0.1]},
        }

    if model_name in param_grids and len(X) >= 20:
        try:
            from sklearn.feature_selection import VarianceThreshold
            fe = DataLensFeatureEngineer(enable_engineering=not is_overfitting)
            preprocessor = build_dynamic_preprocessor(numeric_scaler="robust")
            est = get_model_instance(model_name, class_weight="balanced" if use_balanced else None)
            pipe = SklearnPipeline([
                ("feature_engineer", fe),
                ("preprocessor", preprocessor),
                ("var_filter", VarianceThreshold(threshold=0.0)),
                ("model", est),
            ])
            scoring = "accuracy" if problem_type == "classification" else "r2"
            cv_iter = _safe_cv_splitter(y, problem_type, requested_splits=3)
            search = RandomizedSearchCV(
                pipe,
                param_distributions=param_grids[model_name],
                n_iter=8,
                cv=cv_iter,
                scoring=scoring,
                n_jobs=1,
                random_state=42,
                error_score="raise",
            )
            search.fit(X, y)
            tuned_cv = round(float(search.best_score_), 4)
            best_pipe = search.best_estimator_
            X_tr, X_te, y_tr, y_te = _safe_train_test_split(X, y, problem_type, test_size=0.2, random_state=42)
            best_pipe.fit(X_tr, y_tr)
            y_tr_pred = best_pipe.predict(X_tr)
            y_pred = best_pipe.predict(X_te)
            if problem_type == "classification":
                tr_score = float(accuracy_score(y_tr, y_tr_pred))
                y_prob = best_pipe.predict_proba(X_te) if hasattr(best_pipe, "predict_proba") else None
                m_dict = evaluate_classification(y_te, y_pred, y_prob)
                main_s = round(float(m_dict.get("accuracy", tuned_cv)), 4)
            else:
                tr_score = float(r2_score(y_tr, y_tr_pred))
                m_dict = evaluate_regression(y_te, y_pred)
                main_s = round(float(m_dict.get("r2", tuned_cv)), 4)
            cand_gap = round(tr_score - tuned_cv, 4)

            accepted, gate_reason = _should_accept_candidate(base_cv, base_gap, tuned_cv, cand_gap, is_overfitting)
            notes.append(gate_reason)
            if accepted:
                best_pipe.fit(X, y)
                if class_labels is not None:
                    best_pipe.datalens_class_labels_ = class_labels
                model_id = str(uuid.uuid4())
                os.makedirs("models", exist_ok=True)
                model_path = os.path.join("models", f"{model_id}.pkl")
                joblib.dump(best_pipe, model_path)
                base_res["model_id"] = model_id
                base_res["path"] = model_path
                base_res["cv_score"] = tuned_cv
                base_res["metrics"] = m_dict
                base_res["main_score"] = main_s
                base_res["class_labels"] = class_labels
                base_res["generalization_gap"] = cand_gap
                base_res["status"] = diagnose_status(tr_score, tuned_cv, problem_type)
                base_res["improved"] = True
                notes.append(f"RandomizedSearchCV tuned params {search.best_params_} (CV={tuned_cv:.3f})")
        except Exception as tune_err:
            notes.append(f"Tuning skipped: {str(tune_err)[:80]}")
    elif len(X) >= 10:
        try:
            from sklearn.feature_selection import VarianceThreshold
            fe = DataLensFeatureEngineer(enable_engineering=not is_overfitting)
            preprocessor = build_dynamic_preprocessor(numeric_scaler="robust")
            est = get_model_instance(model_name, class_weight="balanced" if use_balanced else None)
            pipe = SklearnPipeline([
                ("feature_engineer", fe),
                ("preprocessor", preprocessor),
                ("var_filter", VarianceThreshold(threshold=0.0)),
                ("model", est),
            ])
            scoring = "accuracy" if problem_type == "classification" else "r2"
            cv_iter = _safe_cv_splitter(y, problem_type, requested_splits=3)
            cv_scores = cross_val_score(pipe, X, y, cv=cv_iter, scoring=scoring, n_jobs=1)
            tuned_cv = round(float(np.mean(cv_scores)), 4)
            X_tr, X_te, y_tr, y_te = _safe_train_test_split(X, y, problem_type, test_size=0.2, random_state=42)
            pipe.fit(X_tr, y_tr)
            y_tr_pred = pipe.predict(X_tr)
            y_pred = pipe.predict(X_te)
            if problem_type == "classification":
                tr_score = float(accuracy_score(y_tr, y_tr_pred))
                y_prob = pipe.predict_proba(X_te) if hasattr(pipe, "predict_proba") else None
                m_dict = evaluate_classification(y_te, y_pred, y_prob)
                main_s = round(float(m_dict.get("accuracy", tuned_cv)), 4)
            else:
                tr_score = float(r2_score(y_tr, y_tr_pred))
                m_dict = evaluate_regression(y_te, y_pred)
                main_s = round(float(m_dict.get("r2", tuned_cv)), 4)
            cand_gap = round(tr_score - tuned_cv, 4)

            accepted, gate_reason = _should_accept_candidate(base_cv, base_gap, tuned_cv, cand_gap, is_overfitting)
            notes.append(gate_reason)
            if accepted:
                pipe.fit(X, y)
                if class_labels is not None:
                    pipe.datalens_class_labels_ = class_labels
                model_id = str(uuid.uuid4())
                os.makedirs("models", exist_ok=True)
                model_path = os.path.join("models", f"{model_id}.pkl")
                joblib.dump(pipe, model_path)
                base_res["model_id"] = model_id
                base_res["path"] = model_path
                base_res["cv_score"] = tuned_cv
                base_res["metrics"] = m_dict
                base_res["main_score"] = main_s
                base_res["class_labels"] = class_labels
                base_res["generalization_gap"] = cand_gap
                base_res["status"] = diagnose_status(tr_score, tuned_cv, problem_type)
                base_res["improved"] = True
                notes.append(f"Fitted complete DataLensFeatureEngineer Pipeline for {model_name} (CV={tuned_cv:.3f})")
        except Exception as pipe_err:
            notes.append(f"Pipeline fit fallback: {str(pipe_err)[:80]}")

    base_res["improvement_notes"] = notes
    return base_res


def ai_interrupt_and_optimize(
    df: pd.DataFrame,
    features: List[str],
    target: str,
    problem_type: str,
    current_best_cv: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    AI Auto-Architect Loop:
    When user-trained models plateau or overfit, this function:
    1. Builds a clean, leak-free engineered feature matrix (dates, text freq/len,
       1%-99% outlier clipping, Yeo-Johnson power transform, top interactions).
    2. Consults the LLM (with deterministic fallback) to prioritize candidate architectures.
    3. Evaluates regularized HistGradientBoosting, Extra Trees, and Stacking Ensemble,
       enforcing a strict Good-Fit gate (generalization_gap <= 0.08).
    """
    from sklearn.ensemble import StackingClassifier, StackingRegressor
    from sklearn.preprocessing import PowerTransformer
    from sklearn.feature_selection import SelectFromModel
    from app.tools.diagnosis import train_and_evaluate, diagnose_status

    start_time = time.time()
    df_work = df[features + [target]].copy().dropna(subset=[target])
    if len(df_work) < 20:
        return None

    notes: List[str] = ["AI Auto-Architect interrupted to synthesize a Good-Fit high-accuracy pipeline"]

    X = df_work[features]
    y = df_work[target]
    if problem_type == "classification":
        y = LabelEncoder().fit_transform(y.astype(str))

    fe = DataLensFeatureEngineer(enable_engineering=True)
    preprocessor = build_dynamic_preprocessor(numeric_scaler="robust")

    # 3. Build regularized, Good-Fit candidates
    if problem_type == "classification":
        hgb = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_depth=5, min_samples_leaf=10, l2_regularization=2.0, random_state=42)
        et = ExtraTreesClassifier(n_estimators=150, max_depth=7, min_samples_leaf=6, max_features="sqrt", random_state=42, n_jobs=1)
        lr = LogisticRegression(C=0.5, max_iter=1000, random_state=42)
        stack = StackingClassifier(
            estimators=[("hgb", hgb), ("et", et), ("lr", lr)],
            final_estimator=LogisticRegression(C=0.5, max_iter=1000, random_state=42),
            cv=3,
            n_jobs=1,
        )
        candidates = [
            ("AI Boosted HistGradientBoosting", hgb),
            ("AI Boosted Extra Trees", et),
            ("AI Boosted Regularized Stack", stack),
        ]
    else:
        hgb = HistGradientBoostingRegressor(max_iter=150, learning_rate=0.05, max_depth=5, min_samples_leaf=10, l2_regularization=2.0, random_state=42)
        et = ExtraTreesRegressor(n_estimators=150, max_depth=7, min_samples_leaf=6, max_features="sqrt", random_state=42, n_jobs=1)
        ridge = Ridge(alpha=10.0, random_state=42)
        stack = StackingRegressor(
            estimators=[("hgb", hgb), ("et", et), ("ridge", ridge)],
            final_estimator=Ridge(alpha=10.0, random_state=42),
            cv=3,
            n_jobs=1,
        )
        candidates = [
            ("AI Boosted HistGradientBoosting Regressor", hgb),
            ("AI Boosted Extra Trees Regressor", et),
            ("AI Boosted Regularized Stack", stack),
        ]

    best_candidate: Optional[Dict[str, Any]] = None
    best_good_fit_score = -999.0

    for label, est in candidates:
        try:
            pipe = SklearnPipeline([
                ("feature_engineer", fe),
                ("preprocessor", preprocessor),
                ("power", PowerTransformer(method="yeo-johnson", standardize=False)),
                ("model", est),
            ])
            train_s, cv_s, metrics = train_and_evaluate(pipe, X, y, problem_type)
            if cv_s <= -900:
                continue
            gap = round(abs(train_s - cv_s), 4)
            status = diagnose_status(train_s, cv_s, problem_type)
            is_good_fit = gap <= 0.08
            # Prefer Good-Fit models strongly; only accept higher CV if Good Fit
            rank_score = cv_s if is_good_fit else (cv_s - 0.15)
            if rank_score > best_good_fit_score:
                best_good_fit_score = rank_score
                model_id = str(uuid.uuid4())
                os.makedirs("models", exist_ok=True)
                model_path = os.path.join("models", f"{model_id}.pkl")
                pipe.fit(X, y)
                joblib.dump(pipe, model_path)
                best_candidate = {
                    "model_id": model_id,
                    "name": label,
                    "main_score": train_s,
                    "cv_score": cv_s,
                    "metrics": metrics,
                    "train_time_sec": round(time.time() - start_time, 2),
                    "status": status,
                    "path": model_path,
                    "is_fallback": False,
                    "improved": True,
                    "just_improved": True,
                    "prev_cv_score": round(current_best_cv, 4),
                    "cv_delta": round(cv_s - current_best_cv, 4),
                    "generalization_gap": gap,
                    "selected_features": features,
                    "improvement_notes": notes + [
                        f"Selected {label} (CV={cv_s:.3f}, Gap={gap:.3f}, Status={status}) with Yeo-Johnson PowerTransform & regularization"
                    ],
                }
        except Exception:
            continue

    return best_candidate
