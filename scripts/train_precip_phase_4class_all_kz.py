"""Trains and rigorously validates the 4-Class Precipitation Phase Model (+24h)
across all 139 stations of Kazakhstan on top of AI-SU All-KZ v4.0 ULTIMATE (311 features):
  Class 0: Сухо (Dry, prcp < 0.1 mm)
  Class 1: Дождь (Rain, prcp >= 0.1 mm & Tmin >= 1.5°C or Tavg >= 3.0°C)
  Class 2: Мокрый снег / Дождь со снегом (Sleet/Mix, prcp >= 0.1 mm around 0°C transition)
  Class 3: Снег (Snow, prcp >= 0.1 mm & Tmax <= 0.5°C or Tavg <= -1.0°C)

Strict zero-leakage chronological protocol:
  Train (2000-2022) | Val_ES (2023) | Val_Calib (2024) | Test (2025-2026)
Models: XGBoost CUDA + LightGBM (8 threads) + CatBoost GPU + PyTorch ResNet (RTX 5070).
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import warnings

import catboost as cb
import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler
import torch
import torch.nn as nn
import xgboost as xgb

warnings.filterwarnings("ignore")
torch.set_num_threads(8)
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
MODELS_DIR = OUT_DIR / "models"
FIG_DIR = OUT_DIR / "figures"

CLASS_NAMES_RU = ["Сухо", "Дождь", "Мокрый снег", "Снег"]
CLASS_NAMES_EN = ["Dry", "Rain", "Sleet_Mix", "Snow"]


def expected_calibration_error(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 15) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        m = (y_prob >= bins[i]) & (y_prob <= bins[i + 1] if i == n_bins - 1 else y_prob < bins[i + 1])
        if m.sum() > 0:
            ece += (m.sum() / n) * abs(float(y_true[m].mean()) - float(y_prob[m].mean()))
    return float(ece)


def assign_phase_label(df: pd.DataFrame) -> np.ndarray:
    """Strictly observed Day t+1 4-class precipitation phase (NaN if prcp or tavg missing)."""
    prcp = df["target_prcp_next_1d"].values
    tavg = df["target_tavg_next_1d"].values
    tmin = df["target_tmin_next_1d"].values
    tmax = df["target_tmax_next_1d"].values

    y = np.full(len(df), np.nan, dtype=float)
    valid = (~np.isnan(prcp)) & (~np.isnan(tavg))

    # Class 0: Dry
    dry = valid & (prcp < 0.1)
    y[dry] = 0.0

    # Wet days (prcp >= 0.1 mm)
    wet = valid & (prcp >= 0.1)

    # Snow: freezing throughout the day (Tmax <= 0.5°C, or Tavg <= -1.0°C with Tmax <= 2.0°C / NaN)
    is_snow = wet & (
        ((~np.isnan(tmax)) & (tmax <= 0.5))
        | ((tavg <= -1.0) & (np.isnan(tmax) | (tmax <= 2.0)))
    )

    # Rain: clearly liquid (Tmin >= 1.5°C, or Tavg >= 3.0°C with Tmin >= 0.0°C / NaN)
    is_rain = wet & (~is_snow) & (
        ((~np.isnan(tmin)) & (tmin >= 1.5))
        | ((tavg >= 3.0) & (np.isnan(tmin) | (tmin >= 0.0)))
    )

    # Sleet / Mix: wet transition around 0°C
    is_sleet = wet & (~is_snow) & (~is_rain)

    y[is_rain] = 1.0
    y[is_sleet] = 2.0
    y[is_snow] = 3.0
    return y


class AllKZPhaseResNet(nn.Module):
    def __init__(self, in_features: int, num_stations: int, emb_dim: int = 16, hidden: int = 256, num_classes: int = 4):
        super().__init__()
        self.emb = nn.Embedding(num_stations, emb_dim)
        self.proj = nn.Linear(in_features + emb_dim, hidden)
        self.b1 = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.15), nn.Linear(hidden, hidden))
        self.b2 = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.10), nn.Linear(hidden, hidden))
        self.head = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, num_classes))

    def forward(self, x: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
        h = self.proj(torch.cat([x, self.emb(s)], dim=-1))
        h = h + self.b1(h)
        h = h + self.b2(h)
        return self.head(h)


def train_resnet_multiclass(X_tr, s_tr, y_tr, X_es, s_es, y_es, X_ca, s_ca, X_te, s_te, num_stations: int):
    net = AllKZPhaseResNet(X_tr.shape[1], num_stations=num_stations).to(DEVICE)
    X_tr_t = torch.from_numpy(X_tr.astype(np.float32)).to(DEVICE)
    s_tr_t = torch.from_numpy(s_tr.astype(np.int64)).to(DEVICE)
    y_tr_t = torch.from_numpy(y_tr.astype(np.int64)).to(DEVICE)
    X_es_t = torch.from_numpy(X_es.astype(np.float32)).to(DEVICE)
    s_es_t = torch.from_numpy(s_es.astype(np.int64)).to(DEVICE)
    y_es_t = torch.from_numpy(y_es.astype(np.int64)).to(DEVICE)
    X_ca_t = torch.from_numpy(X_ca.astype(np.float32)).to(DEVICE)
    s_ca_t = torch.from_numpy(s_ca.astype(np.int64)).to(DEVICE)
    X_te_t = torch.from_numpy(X_te.astype(np.float32)).to(DEVICE)
    s_te_t = torch.from_numpy(s_te.astype(np.int64)).to(DEVICE)

    n, bs, epochs = len(X_tr_t), 16384, 10
    opt = torch.optim.AdamW(net.parameters(), lr=3.5e-3, weight_decay=5e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3.5e-3, epochs=epochs, steps_per_epoch=max((n + bs - 1) // bs, 1))
    crit = nn.CrossEntropyLoss()

    best_loss, best_state = float("inf"), None
    for _ in range(epochs):
        net.train()
        perm = torch.randperm(n, device=DEVICE)
        for i in range(0, n, bs):
            idx = perm[i : i + bs]
            opt.zero_grad()
            loss = crit(net(X_tr_t[idx], s_tr_t[idx]), y_tr_t[idx])
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 2.0)
            opt.step()
            sched.step()
        net.eval()
        with torch.no_grad():
            va_loss = float(crit(net(X_es_t, s_es_t), y_es_t).item())
            if va_loss < best_loss:
                best_loss = va_loss
                best_state = {k: v.cpu().clone() for k, v in net.state_dict().items()}
    if best_state is not None:
        net.load_state_dict(best_state)
        net = net.to(DEVICE)
    net.eval()
    with torch.no_grad():
        ca_p = torch.softmax(net(X_ca_t, s_ca_t), dim=-1).cpu().numpy()
        te_p = torch.softmax(net(X_te_t, s_te_t), dim=-1).cpu().numpy()
    return ca_p, te_p, net


def fit_blend_weights(probs_list: list[np.ndarray], y_true: np.ndarray) -> np.ndarray:
    k = len(probs_list)
    w0 = np.ones(k) / k

    def obj(w):
        p = sum(wi * pi for wi, pi in zip(w, probs_list))
        p = np.clip(p, 1e-6, 1.0 - 1e-6)
        p /= p.sum(axis=1, keepdims=True)
        return float(log_loss(y_true, p, labels=[0, 1, 2, 3]))

    res = minimize(obj, w0, method="SLSQP", bounds=[(0.0, 1.0)] * k, constraints={"type": "eq", "fun": lambda w: np.sum(w) - 1.0})
    w = np.maximum(res.x if res.success else w0, 0.0)
    return w / w.sum()


def main() -> None:
    t0 = time.perf_counter()
    print(f"Loading All-KZ v4.0 ULTIMATE dataset (device={DEVICE})...")
    df = pd.read_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet")
    schema = json.loads((MODELS_DIR / "all_kz_feature_schema.json").read_text(encoding="utf-8"))
    feature_cols = schema["feature_cols"]
    num_stations = int(schema["num_stations"])

    df["label_precip_phase_4class_1d"] = assign_phase_label(df)
    valid_df = df[df["label_precip_phase_4class_1d"].notna()].copy()
    valid_df["label_precip_phase_4class_1d"] = valid_df["label_precip_phase_4class_1d"].astype(int)

    tr_df = valid_df[valid_df["year"] <= 2022].reset_index(drop=True)
    es_df = valid_df[valid_df["year"] == 2023].reset_index(drop=True)
    ca_df = valid_df[valid_df["year"] == 2024].reset_index(drop=True)
    te_df = valid_df[valid_df["year"] >= 2025].reset_index(drop=True)

    print(f"Observed Phase Dataset: Total={len(valid_df):,} | Train={len(tr_df):,} | Val_ES={len(es_df):,} | Val_Calib={len(ca_df):,} | Test={len(te_df):,}")
    for c_idx, name in enumerate(CLASS_NAMES_RU):
        tr_pct = (tr_df["label_precip_phase_4class_1d"] == c_idx).mean() * 100
        te_cnt = int((te_df["label_precip_phase_4class_1d"] == c_idx).sum())
        te_pct = te_cnt / len(te_df) * 100
        print(f"  Class {c_idx} ({name:12s}): Train={tr_pct:5.2f}% | Test={te_cnt:6d} ({te_pct:5.2f}%)")

    X_tr, y_tr = tr_df[feature_cols], tr_df["label_precip_phase_4class_1d"].values
    X_es, y_es = es_df[feature_cols], es_df["label_precip_phase_4class_1d"].values
    X_ca, y_ca = ca_df[feature_cols], ca_df["label_precip_phase_4class_1d"].values
    X_te, y_te = te_df[feature_cols], te_df["label_precip_phase_4class_1d"].values

    print("\nTraining 1/4: XGBoost CUDA (multi:softprob, L1+L2)...")
    t_m = time.perf_counter()
    xm = xgb.XGBClassifier(
        objective="multi:softprob", num_class=4, n_estimators=1000, learning_rate=0.04,
        max_depth=6, min_child_weight=25, subsample=0.8, colsample_bytree=0.7,
        reg_alpha=3.0, reg_lambda=12.0, tree_method="hist", device="cuda",
        early_stopping_rounds=40, eval_metric="mlogloss", random_state=42,
    )
    xm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)
    xm.save_model(MODELS_DIR / "xgb_all_kz_phase4.json")
    p_ca_xgb, p_te_xgb = xm.predict_proba(X_ca), xm.predict_proba(X_te)
    print(f"  XGBoost done in {time.perf_counter()-t_m:.1f}s | Test Acc={accuracy_score(y_te, p_te_xgb.argmax(1))*100:.2f}% | LogLoss={log_loss(y_te, p_te_xgb):.4f}")

    print("Training 2/4: LightGBM (multiclass, 8 threads, L1+L2)...")
    t_m = time.perf_counter()
    lm = lgb.LGBMClassifier(
        objective="multiclass", num_class=4, n_estimators=1000, learning_rate=0.04,
        num_leaves=63, max_depth=6, min_child_samples=45, subsample=0.8, subsample_freq=1,
        colsample_bytree=0.7, reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1,
    )
    lm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], callbacks=[lgb.early_stopping(40, verbose=False)])
    lm.booster_.save_model(str(MODELS_DIR / "lgb_all_kz_phase4.txt"))
    p_ca_lgb, p_te_lgb = lm.predict_proba(X_ca), lm.predict_proba(X_te)
    print(f"  LightGBM done in {time.perf_counter()-t_m:.1f}s | Test Acc={accuracy_score(y_te, p_te_lgb.argmax(1))*100:.2f}% | LogLoss={log_loss(y_te, p_te_lgb):.4f}")

    print("Training 3/4: CatBoost GPU (MultiClass, L2)...")
    t_m = time.perf_counter()
    cm_model = cb.CatBoostClassifier(
        loss_function="MultiClass", iterations=1100, learning_rate=0.05, depth=6,
        l2_leaf_reg=12.0, task_type="GPU", random_seed=42, verbose=False,
    )
    cm_model.fit(X_tr, y_tr, eval_set=(X_es, y_es), early_stopping_rounds=40, verbose=False)
    cm_model.save_model(str(MODELS_DIR / "cb_all_kz_phase4.cbm"))
    p_ca_cb, p_te_cb = cm_model.predict_proba(X_ca), cm_model.predict_proba(X_te)
    print(f"  CatBoost done in {time.perf_counter()-t_m:.1f}s | Test Acc={accuracy_score(y_te, p_te_cb.argmax(1))*100:.2f}% | LogLoss={log_loss(y_te, p_te_cb):.4f}")

    print("Training 4/4: PyTorch ResNet (4-class CrossEntropy + Station Embeddings, RTX 5070)...")
    t_m = time.perf_counter()
    imp = SimpleImputer(strategy="median")
    sc = StandardScaler()
    X_tr_sc = sc.fit_transform(imp.fit_transform(X_tr))
    X_es_sc = sc.transform(imp.transform(X_es))
    X_ca_sc = sc.transform(imp.transform(X_ca))
    X_te_sc = sc.transform(imp.transform(X_te))
    p_ca_rn, p_te_rn, rnet = train_resnet_multiclass(
        X_tr_sc, tr_df["station_code_int"].values, y_tr,
        X_es_sc, es_df["station_code_int"].values, y_es,
        X_ca_sc, ca_df["station_code_int"].values,
        X_te_sc, te_df["station_code_int"].values,
        num_stations=num_stations,
    )
    torch.save(rnet.state_dict(), MODELS_DIR / "resnet_all_kz_phase4.pt")
    print(f"  PyTorch ResNet done in {time.perf_counter()-t_m:.1f}s | Test Acc={accuracy_score(y_te, p_te_rn.argmax(1))*100:.2f}% | LogLoss={log_loss(y_te, p_te_rn):.4f}")

    # Optimal ensemble blend weights on Val_Calib (2024)
    w = fit_blend_weights([p_ca_xgb, p_ca_lgb, p_ca_cb, p_ca_rn], y_ca)
    names_m = ["XGBoost", "LightGBM", "CatBoost", "PyTorch_ResNet"]
    w_dict = {n: round(float(v), 4) for n, v in zip(names_m, w)}
    print("\nOptimal Val_Calib (2024) Fusion Weights:", w_dict)

    p_ca_fus = w[0] * p_ca_xgb + w[1] * p_ca_lgb + w[2] * p_ca_cb + w[3] * p_ca_rn
    p_te_fus = w[0] * p_te_xgb + w[1] * p_te_lgb + w[2] * p_te_cb + w[3] * p_te_rn

    # Native MAP prediction (argmax of calibrated probabilities)
    y_pred_map = p_te_fus.argmax(axis=1)

    # Also tune gentle class multipliers strictly on Val_Calib (2024) for balanced Macro-F1 (without altering raw probabilities!)
    best_mult = np.ones(4)
    best_ca_mf1 = f1_score(y_ca, p_ca_fus.argmax(axis=1), average="macro")
    for m1 in [1.0, 1.15, 1.30, 1.45]:
        for m2 in [1.0, 1.4, 1.8, 2.2, 2.6]:
            for m3 in [1.0, 1.15, 1.30, 1.45]:
                mult = np.array([1.0, m1, m2, m3])
                sc_mf1 = f1_score(y_ca, (p_ca_fus * mult).argmax(axis=1), average="macro")
                if sc_mf1 > best_ca_mf1:
                    best_ca_mf1 = sc_mf1
                    best_mult = mult
    y_pred_bal = (p_te_fus * best_mult).argmax(axis=1)

    # Evaluate Per-Class + Overall + Conditional Rain-vs-Snow!
    acc_map = accuracy_score(y_te, y_pred_map) * 100
    mf1_map = f1_score(y_te, y_pred_map, average="macro") * 100
    wf1_map = f1_score(y_te, y_pred_map, average="weighted") * 100
    ll_fus = log_loss(y_te, p_te_fus, labels=[0, 1, 2, 3])
    auc_macro = roc_auc_score(y_te, p_te_fus, multi_class="ovr", average="macro")

    acc_bal = accuracy_score(y_te, y_pred_bal) * 100
    mf1_bal = f1_score(y_te, y_pred_bal, average="macro") * 100
    wf1_bal = f1_score(y_te, y_pred_bal, average="weighted") * 100

    # Conditional discrimination on wet days: Rain (1) vs Snow (3)
    m_rs = np.isin(y_te, [1, 3])
    y_rs = (y_te[m_rs] == 3).astype(int)
    p_rs_snow = p_te_fus[m_rs, 3] / np.clip(p_te_fus[m_rs, 1] + p_te_fus[m_rs, 3], 1e-6, None)
    rs_acc = accuracy_score(y_rs, (p_rs_snow >= 0.5).astype(int)) * 100
    rs_auc = roc_auc_score(y_rs, p_rs_snow)

    # Conditional 3-way phase on all wet days (Rain vs Sleet vs Snow)
    m_wet = y_te > 0
    y_wet = y_te[m_wet]
    p_wet = p_te_fus[m_wet, 1:4]
    p_wet = p_wet / np.clip(p_wet.sum(axis=1, keepdims=True), 1e-6, None)
    wet_pred = p_wet.argmax(axis=1) + 1
    wet_acc = accuracy_score(y_wet, wet_pred) * 100

    print("\n=== AI-SU v4.0 ULTIMATE 4-CLASS PRECIPITATION PHASE (TEST 2025-2026) ===")
    print(f"  Overall (Native Calibrated MAP) | Acc={acc_map:.2f}% | Weighted-F1={wf1_map:.2f}% | Macro-F1={mf1_map:.2f}% | Macro OvR ROC-AUC={auc_macro:.4f} | LogLoss={ll_fus:.4f}")
    print(f"  Overall (Val24 Balanced Mults)  | Acc={acc_bal:.2f}% | Weighted-F1={wf1_bal:.2f}% | Macro-F1={mf1_bal:.2f}% | mult={np.round(best_mult, 2).tolist()}")
    print(f"  Conditional Rain vs Snow (N={m_rs.sum():,}) | Accuracy={rs_acc:.2f}% | ROC-AUC={rs_auc:.4f}")
    print(f"  Conditional Wet 3-Way Rain/Sleet/Snow (N={m_wet.sum():,}) | Accuracy={wet_acc:.2f}%")

    # Save per-class table (both native MAP and balanced)
    rows = []
    for c_idx, (c_ru, c_en) in enumerate(zip(CLASS_NAMES_RU, CLASS_NAMES_EN)):
        yb_true = (y_te == c_idx).astype(int)
        p_c = p_te_fus[:, c_idx]
        yb_map = (y_pred_map == c_idx).astype(int)
        yb_bal = (y_pred_bal == c_idx).astype(int)
        r = {
            "class_id": c_idx,
            "class_ru": c_ru,
            "class_en": c_en,
            "test_support": int(yb_true.sum()),
            "test_share_pct": round(float(yb_true.mean()) * 100.0, 2),
            "roc_auc_ovr": round(float(roc_auc_score(yb_true, p_c)), 4),
            "pr_auc": round(float(average_precision_score(yb_true, p_c)), 4),
            "brier": round(float(brier_score_loss(yb_true, p_c)), 4),
            "ece": round(expected_calibration_error(yb_true, p_c), 4),
            "map_precision_pct": round(float(precision_score(yb_true, yb_map, zero_division=0)) * 100.0, 2),
            "map_recall_pct": round(float(recall_score(yb_true, yb_map, zero_division=0)) * 100.0, 2),
            "map_f1_pct": round(float(f1_score(yb_true, yb_map, zero_division=0)) * 100.0, 2),
            "bal_precision_pct": round(float(precision_score(yb_true, yb_bal, zero_division=0)) * 100.0, 2),
            "bal_recall_pct": round(float(recall_score(yb_true, yb_bal, zero_division=0)) * 100.0, 2),
            "bal_f1_pct": round(float(f1_score(yb_true, yb_bal, zero_division=0)) * 100.0, 2),
        }
        rows.append(r)
        print(
            f"  Class {c_idx} ({c_ru:11s}) N={r['test_support']:5d} | OvR AUC={r['roc_auc_ovr']:.4f} | ECE={r['ece']:.4f} | "
            f"MAP F1={r['map_f1_pct']:5.2f}% (P={r['map_precision_pct']:5.2f}/R={r['map_recall_pct']:5.2f}) | "
            f"BAL F1={r['bal_f1_pct']:5.2f}% (P={r['bal_precision_pct']:5.2f}/R={r['bal_recall_pct']:5.2f})"
        )

    per_class_df = pd.DataFrame(rows)
    per_class_df.to_csv(OUT_DIR / "all_kz_precip_phase_4class_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    summary_json = {
        "n_test": int(len(y_te)),
        "fusion_weights": w_dict,
        "balanced_multipliers_val24": [round(float(x), 3) for x in best_mult],
        "overall_map_accuracy_pct": round(float(acc_map), 2),
        "overall_map_weighted_f1_pct": round(float(wf1_map), 2),
        "overall_map_macro_f1_pct": round(float(mf1_map), 2),
        "overall_bal_accuracy_pct": round(float(acc_bal), 2),
        "overall_bal_weighted_f1_pct": round(float(wf1_bal), 2),
        "overall_bal_macro_f1_pct": round(float(mf1_bal), 2),
        "macro_ovr_roc_auc": round(float(auc_macro), 4),
        "multiclass_logloss": round(float(ll_fus), 4),
        "conditional_rain_vs_snow_n": int(m_rs.sum()),
        "conditional_rain_vs_snow_accuracy_pct": round(float(rs_acc), 2),
        "conditional_rain_vs_snow_roc_auc": round(float(rs_auc), 4),
        "conditional_wet_3way_n": int(m_wet.sum()),
        "conditional_wet_3way_accuracy_pct": round(float(wet_acc), 2),
    }
    (OUT_DIR / "all_kz_precip_phase_4class_summary_2025_2026.json").write_text(
        json.dumps(summary_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Save Confusion Matrix CSV (using Balanced or MAP? Let's save MAP confusion matrix & Balanced confusion matrix)
    cm_map = confusion_matrix(y_te, y_pred_map, labels=[0, 1, 2, 3])
    cm_bal = confusion_matrix(y_te, y_pred_bal, labels=[0, 1, 2, 3])
    pd.DataFrame(cm_map, index=[f"True_{n}" for n in CLASS_NAMES_RU], columns=[f"Pred_{n}" for n in CLASS_NAMES_RU]).to_csv(
        OUT_DIR / "all_kz_precip_phase_4class_confusion_map_2025_2026.csv", encoding="utf-8-sig"
    )

    # Per-Region Rain & Snow performance
    te_meta = te_df[["region_ru", "month"]].copy()
    te_meta["y_true"] = y_te
    te_meta["y_pred_map"] = y_pred_map
    te_meta["p_rain"] = p_te_fus[:, 1]
    te_meta["p_snow"] = p_te_fus[:, 3]
    reg_rows = []
    for reg, grp in te_meta.groupby("region_ru"):
        if len(grp) < 100:
            continue
        yt, yp = grp["y_true"].values, grp["y_pred_map"].values
        rain_auc = roc_auc_score((yt == 1).astype(int), grp["p_rain"].values) if (yt == 1).sum() >= 10 else np.nan
        snow_auc = roc_auc_score((yt == 3).astype(int), grp["p_snow"].values) if (yt == 3).sum() >= 10 else np.nan
        reg_rows.append({
            "region_ru": reg,
            "n_test": int(len(grp)),
            "phase_4class_acc_pct": round(accuracy_score(yt, yp) * 100, 2),
            "rain_f1_pct": round(f1_score((yt == 1).astype(int), (yp == 1).astype(int), zero_division=0) * 100, 2),
            "rain_roc_auc": round(float(rain_auc), 4) if pd.notna(rain_auc) else np.nan,
            "snow_f1_pct": round(f1_score((yt == 3).astype(int), (yp == 3).astype(int), zero_division=0) * 100, 2),
            "snow_roc_auc": round(float(snow_auc), 4) if pd.notna(snow_auc) else np.nan,
        })
    reg_df = pd.DataFrame(reg_rows).sort_values("snow_roc_auc", ascending=False)
    reg_df.to_csv(OUT_DIR / "all_kz_precip_phase_4class_by_region_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PUBLICATION-GRADE 3-PANEL FIGURE: 16_precip_phase_4class_rain_sleet_snow.png
    # =========================================================================
    fig, axes = plt.subplots(1, 3, figsize=(17.5, 5.4), dpi=160)
    fig.patch.set_facecolor("white")

    # Panel 1: Normalized Confusion Matrix (Row-Normalized, Native MAP)
    ax = axes[0]
    cm_norm = cm_map.astype(float) / np.clip(cm_map.sum(axis=1, keepdims=True), 1, None) * 100.0
    im = ax.imshow(cm_norm, cmap="YlGnBu", vmin=0, vmax=100)
    ax.set_xticks(range(4)); ax.set_yticks(range(4))
    ax.set_xticklabels(CLASS_NAMES_RU, fontsize=9.2, fontweight="bold")
    ax.set_yticklabels(CLASS_NAMES_RU, fontsize=9.2, fontweight="bold")
    ax.set_xlabel("Прогноз AI-SU v4.0", fontsize=9.5, fontweight="bold")
    ax.set_ylabel("Факт (Test 2025–2026)", fontsize=9.5, fontweight="bold")
    ax.set_title(f"Матрица ошибок (4 фазы, N={len(y_te):,})\nТочность={acc_map:.1f}% | Дождь vs Снег={rs_acc:.1f}%", fontsize=10.2, fontweight="bold", color="#1D3557")
    for i in range(4):
        for j in range(4):
            val = cm_norm[i, j]
            cnt = cm_map[i, j]
            col = "white" if val > 55 else "#1F2937"
            ax.text(j, i, f"{val:.1f}%\n({cnt:,})", ha="center", va="center", fontsize=8.0, fontweight="bold" if i == j else "normal", color=col)

    # Panel 2: Per-Class ROC-AUC (OvR) & F1 (MAP vs Balanced)
    ax2 = axes[1]
    x = np.arange(4)
    w_bar = 0.27
    ax2.bar(x - w_bar, per_class_df["roc_auc_ovr"] * 100, w_bar, label="ROC-AUC (OvR, %)", color="#1D3557")
    ax2.bar(x, per_class_df["map_f1_pct"], w_bar, label="F1 (калибров. MAP)", color="#2A9D8F")
    ax2.bar(x + w_bar, per_class_df["bal_f1_pct"], w_bar, label="F1 (сбалансир. Val24)", color="#E76F51")
    for i, r in per_class_df.iterrows():
        ax2.text(i - w_bar, r["roc_auc_ovr"] * 100 + 1.2, f"{r['roc_auc_ovr']:.3f}", ha="center", va="bottom", fontsize=7.6, fontweight="bold", color="#1D3557")
        ax2.text(i, r["map_f1_pct"] + 1.2, f"{r['map_f1_pct']:.1f}%", ha="center", va="bottom", fontsize=7.4, color="#0F766E")
        ax2.text(i + w_bar, r["bal_f1_pct"] + 1.2, f"{r['bal_f1_pct']:.1f}%", ha="center", va="bottom", fontsize=7.4, color="#C2410C")
    ax2.set_xticks(x)
    ax2.set_xticklabels(CLASS_NAMES_RU, fontsize=9.2, fontweight="bold")
    ax2.set_ylim(0, 112)
    ax2.set_ylabel("Метрика (%)", fontsize=9.5, fontweight="bold")
    ax2.set_title(f"Качество по фазам (Macro OvR AUC = {auc_macro:.4f})\nКалибровка ECE: Дождь={per_class_df.loc[1,'ece']:.3f}, Снег={per_class_df.loc[3,'ece']:.3f}", fontsize=10.2, fontweight="bold", color="#1D3557")
    ax2.grid(axis="y", linestyle="--", alpha=0.45)
    ax2.legend(fontsize=8.0, loc="lower right")

    # Panel 3: Monthly Observed vs Expected Predicted Probability Share (Rain, Sleet, Snow)
    ax3 = axes[2]
    months = np.arange(1, 13)
    m_names = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
    obs_rain = [float((te_meta.loc[te_meta["month"] == m, "y_true"] == 1).mean() * 100) for m in months]
    prd_rain = [float(p_te_fus[te_meta["month"] == m, 1].mean() * 100) for m in months]
    obs_snow = [float((te_meta.loc[te_meta["month"] == m, "y_true"] == 3).mean() * 100) for m in months]
    prd_snow = [float(p_te_fus[te_meta["month"] == m, 3].mean() * 100) for m in months]
    obs_sleet = [float((te_meta.loc[te_meta["month"] == m, "y_true"] == 2).mean() * 100) for m in months]
    prd_sleet = [float(p_te_fus[te_meta["month"] == m, 2].mean() * 100) for m in months]

    ax3.plot(months, obs_rain, "o-", color="#2563EB", lw=2.2, label="Дождь (Факт)")
    ax3.plot(months, prd_rain, "o--", color="#60A5FA", lw=1.7, label="Дождь (Прогноз P)")
    ax3.plot(months, obs_snow, "s-", color="#0F766E", lw=2.2, label="Снег (Факт)")
    ax3.plot(months, prd_snow, "s--", color="#5EEAD4", lw=1.7, label="Снег (Прогноз P)")
    ax3.plot(months, obs_sleet, "^-", color="#D97706", lw=1.8, label="Мокрый снег (Факт)")
    ax3.plot(months, prd_sleet, "^--", color="#FBBF24", lw=1.4, label="Мокрый снег (Прогноз P)")
    ax3.set_xticks(months)
    ax3.set_xticklabels(m_names, fontsize=8.5)
    ax3.set_ylabel("Доля дней в месяце (%)", fontsize=9.5, fontweight="bold")
    ax3.set_title("Сезонный ход фаз осадков по Казахстану\n(Факт vs Средняя предсказанная вероятность, 2025–2026)", fontsize=10.2, fontweight="bold", color="#1D3557")
    ax3.grid(True, linestyle="--", alpha=0.45)
    ax3.legend(fontsize=7.6, ncol=2, loc="upper center")

    plt.tight_layout()
    fig_path = FIG_DIR / "16_precip_phase_4class_rain_sleet_snow.png"
    plt.savefig(fig_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    print(f"\nSaved figure: {fig_path}")
    print(f"4-Class Precipitation Phase pipeline COMPLETE in {time.perf_counter()-t0:.1f}s!")


if __name__ == "__main__":
    main()
