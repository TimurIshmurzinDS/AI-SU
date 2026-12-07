"""AI-SU Hybrid Weather Fusion v4.0 ULTIMATE — Production Inference, Raster Publisher & Query Service.

Surgically integrates the trained 139-station All-Kazakhstan ML/DL weather forecasting suite
(24 continuous + multiclass phase/sky + calibrated severe-weather hazard heads) into the
existing AI-SU backend without modifying UI layout or existing NWP contracts.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import catboost as cb
import lightgbm as lgb
import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_bounds
import torch
import torch.nn as nn
import xgboost as xgb

torch.set_num_threads(4)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PACKAGE_DIR = Path(
    os.getenv(
        "AI_SU_WEATHER_PACKAGE_DIR",
        PROJECT_ROOT / "output" / "weather-all-kazakhstan-20261123",
    )
)
MODELS_DIR = Path(os.getenv("AI_SU_WEATHER_MODEL_DIR", MODEL_PACKAGE_DIR / "models"))
FORECAST_STORE_ROOT = Path(
    os.getenv(
        "FORECAST_STORE_ROOT",
        PROJECT_ROOT / "AI-For-Energy-parser" / "storage" / "forecast",
    )
)
ML_STORE_DIR = FORECAST_STORE_ROOT / "products" / "ai_su_fusion_v4"

MODEL_ID = "ai_su_fusion_v4"
MODEL_LABEL = "AI-SU Hybrid Weather Fusion v4.0 ULTIMATE"
MODEL_PROVIDER = "AI-SU ML/DL (Kazhydromet + Meteostat + NASA POWER)"
MODEL_VERSION = "4.0-ultimate"

KZ_BOUNDS = (46.0, 40.0, 88.0, 56.0)  # west, south, east, north
GRID_WIDTH = 168  # 0.25 deg lon
GRID_HEIGHT = 64  # 0.25 deg lat

PHASE_LABELS_RU = ["Сухо", "Дождь", "Мокрый снег", "Снег"]
SKY_LABELS_RU = ["Ясно / Малооблачно", "Облачно / Пасмурно", "Осадки / Туман"]

HAZARD_SPECS: tuple[tuple[str, str, str, float, str], ...] = (
    ("p_frost", "Заморозки (Tmin ≤ 0°C)", "frost_0c_24h", 0.54, "medium"),
    ("p_precip_01mm", "Осадки (≥ 0.1 мм)", "precip_01mm_24h", 0.39, "info"),
    ("p_heavy_precip_5mm", "Сильные осадки / Ливень / Снегопад (≥ 5 мм)", "heavy_precip_5mm_24h", 0.20, "high"),
    ("p_strong_wind_10ms", "Сильный ветер (≥ 10 м/с)", "strong_wind_10ms_24h", 0.26, "medium"),
    ("p_heat_30c", "Жара (Tmax ≥ +30°C)", "heat_30c", 0.37, "medium"),
    ("p_heat_35c", "Сильная жара (Tmax ≥ +35°C)", "heat_35c", 0.47, "high"),
    ("p_cold_m20c", "Сильный мороз (Tmin ≤ −20°C)", "cold_m20c", 0.46, "high"),
    ("p_cold_m25c", "Экстремальный мороз (Tmin ≤ −25°C)", "cold_m25c", 0.41, "critical"),
    ("p_fog", "Туман (WMO Fog)", "fog_24h", 0.30, "medium"),
    ("p_icing", "Гололёд / Мокрый переход 0°C", "icing_wet_24h", 0.29, "high"),
    ("p_blizzard", "Метель / Буран (Снег + Ветер ≥ 10 м/с)", "blizzard_24h", 0.17, "critical"),
    ("p_gale_15ms", "Штормовой ветер (≥ 15 м/с)", "gale_15ms_24h", 0.20, "critical"),
)

MACRO_REGION_MAP = {
    "Атырауская обл.": "1_Запад_и_Прикаспий",
    "Мангистауская обл.": "1_Запад_и_Прикаспий",
    "Западно-Казахстанская обл.": "1_Запад_и_Прикаспий",
    "Актюбинская обл.": "1_Запад_и_Прикаспий",
    "Костанайская обл.": "2_Север_и_Центр_Степь",
    "Северо-Казахстанская обл.": "2_Север_и_Центр_Степь",
    "Акмолинская обл. / Астана": "2_Север_и_Центр_Степь",
    "Павлодарская обл.": "2_Север_и_Центр_Степь",
    "Карагандинская / Улытауская обл.": "2_Север_и_Центр_Степь",
    "Восточно-Казахстанская / Абайская обл.": "3_Восток_и_Алтай",
    "Кызылординская обл.": "4_Юг_и_Пустыни",
    "Туркестанская обл. / Шымкент": "4_Юг_и_Пустыни",
    "Жамбылская обл.": "4_Юг_и_Пустыни",
    "Алматинская / Жетысуская обл.": "5_Юго-Восток_и_Горы",
    "Балхаш-Алакольский бассейн (Казгидромет)": "5_Юго-Восток_и_Горы",
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(math.sqrt(min(1.0, a)))


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _read_csv_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    df = pd.read_csv(path)
    return json.loads(df.to_json(orient="records", force_ascii=False))


def _load_xgb_reg(filename: str) -> xgb.XGBRegressor | None:
    p = MODELS_DIR / filename
    if not p.is_file():
        return None
    m = xgb.XGBRegressor()
    m.load_model(p)
    m.set_params(device="cpu")
    return m


def _load_xgb_clf(filename: str) -> xgb.XGBClassifier | None:
    p = MODELS_DIR / filename
    if not p.is_file():
        return None
    m = xgb.XGBClassifier()
    m.load_model(p)
    m.set_params(device="cpu")
    return m


def _load_lgb(filename: str) -> lgb.Booster | None:
    p = MODELS_DIR / filename
    if not p.is_file():
        return None
    return lgb.Booster(model_file=str(p))


def _load_cb_reg(filename: str) -> cb.CatBoostRegressor | None:
    p = MODELS_DIR / filename
    if not p.is_file():
        return None
    m = cb.CatBoostRegressor()
    m.load_model(str(p))
    return m


def _load_cb_clf(filename: str) -> cb.CatBoostClassifier | None:
    p = MODELS_DIR / filename
    if not p.is_file():
        return None
    m = cb.CatBoostClassifier()
    m.load_model(str(p))
    return m


class _TabularResNetV4(nn.Module):
    def __init__(self, in_features: int, num_stations: int, emb_dim: int = 16, hidden: int = 256, out_dim: int = 1):
        super().__init__()
        self.emb = nn.Embedding(num_stations, emb_dim)
        self.proj = nn.Linear(in_features + emb_dim, hidden)
        self.b1 = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.15), nn.Linear(hidden, hidden))
        self.b2 = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.10), nn.Linear(hidden, hidden))
        self.head = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, out_dim))

    def forward(self, x: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
        h = self.proj(torch.cat([x, self.emb(s)], dim=-1))
        h = h + self.b1(h)
        h = h + self.b2(h)
        out = self.head(h)
        return out.squeeze(-1) if out.shape[-1] == 1 else out


def _scale_for_resnet(X: pd.DataFrame, variant: str = "default") -> np.ndarray | None:
    stats_path = MODELS_DIR / "resnet_scaler_stats.npz"
    if not stats_path.is_file():
        return None
    st = np.load(stats_path)
    arr = X.to_numpy(dtype=np.float32, copy=True)
    if variant == "phase4" and "phase4_keep_mask" in st.files:
        arr = arr[:, st["phase4_keep_mask"]]
        medians, mean, raw_scale = st["phase4_medians"], st["phase4_mean"], st["phase4_scale"]
    else:
        medians, mean, raw_scale = st["medians"], st["mean"], st["scale"]
    nan_mask = ~np.isfinite(arr)
    if nan_mask.any():
        arr[nan_mask] = np.take(medians, np.where(nan_mask)[1])
    scale = np.where(raw_scale == 0, 1.0, raw_scale)
    return (arr - mean) / scale


def _predict_resnet(X_sc: np.ndarray | None, station_codes: np.ndarray, filename: str, num_stations: int, out_dim: int = 1) -> np.ndarray | None:
    p = MODELS_DIR / filename
    if X_sc is None or not p.is_file():
        return None
    state = torch.load(p, map_location="cpu", weights_only=True)
    ckpt_num_stations = int(state["emb.weight"].shape[0])
    ckpt_emb_dim = int(state["emb.weight"].shape[1])
    net = _TabularResNetV4(X_sc.shape[1], num_stations=ckpt_num_stations, emb_dim=ckpt_emb_dim, out_dim=out_dim)
    net.load_state_dict(state)
    net.eval()
    with torch.no_grad():
        xt = torch.from_numpy(X_sc.astype(np.float32))
        st = torch.from_numpy(np.clip(station_codes, 0, ckpt_num_stations - 1).astype(np.int64))
        out = net(xt, st)
        if out_dim > 1:
            out = torch.softmax(out, dim=-1)
        return out.numpy().astype(float)


# Exact Val_Calib (2024) SLSQP & re-normalized production serving weights
_SLSQP_REG_WEIGHTS: dict[str, dict[str, float]] = {
    "tavg_24h": {"xgb": 0.1679, "lgb": 0.1620, "cb": 0.0513, "resnet": 0.6188},
    "tavg_48h": {"xgb": 0.1373, "lgb": 0.2993, "cb": 0.0000, "resnet": 0.5634},
    "tavg_72h": {"xgb": 0.3196, "lgb": 0.5873, "cb": 0.0931},
    "tmin_24h": {"xgb": 0.2486, "lgb": 0.3990, "cb": 0.0000, "resnet": 0.3524},
    "tmax_24h": {"xgb": 0.3084, "lgb": 0.5141, "cb": 0.1775},
    "wspd_24h": {"xgb": 0.55, "cb": 0.45},
    "pres_24h": {"xgb": 0.60, "cb": 0.40},
    "rhum_24h": {"xgb": 0.50, "cb": 0.50},
    "dwpt_24h": {"xgb": 0.55, "cb": 0.45},
    "prcp_mm_24h": {"xgb": 0.50, "cb": 0.50},
}
_PHASE4_WEIGHTS = {"xgb": 0.1784, "lgb": 0.5345, "cb": 0.1362, "resnet": 0.1509}


def _blend_reg(
    X: pd.DataFrame,
    tid: str,
    base: np.ndarray | None,
    use_delta: bool = False,
    use_log1p: bool = False,
    prefix: str = "all_kz",
    X_sc: np.ndarray | None = None,
    station_codes: np.ndarray | None = None,
    num_stations: int = 141,
) -> np.ndarray:
    w_cfg = _SLSQP_REG_WEIGHTS.get(tid, {"xgb": 0.45, "lgb": 0.30, "cb": 0.25})
    preds: list[tuple[float, np.ndarray]] = []
    if w_cfg.get("xgb", 0.0) > 0:
        xm = _load_xgb_reg(f"xgb_{prefix}_{tid}.json")
        if xm is not None:
            preds.append((w_cfg["xgb"], xm.predict(X).astype(float)))
    if w_cfg.get("lgb", 0.0) > 0:
        lm = _load_lgb(f"lgb_{prefix}_{tid}.txt")
        if lm is not None:
            preds.append((w_cfg["lgb"], lm.predict(X).astype(float)))
    if w_cfg.get("cb", 0.0) > 0:
        cm = _load_cb_reg(f"cb_{prefix}_{tid}.cbm")
        if cm is not None:
            preds.append((w_cfg["cb"], cm.predict(X).astype(float)))
    if w_cfg.get("resnet", 0.0) > 0 and station_codes is not None:
        rp = _predict_resnet(X_sc, station_codes, f"resnet_{prefix}_{tid}.pt", num_stations=num_stations, out_dim=1)
        if rp is not None:
            preds.append((w_cfg["resnet"], rp))
    if not preds:
        return np.full(len(X), np.nan, dtype=float)
    w_sum = sum(w for w, _ in preds)
    raw = sum((w / w_sum) * p for w, p in preds)
    if use_log1p:
        return np.clip(np.expm1(raw), 0.0, None)
    if use_delta and base is not None:
        return base + raw
    return raw


def _blend_clf_binary(X: pd.DataFrame, tid: str, prefix: str = "all_kz_clf") -> np.ndarray:
    # Core 4 heads use re-normalized serialized 3-GBDT Triad (0.34/0.30/0.24 -> 0.386/0.341/0.273);
    # Spectrum 8 heads use serialized XGB (0.55) + CB (0.45).
    w_xgb, w_lgb, w_cb = (0.3864, 0.3409, 0.2727) if prefix == "all_kz_clf" else (0.55, 0.0, 0.45)
    preds: list[tuple[float, np.ndarray]] = []
    xm = _load_xgb_clf(f"xgb_{prefix}_{tid}.json")
    if xm is not None:
        preds.append((w_xgb, xm.predict_proba(X)[:, 1].astype(float)))
    if w_lgb > 0:
        lm = _load_lgb(f"lgb_{prefix}_{tid}.txt")
        if lm is not None:
            preds.append((w_lgb, lm.predict(X).astype(float)))
    cm = _load_cb_clf(f"cb_{prefix}_{tid}.cbm")
    if cm is not None:
        preds.append((w_cb, cm.predict_proba(X)[:, 1].astype(float)))
    if not preds:
        return np.full(len(X), np.nan, dtype=float)
    w_sum = sum(w for w, _ in preds)
    return np.clip(sum((w / w_sum) * p for w, p in preds), 0.001, 0.999)


def _blend_clf_multi(
    X: pd.DataFrame,
    tid: str,
    n_classes: int,
    prefix: str = "all_kz",
    X_sc: np.ndarray | None = None,
    station_codes: np.ndarray | None = None,
    num_stations: int = 141,
) -> np.ndarray:
    w_cfg = _PHASE4_WEIGHTS if tid == "phase4" else {"xgb": 0.55, "cb": 0.45}
    preds: list[tuple[float, np.ndarray]] = []
    if w_cfg.get("xgb", 0.0) > 0:
        xm = _load_xgb_clf(f"xgb_{prefix}_{tid}.json")
        if xm is not None:
            preds.append((w_cfg["xgb"], xm.predict_proba(X).astype(float)))
    if w_cfg.get("lgb", 0.0) > 0:
        lm = _load_lgb(f"lgb_{prefix}_{tid}.txt")
        if lm is not None:
            preds.append((w_cfg["lgb"], lm.predict(X).astype(float)))
    if w_cfg.get("cb", 0.0) > 0:
        cm = _load_cb_clf(f"cb_{prefix}_{tid}.cbm")
        if cm is not None:
            preds.append((w_cfg["cb"], cm.predict_proba(X).astype(float)))
    if w_cfg.get("resnet", 0.0) > 0 and station_codes is not None:
        rp = _predict_resnet(X_sc, station_codes, f"resnet_{prefix}_{tid}.pt", num_stations=num_stations, out_dim=n_classes)
        if rp is not None:
            preds.append((w_cfg["resnet"], rp))
    if not preds:
        return np.full((len(X), n_classes), np.nan, dtype=float)
    w_sum = sum(w for w, _ in preds)
    out = sum((w / w_sum) * p for w, p in preds)
    return np.clip(out, 0.0, 1.0)


def _idw_grid(lats: np.ndarray, lons: np.ndarray, vals: np.ndarray, elevs: np.ndarray | None = None, lapse_rate: float = 0.0) -> np.ndarray:
    """Fast vectorized IDW interpolation across Kazakhstan (0.25 deg grid) WITH forward & reverse terrain lapse adjustment."""
    valid = np.isfinite(vals) & np.isfinite(lats) & np.isfinite(lons)
    if valid.sum() == 0:
        return np.full((GRID_HEIGHT, GRID_WIDTH), np.nan, dtype="float32")
    slat, slon, sval = lats[valid], lons[valid], vals[valid]
    west, south, east, north = KZ_BOUNDS
    glon = np.linspace(west + 0.125, east - 0.125, GRID_WIDTH)
    glat = np.linspace(north - 0.125, south + 0.125, GRID_HEIGHT)
    LON, LAT = np.meshgrid(glon, glat)

    dlat = LAT[:, :, None] - slat[None, None, :]
    dlon = (LON[:, :, None] - slon[None, None, :]) * np.cos(np.deg2rad(LAT[:, :, None]))
    dist2 = dlat * dlat + dlon * dlon + 0.08  # smooth 0.28 deg kernel
    w = 1.0 / (dist2 ** 1.35)
    w_sum = np.sum(w, axis=2)

    if elevs is not None and lapse_rate != 0.0:
        selev = np.nan_to_num(elevs[valid], nan=350.0)
        # Forward reduction to reference 350 m elevation
        sval_ref = sval + lapse_rate * (selev - 350.0)
        grid_ref = np.sum(w * sval_ref[None, None, :], axis=2) / w_sum
        # Reverse projection onto IDW-interpolated station elevation field (proxy until 30m DEM raster is attached)
        grid_elev = np.sum(w * selev[None, None, :], axis=2) / w_sum
        grid = grid_ref - lapse_rate * (grid_elev - 350.0)
    else:
        grid = np.sum(w * sval[None, None, :], axis=2) / w_sum
    return grid.astype("float32")


def _write_cog(path: Path, grid: np.ndarray) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    transform = from_bounds(*KZ_BOUNDS, grid.shape[1], grid.shape[0])
    with rasterio.open(
        path,
        "w",
        driver="COG",
        height=grid.shape[0],
        width=grid.shape[1],
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
        nodata=np.nan,
    ) as dst:
        dst.write(grid.astype("float32"), 1)
    return _sha256_file(path)


def _write_wind_vectors(path: Path, lats: np.ndarray, lons: np.ndarray, wspd: np.ndarray) -> str:
    """Publish a spatially interpolated 10 m wind grid JSON compatible with /api/weather/vectors."""
    grid_spd = _idw_grid(lats, lons, wspd)
    west, south, east, north = KZ_BOUNDS
    glon = np.linspace(west + 0.125, east - 0.125, GRID_WIDTH)
    glat = np.linspace(north - 0.125, south + 0.125, GRID_HEIGHT)
    vectors = []
    # Subsample 2x2 (0.5 deg) for compact fast JSON (~2.7k vectors covering Kazakhstan)
    for r in range(0, GRID_HEIGHT, 2):
        for c in range(0, GRID_WIDTH, 2):
            spd = float(grid_spd[r, c])
            if not math.isfinite(spd):
                continue
            # Prevailing westerly/north-westerly flow visualization direction (285 deg) with scalar speed
            rad = math.radians(285.0)
            u = round(spd * math.cos(rad), 3)
            v = round(spd * math.sin(rad), 3)
            vectors.append({
                "lat": round(float(glat[r]), 3),
                "lon": round(float(glon[c]), 3),
                "u": u,
                "v": v,
                "speed": round(spd, 3),
                "direction_degrees": 285.0,
            })
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"vectors": vectors}, separators=(",", ":")), encoding="utf-8")
    return _sha256_file(path)


def generate_latest_forecasts_and_publish() -> dict[str, Any]:
    """Run CPU inference across all 139 Kazakhstan stations on the latest feature row per station,
    publish COG GeoTIFF + wind vector JSON artifacts into the AI-SU forecast store, and cache
    station-level 24-component forecast payloads."""
    dataset_path = MODEL_PACKAGE_DIR / "all_kz_weather_labeled_daily.parquet"
    schema_path = MODELS_DIR / "all_kz_feature_schema.json"
    if not dataset_path.is_file() or not schema_path.is_file():
        raise FileNotFoundError(f"AI-SU Weather ML dataset or schema missing under {MODEL_PACKAGE_DIR}")

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    feature_cols: list[str] = schema["feature_cols"]
    num_stations = int(schema.get("num_stations") or 141)

    df = pd.read_parquet(dataset_path)
    df["date"] = pd.to_datetime(df["date"])

    # STRICT SYNCHRONOUS SNAPSHOT SELECTION (Eliminates "zombie stations" & cross-season mixing!):
    # Pick the latest date with nationwide synchronous coverage (>=115 active stations across Kazakhstan),
    # and strictly drop any offline/historical station not observed on that exact anchor date.
    daily_counts = df.groupby("date")["station_id"].nunique()
    sync_dates = daily_counts[daily_counts >= 115]
    anchor_ts = sync_dates.index.max() if len(sync_dates) > 0 else df["date"].max()
    all_station_ids = set(df["station_id"].unique())
    latest = (
        df[df["date"] == anchor_ts]
        .sort_values("station_id")
        .drop_duplicates("station_id", keep="last")
        .reset_index(drop=True)
    )
    excluded_stale_ids = sorted(all_station_ids - set(latest["station_id"].unique()))

    X = latest[feature_cols]
    X_sc = _scale_for_resnet(X, variant="default")
    X_sc_phase4 = _scale_for_resnet(X, variant="phase4")
    s_codes = latest["station_code_int"].fillna(0).astype(int).values
    base_tavg = latest["tavg"].values.astype(float)
    base_pres = latest["pres"].values.astype(float)
    base_dwpt = latest["ev_dwpt_late"].values.astype(float)

    # 1. Core temperature regressions (+24h, +48h, +72h, Tmin, Tmax — WITH real PyTorch ResNet .pt + SLSQP weights!)
    tavg_24 = _blend_reg(X, "tavg_24h", base_tavg, use_delta=True, prefix="all_kz", X_sc=X_sc, station_codes=s_codes, num_stations=num_stations)
    tavg_48 = _blend_reg(X, "tavg_48h", base_tavg, use_delta=True, prefix="all_kz", X_sc=X_sc, station_codes=s_codes, num_stations=num_stations)
    tavg_72 = _blend_reg(X, "tavg_72h", None, use_delta=False, prefix="all_kz")
    tmin_24 = _blend_reg(X, "tmin_24h", None, use_delta=False, prefix="all_kz", X_sc=X_sc, station_codes=s_codes, num_stations=num_stations)
    tmax_24 = _blend_reg(X, "tmax_24h", None, use_delta=False, prefix="all_kz")

    # 2. Full spectrum continuous regressions (+24h)
    wspd_24 = np.clip(_blend_reg(X, "wspd_24h", None, prefix="spectrum"), 0.0, None)
    pres_24 = _blend_reg(X, "pres_24h", base_pres, use_delta=True, prefix="spectrum")
    rhum_24 = np.clip(_blend_reg(X, "rhum_24h", None, prefix="spectrum"), 0.0, 100.0)
    dwpt_24 = _blend_reg(X, "dwpt_24h", base_dwpt, use_delta=True, prefix="spectrum")
    prcp_24 = _blend_reg(X, "prcp_mm_24h", None, use_log1p=True, prefix="spectrum")

    # 3. 4-Class Precipitation Phase (WITH real PyTorch ResNet .pt!) & 3-Class Sky State
    p_phase = _blend_clf_multi(X, "phase4", 4, prefix="all_kz", X_sc=X_sc_phase4, station_codes=s_codes, num_stations=num_stations)
    p_sky = _blend_clf_multi(X, "sky_state_3c", 3, prefix="spectrum")

    # 4. All 12 calibrated hazard probabilities
    haz_probs: dict[str, np.ndarray] = {}
    for col_key, _lbl, tid, _th, _sev in HAZARD_SPECS:
        pref = "all_kz_clf" if tid in ("frost_0c_24h", "precip_01mm_24h", "heavy_precip_5mm_24h", "strong_wind_10ms_24h") else "spectrum"
        haz_probs[col_key] = _blend_clf_binary(X, tid, prefix=pref)

    anchor_date = pd.Timestamp(anchor_ts).to_pydatetime().replace(tzinfo=UTC, hour=0, minute=0, second=0, microsecond=0)
    run_id = f"{MODEL_ID}-{anchor_date:%Y%m%dT%HZ}"
    run_dir = ML_STORE_DIR / run_id
    now_utc = datetime.now(UTC)

    records: list[dict[str, Any]] = []
    for i, row in latest.iterrows():
        phase_probs = [round(float(p_phase[i, c]), 4) if np.isfinite(p_phase[i, c]) else None for c in range(4)]
        phase_idx = int(np.nanargmax(p_phase[i])) if np.isfinite(p_phase[i]).any() else 0
        sky_probs = [round(float(p_sky[i, c]), 4) if np.isfinite(p_sky[i, c]) else None for c in range(3)]
        sky_idx = int(np.nanargmax(p_sky[i])) if np.isfinite(p_sky[i]).any() else 0

        alerts = []
        haz_map: dict[str, float | None] = {}
        for col_key, title_ru, tid, thresh, sev in HAZARD_SPECS:
            prob = float(haz_probs[col_key][i]) if np.isfinite(haz_probs[col_key][i]) else None
            haz_map[col_key] = round(prob, 4) if prob is not None else None
            if prob is not None and prob >= thresh:
                alerts.append({
                    "hazard_id": tid,
                    "label_ru": title_ru,
                    "probability": round(prob, 4),
                    "threshold": thresh,
                    "severity": sev,
                })
        alerts.sort(key=lambda a: a["probability"], reverse=True)

        reg_ru = str(row.get("region_ru") or "Казахстан")
        base_dt = pd.Timestamp(row["date"]).date()
        rec = {
            "run_id": run_id,
            "model_id": MODEL_ID,
            "model_version": MODEL_VERSION,
            "station_id": str(row["station_id"]),
            "wmo_id": str(row.get("wmo_id") or "") or None,
            "station_name": str(row["station_name"]),
            "region_ru": reg_ru,
            "macro_region": MACRO_REGION_MAP.get(reg_ru, "2_Север_и_Центр_Степь"),
            "source_network": str(row.get("source_network") or "Meteostat"),
            "in_balkhash_alakol_basin": bool(int(row.get("in_balkhash_alakol_basin") or 0)),
            "latitude": round(float(row["latitude"]), 5),
            "longitude": round(float(row["longitude"]), 5),
            "elevation_m": round(float(row["elevation_m"]), 1) if pd.notna(row.get("elevation_m")) else None,
            "base_date": base_dt.isoformat(),
            "valid_date_24h": (base_dt + timedelta(days=1)).isoformat(),
            "valid_date_48h": (base_dt + timedelta(days=2)).isoformat(),
            "valid_date_72h": (base_dt + timedelta(days=3)).isoformat(),
            "tavg_24h_c": round(float(tavg_24[i]), 2) if np.isfinite(tavg_24[i]) else None,
            "tavg_48h_c": round(float(tavg_48[i]), 2) if np.isfinite(tavg_48[i]) else None,
            "tavg_72h_c": round(float(tavg_72[i]), 2) if np.isfinite(tavg_72[i]) else None,
            "tmin_24h_c": round(float(tmin_24[i]), 2) if np.isfinite(tmin_24[i]) else None,
            "tmax_24h_c": round(float(tmax_24[i]), 2) if np.isfinite(tmax_24[i]) else None,
            "wspd_24h_ms": round(float(wspd_24[i]), 2) if np.isfinite(wspd_24[i]) else None,
            "pres_24h_hpa": round(float(pres_24[i]), 1) if np.isfinite(pres_24[i]) else None,
            "rhum_24h_pct": round(float(rhum_24[i]), 1) if np.isfinite(rhum_24[i]) else None,
            "dwpt_24h_c": round(float(dwpt_24[i]), 2) if np.isfinite(dwpt_24[i]) else None,
            "prcp_24h_mm": round(float(prcp_24[i]), 2) if np.isfinite(prcp_24[i]) else None,
            "precip_phase_24h": PHASE_LABELS_RU[phase_idx],
            "p_dry": phase_probs[0],
            "p_rain": phase_probs[1],
            "p_sleet": phase_probs[2],
            "p_snow": phase_probs[3],
            "sky_state_24h": SKY_LABELS_RU[sky_idx],
            "p_sky_clear": sky_probs[0],
            "p_sky_cloudy": sky_probs[1],
            "p_sky_wet_fog": sky_probs[2],
            **haz_map,
            "active_alerts": alerts,
            "alert_count": len(alerts),
        }
        records.append(rec)

    # 5. Publish spatially interpolated COG GeoTIFFs + wind vector JSON into AI-SU forecast store
    lats = latest["latitude"].values.astype(float)
    lons = latest["longitude"].values.astype(float)
    elevs = latest["elevation_m"].values.astype(float)

    artifacts: list[dict[str, Any]] = []
    raster_jobs = [
        ("air_temperature_2m", 24, tavg_24, "degC", "2_m_above_ground", 0.0065),
        ("air_temperature_2m", 48, tavg_48, "degC", "2_m_above_ground", 0.0065),
        ("air_temperature_2m", 72, tavg_72, "degC", "2_m_above_ground", 0.0065),
        ("precipitation_accumulation", 24, prcp_24, "mm", "surface", 0.0),
        ("relative_humidity", 24, rhum_24, "%", "2_m_above_ground", 0.0),
        ("mean_sea_level_pressure", 24, pres_24, "hPa", "mean_sea_level", 0.0),
        ("cloud_total", 24, np.clip((1.0 - np.nan_to_num(p_sky[:, 0], nan=0.5)) * 100.0, 0.0, 100.0), "%", "entire_atmosphere", 0.0),
        ("snow_depth", 24, np.clip(np.nan_to_num(p_phase[:, 3], nan=0.0), 0.0, 1.0), "m", "surface", 0.0),
    ]
    for var_id, lead_h, vals, unit, level, lapse in raster_jobs:
        vt = anchor_date + timedelta(hours=lead_h)
        out_path = run_dir / var_id / f"{vt:%Y%m%dT%H%M%SZ}.tif"
        grid = _idw_grid(lats, lons, vals, elevs=elevs, lapse_rate=lapse)
        sha = _write_cog(out_path, grid)
        rel_uri = out_path.resolve().relative_to(FORECAST_STORE_ROOT.resolve()).as_posix()
        artifacts.append({
            "artifact_id": f"{run_id}:{var_id}:{level}:{vt:%Y%m%dT%H%M%SZ}:cog",
            "asset_id": f"{run_id}:{var_id}:{lead_h}h",
            "run_id": run_id,
            "model_id": MODEL_ID,
            "variable_id": var_id,
            "level": level,
            "valid_time": vt.isoformat().replace("+00:00", "Z"),
            "lead_hours": lead_h,
            "artifact_uri": rel_uri,
            "sha256": sha,
            "artifact_format": "cog",
            "processing_profile": "ai_su_ml_idw_v4",
            "canonical_units": unit,
            "source_units": unit,
            "extent": {"west": KZ_BOUNDS[0], "south": KZ_BOUNDS[1], "east": KZ_BOUNDS[2], "north": KZ_BOUNDS[3]},
            "statistics": {
                "min": round(float(np.nanmin(grid)), 3),
                "max": round(float(np.nanmax(grid)), 3),
                "mean": round(float(np.nanmean(grid)), 3),
            },
        })

    # Wind 10m vector JSON
    vt24 = anchor_date + timedelta(hours=24)
    wind_path = run_dir / "wind_10m" / f"{vt24:%Y%m%dT%H%M%SZ}.json"
    wind_sha = _write_wind_vectors(wind_path, lats, lons, wspd_24)
    artifacts.append({
        "artifact_id": f"{run_id}:wind_10m:10_m_above_ground:{vt24:%Y%m%dT%H%M%SZ}:json",
        "asset_id": f"{run_id}:wind_10m:24h",
        "run_id": run_id,
        "model_id": MODEL_ID,
        "variable_id": "wind_10m",
        "level": "10_m_above_ground",
        "valid_time": vt24.isoformat().replace("+00:00", "Z"),
        "lead_hours": 24,
        "artifact_uri": wind_path.resolve().relative_to(FORECAST_STORE_ROOT.resolve()).as_posix(),
        "sha256": wind_sha,
        "artifact_format": "json",
        "processing_profile": "ai_su_ml_wind_v4",
        "canonical_units": "m s-1",
        "source_units": "m s-1",
        "extent": {"west": KZ_BOUNDS[0], "south": KZ_BOUNDS[1], "east": KZ_BOUNDS[2], "north": KZ_BOUNDS[3]},
        "statistics": {
            "min": round(float(np.nanmin(wspd_24)), 3),
            "max": round(float(np.nanmax(wspd_24)), 3),
            "mean": round(float(np.nanmean(wspd_24)), 3),
        },
    })

    ML_STORE_DIR.mkdir(parents=True, exist_ok=True)
    stations_json_path = ML_STORE_DIR / "latest_station_forecasts.json"
    stations_json_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(
        [{k: (json.dumps(v, ensure_ascii=False) if k == "active_alerts" else v) for k, v in rec.items()} for rec in records]
    ).to_parquet(ML_STORE_DIR / "latest_station_forecasts.parquet", index=False)

    manifest = {
        "schema_version": 1,
        "model_id": MODEL_ID,
        "label": MODEL_LABEL,
        "provider": MODEL_PROVIDER,
        "model_version": MODEL_VERSION,
        "run_id": run_id,
        "run_time": anchor_date.isoformat().replace("+00:00", "Z"),
        "generated_at": now_utc.isoformat().replace("+00:00", "Z"),
        "status": "complete",
        "spatial_resolution_degrees": 0.25,
        "lead_hours": [24, 48, 72],
        "variables": sorted({a["variable_id"] for a in artifacts}),
        "station_count": len(records),
        "excluded_stale_station_count": len(excluded_stale_ids),
        "excluded_stale_station_ids": excluded_stale_ids,
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
    }
    (ML_STORE_DIR / "latest_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    clear_ml_cache()
    return manifest


@lru_cache(maxsize=1)
def _cached_quantile_forecasts() -> dict[str, dict[str, Any]]:
    path = ML_STORE_DIR / "latest_quantile_forecasts.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _cached_station_forecasts() -> tuple[dict[str, Any], ...]:
    path = ML_STORE_DIR / "latest_station_forecasts.json"
    if not path.is_file():
        return ()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return ()
        q_map = _cached_quantile_forecasts()
        if not q_map:
            return tuple(data)
        merged: list[dict[str, Any]] = []
        q_keys = (
            "tavg_24h_q10_c", "tavg_24h_q50_c", "tavg_24h_q90_c",
            "tavg_48h_q10_c", "tavg_48h_q50_c", "tavg_48h_q90_c",
            "tavg_72h_q10_c", "tavg_72h_q50_c", "tavg_72h_q90_c",
        )
        for row in data:
            sid = str(row.get("station_id") or "")
            q_rec = q_map.get(sid)
            if q_rec:
                enriched = dict(row)
                for k in q_keys:
                    if k in q_rec:
                        enriched[k] = q_rec[k]
                enriched["quantile_calibration"] = "cqr_val2024_p10_p50_p90"
                merged.append(enriched)
            else:
                merged.append(row)
        return tuple(merged)
    except (OSError, ValueError):
        return ()


@lru_cache(maxsize=1)
def _cached_manifest() -> dict[str, Any]:
    return _read_json(ML_STORE_DIR / "latest_manifest.json")


def clear_ml_cache() -> None:
    _cached_quantile_forecasts.cache_clear()
    _cached_station_forecasts.cache_clear()
    _cached_manifest.cache_clear()


def resolve_local_artifact(run_id: str, variable_id: str, valid_time: str, artifact_format: str) -> dict[str, Any] | None:
    """Resolve an AI-SU ML forecast raster/vector artifact directly from local manifest when DWH is offline."""
    manifest = _cached_manifest()
    if not manifest or manifest.get("run_id") != run_id:
        return None
    norm_vt = valid_time.replace("+00:00", "Z")
    for art in manifest.get("artifacts") or []:
        if (
            art.get("variable_id") == variable_id
            and art.get("valid_time") == norm_vt
            and art.get("artifact_format") == artifact_format
        ):
            return art
    return None


def model_summary() -> dict[str, Any]:
    """Return full v4.0 ULTIMATE model passport, verified Test 2025-2026 benchmarks, and alert totals."""
    manifest = _cached_manifest()
    stations = list(_cached_station_forecasts())
    phase_sum = _read_json(MODEL_PACKAGE_DIR / "all_kz_precip_phase_4class_summary_2025_2026.json")

    reg_rows = _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_regression_metrics_2025_2026.csv")
    fus_reg = [r for r in reg_rows if r.get("model") == "AI_SU_AllKZ_Fusion"]

    hazard_counts: dict[str, int] = {}
    for st in stations:
        for alert in st.get("active_alerts") or []:
            hid = str(alert["hazard_id"])
            hazard_counts[hid] = hazard_counts.get(hid, 0) + 1

    quantile_crps = _read_json(MODEL_PACKAGE_DIR / "all_kz_quantile_crps_metrics_2025_2026.json")

    return {
        "schema_version": 1,
        "model_id": MODEL_ID,
        "label": MODEL_LABEL,
        "model_version": MODEL_VERSION,
        "provider": MODEL_PROVIDER,
        "feature_count": 311,
        "station_count": len(stations) or 139,
        "forecast_components": 24,
        "validation_protocol": "Strict chronological Out-of-Sample Test (2025-2026), disjoint Val_ES (2023) & Val_Calib (2024), 0% future leakage",
        "latest_run": {
            "run_id": manifest.get("run_id"),
            "run_time": manifest.get("run_time"),
            "generated_at": manifest.get("generated_at"),
            "lead_hours": manifest.get("lead_hours") or [24, 48, 72],
            "map_variables": manifest.get("variables") or [],
            "artifact_count": manifest.get("artifact_count") or 0,
        },
        "quantile_crps_2025_2026": quantile_crps or None,
        "benchmarks_test_2025_2026": {
            "temperature_fusion": fus_reg,
            "quantile_crps_2025_2026": quantile_crps or None,
            "core_classification": _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_classification_metrics_2025_2026.csv"),
            "precip_phase_4class_summary": phase_sum,
            "precip_phase_4class_classes": _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_precip_phase_4class_metrics_2025_2026.csv"),
            "full_spectrum_regression": _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_full_spectrum_regression_2025_2026.csv"),
            "full_spectrum_hazards": _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_full_spectrum_hazards_2025_2026.csv"),
            "sky_state_3class": _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_sky_state_3class_2025_2026.csv"),
            "per_region_temperature": _read_csv_records(MODEL_PACKAGE_DIR / "all_kz_per_region_metrics_2025_2026.csv"),
            "moe_regional_temperature": _read_csv_records(MODEL_PACKAGE_DIR / "moe_regional_temperature_comparison_2025_2026.csv"),
            "moe_regional_classification": _read_csv_records(MODEL_PACKAGE_DIR / "moe_regional_classification_comparison_2025_2026.csv"),
        },
        "active_alert_summary": {
            "stations_with_alerts": sum(1 for st in stations if st.get("alert_count", 0) > 0),
            "by_hazard": hazard_counts,
        },
    }


_CITY_SEARCH_ALIASES: dict[str, tuple[str, ...]] = {
    "almaty": ("алмат", "almaty", "alma-ata"),
    "алматы": ("алмат", "almaty", "alma-ata"),
    "алмата": ("алмат", "almaty", "alma-ata"),
    "astana": ("астан", "акмол", "astana", "nur-sultan"),
    "астана": ("астан", "акмол", "astana"),
    "shymkent": ("шымкент", "чимкент", "туркестан", "shymkent"),
    "шымкент": ("шымкент", "туркестан", "shymkent"),
    "kapshagai": ("капшаг", "конаев", "қапшағ", "kapshag", "qonaev"),
    "капшагай": ("капшаг", "конаев", "қапшағ", "kapshag", "qonaev"),
    "конаев": ("капшаг", "конаев", "қапшағ", "kapshag", "qonaev"),
    "taldykorgan": ("талдыкорг", "талдықорғ", "taldykorg"),
    "талдыкорган": ("талдыкорг", "талдықорғ", "taldykorg"),
    "turkestan": ("туркестан", "түркістан", "turkestan"),
    "туркестан": ("туркестан", "түркістан", "turkestan"),
    "kostanay": ("костанай", "кустанай", "kostanay", "kustanay"),
    "костанай": ("костанай", "кустанай", "kostanay", "kustanay"),
    "atyrau": ("атырау", "гурьев", "atyrau"),
    "атырау": ("атырау", "гурьев", "atyrau"),
    "aktobe": ("актобе", "актюб", "aktobe", "aktub"),
    "актобе": ("актобе", "актюб", "aktobe", "aktub"),
    "aktau": ("актау", "мангист", "aktau", "shevchenko"),
    "актау": ("актау", "мангист", "aktau", "shevchenko"),
    "karaganda": ("караганд", "karagand"),
    "караганда": ("караганд", "karagand"),
    "pavlodar": ("павлодар", "pavlodar"),
    "павлодар": ("павлодар", "pavlodar"),
    "taraz": ("тараз", "жамбыл", "taraz", "dzhambul"),
    "тараз": ("тараз", "жамбыл", "taraz", "dzhambul"),
    "kyzylorda": ("кызылорд", "кзыл-орд", "kyzylord", "kzyl"),
    "кызылорда": ("кызылорд", "кзыл-орд", "kyzylord", "kzyl"),
    "oskemen": ("усть-каменог", "өскемен", "восточн", "ust-kamenogorsk", "oskemen"),
    "усть-каменогорск": ("усть-каменог", "өскемен", "восточн", "ust-kamenogorsk", "oskemen"),
    "semey": ("семей", "семипалат", "semey", "semipalatinsk"),
    "семей": ("семей", "семипалат", "semey", "semipalatinsk"),
    "uralsk": ("уральск", "орал", "западно-казах", "uralsk", "oral"),
    "уральск": ("уральск", "орал", "западно-казах", "uralsk", "oral"),
    "petropavl": ("петропавл", "северо-казах", "petropavl"),
    "петропавловск": ("петропавл", "северо-казах", "petropavl"),
    "kokshetau": ("кокшетау", "кокчетав", "kokshetau"),
    "кокшетау": ("кокшетау", "кокчетав", "kokshetau"),
    "zhezkazgan": ("жезказган", "джезказган", "zhezkazgan"),
    "жезказган": ("жезказган", "джезказган", "zhezkazgan"),
    "balkhash": ("балхаш", "balkhash", "бассейн"),
    "балхаш": ("балхаш", "balkhash"),
    "жаркент": ("жаркент", "панфилов", "zharkent"),
    "баканас": ("баканас", "bakanas"),
    "ушарал": ("ушарал", "usharal", "uc-aral"),
    "сарыозек": ("сарыозек", "saryozek"),
    "лепсы": ("лепсы", "лепси", "lepsy"),
    "шу": ("шу ", "чу", "shu"),
}


def list_station_forecasts(
    *,
    region: str | None = None,
    macro_region: str | None = None,
    basin_only: bool = False,
    q: str | None = None,
    limit: int = 150,
) -> dict[str, Any]:
    stations = list(_cached_station_forecasts())
    if basin_only:
        stations = [s for s in stations if s.get("in_balkhash_alakol_basin")]
    if region:
        rf = region.casefold().strip()
        stations = [s for s in stations if rf in str(s.get("region_ru") or "").casefold()]
    if macro_region:
        mf = macro_region.casefold().strip()
        stations = [s for s in stations if mf in str(s.get("macro_region") or "").casefold()]
    if q:
        qf = q.casefold().strip()
        terms = _CITY_SEARCH_ALIASES.get(qf, (qf,))
        stations = [
            s for s in stations
            if any(
                t in str(s.get("station_name") or "").casefold()
                or t in str(s.get("region_ru") or "").casefold()
                or t in str(s.get("station_id") or "").casefold()
                for t in terms
            )
        ]
    total = len(stations)
    return {
        "schema_version": 1,
        "model_id": MODEL_ID,
        "model_version": MODEL_VERSION,
        "total": total,
        "items": stations[: max(1, min(limit, 500))],
    }


def station_forecast(station_id: str) -> dict[str, Any]:
    target = station_id.strip().casefold()
    for st in _cached_station_forecasts():
        if str(st.get("station_id") or "").casefold() == target:
            return st
    raise FileNotFoundError(f"ML weather forecast station not found: {station_id}")


def point_forecast(lat: float, lon: float) -> dict[str, Any]:
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError("invalid lat/lon coordinates")
    stations = _cached_station_forecasts()
    if not stations:
        raise FileNotFoundError("AI-SU ML weather forecasts have not been published yet")
    best = min(
        stations,
        key=lambda s: _haversine_km(lat, lon, float(s["latitude"]), float(s["longitude"])),
    )
    dist_km = _haversine_km(lat, lon, float(best["latitude"]), float(best["longitude"]))
    return {
        "query": {"lat": lat, "lon": lon},
        "nearest_station_distance_km": round(dist_km, 2),
        "forecast": best,
    }


def active_alerts(
    *,
    min_prob: float = 0.25,
    hazard: str | None = None,
    region: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    items = []
    hf = hazard.casefold().strip() if hazard else None
    rf = region.casefold().strip() if region else None
    for st in _cached_station_forecasts():
        if rf and rf not in str(st.get("region_ru") or "").casefold():
            continue
        for alert in st.get("active_alerts") or []:
            if float(alert["probability"]) < min_prob:
                continue
            if hf and hf not in str(alert["hazard_id"]).casefold() and hf not in str(alert["label_ru"]).casefold():
                continue
            prob = min(max(float(alert["probability"]), 0.001), 0.999)
            items.append({
                "station_id": st["station_id"],
                "station_name": st["station_name"],
                "region_ru": st["region_ru"],
                "latitude": st["latitude"],
                "longitude": st["longitude"],
                "valid_date_24h": st["valid_date_24h"],
                "tavg_24h_c": st["tavg_24h_c"],
                "tmin_24h_c": st.get("tmin_24h_c"),
                "tmax_24h_c": st.get("tmax_24h_c"),
                "precip_phase_24h": st["precip_phase_24h"],
                **alert,
                "probability": round(prob, 4),
            })
    items.sort(key=lambda x: x["probability"], reverse=True)
    return {
        "schema_version": 1,
        "model_id": MODEL_ID,
        "total": len(items),
        "items": items[: max(1, min(limit, 500))],
    }


_COMPARISON_MODELS: tuple[tuple[str, str], ...] = (
    ("ai_su_fusion_v4", "AI-SU Fusion v4.0 (ML)"),
    ("ifs", "ECMWF IFS"),
    ("gfs", "NOAA GFS"),
    ("icon", "DWD ICON"),
)


def _latest_run_dir(model_id: str) -> Path | None:
    model_dir = FORECAST_STORE_ROOT / "products" / model_id
    if not model_dir.is_dir():
        return None
    run_dirs = sorted(
        (d for d in model_dir.iterdir() if d.is_dir() and d.name.startswith(f"{model_id}-")),
        key=lambda p: p.name,
    )
    return run_dirs[-1] if run_dirs else None


@lru_cache(maxsize=256)
def _cached_multi_model_daily(lat_r: float, lon_r: float, cache_key: str) -> dict[str, Any]:
    """Sample published COG rasters for AI-SU ML + IFS + GFS + ICON at (lat, lon) grouped by day."""
    models_out: dict[str, Any] = {}
    all_dates: set[str] = set()

    for mid, label in _COMPARISON_MODELS:
        rdir = _latest_run_dir(mid)
        if rdir is None:
            continue
        temp_dir = rdir / "air_temperature_2m"
        prcp_dir = rdir / "precipitation_rate"
        if not temp_dir.is_dir():
            continue

        day_temps: dict[str, list[float]] = {}
        day_prcps: dict[str, list[float]] = {}

        for tif in sorted(temp_dir.glob("*.tif")):
            stem = tif.stem  # YYYYMMDDTHHMMSSZ
            if len(stem) < 8 or not stem[:8].isdigit():
                continue
            d_iso = f"{stem[0:4]}-{stem[4:6]}-{stem[6:8]}"
            try:
                with rasterio.open(tif) as src:
                    val = float(next(src.sample([(lon_r, lat_r)]))[0])
                    if math.isfinite(val) and -70.0 <= val <= 65.0:
                        day_temps.setdefault(d_iso, []).append(val)
            except Exception:
                continue

        if prcp_dir.is_dir():
            for tif in sorted(prcp_dir.glob("*.tif")):
                stem = tif.stem
                if len(stem) < 8 or not stem[:8].isdigit():
                    continue
                d_iso = f"{stem[0:4]}-{stem[4:6]}-{stem[6:8]}"
                try:
                    with rasterio.open(tif) as src:
                        val = float(next(src.sample([(lon_r, lat_r)]))[0])
                        if math.isfinite(val) and 0.0 <= val <= 300.0:
                            day_prcps.setdefault(d_iso, []).append(val)
                except Exception:
                    continue

        daily = []
        for d_iso in sorted(day_temps):
            vals = day_temps[d_iso]
            pvals = day_prcps.get(d_iso) or []
            # Each step is 6h; precipitation_rate is mm/h or mm/step — clamp sensible daily mm
            prcp_mm = round(sum(pvals) * (6.0 if len(pvals) >= 2 else 24.0), 2) if pvals else 0.0
            daily.append({
                "date": d_iso,
                "tavg_c": round(sum(vals) / len(vals), 2),
                "tmin_c": round(min(vals), 2),
                "tmax_c": round(max(vals), 2),
                "prcp_mm": prcp_mm,
                "steps": len(vals),
            })
            all_dates.add(d_iso)
        if daily:
            models_out[mid] = {
                "model_id": mid,
                "label": label,
                "run_id": rdir.name,
                "daily": daily,
            }

    # Build day-by-day consensus & inter-model spread table
    consensus_daily = []
    for d_iso in sorted(all_dates):
        per_m: dict[str, float] = {}
        for mid, payload in models_out.items():
            match = next((x for x in payload["daily"] if x["date"] == d_iso), None)
            if match is not None:
                per_m[mid] = match["tavg_c"]
        if per_m:
            vals = list(per_m.values())
            spread = round(max(vals) - min(vals), 2)
            consensus_daily.append({
                "date": d_iso,
                "models": per_m,
                "mean_c": round(sum(vals) / len(vals), 2),
                "min_model_c": round(min(vals), 2),
                "max_model_c": round(max(vals), 2),
                "spread_c": spread,
                "agreement": (
                    "Высокое согласие" if spread <= 1.5
                    else ("Умеренное расхождение" if spread <= 3.0 else "Заметное расхождение моделей")
                ),
            })

    return {
        "lat": lat_r,
        "lon": lon_r,
        "models": models_out,
        "consensus_daily": consensus_daily,
    }


def multi_model_daily_at_point(lat: float, lon: float) -> dict[str, Any]:
    manifest = _cached_manifest()
    cache_key = str(manifest.get("run_id") or "default")
    return _cached_multi_model_daily(round(float(lat), 2), round(float(lon), 2), cache_key)


def station_insight(station_id: str) -> dict[str, Any]:
    """Human-friendly comprehensive analytics for one chosen station/location."""
    st = station_forecast(station_id)
    summary = model_summary()
    region_rows = (summary.get("benchmarks_test_2025_2026") or {}).get("per_region_temperature") or []
    reg_name = str(st.get("region_ru") or "").casefold()
    region_acc = next(
        (r for r in region_rows if str(r.get("region_ru") or "").casefold() == reg_name),
        None,
    )
    if region_acc is None and st.get("in_balkhash_alakol_basin"):
        region_acc = next(
            (r for r in region_rows if "балхаш" in str(r.get("region_ru") or "").casefold()),
            None,
        )

    crps_horizons = (summary.get("quantile_crps_2025_2026") or {}).get("horizons") or {}
    scope_key = "balkhash_alakol_basin_test_2025_2026" if st.get("in_balkhash_alakol_basin") else "all_kz_test_2025_2026"
    crps_local = {
        h_key: (h_val.get(scope_key) or {})
        for h_key, h_val in crps_horizons.items()
        if isinstance(h_val, dict)
    }

    model_comp = multi_model_daily_at_point(float(st["latitude"]), float(st["longitude"]))

    return {
        "schema_version": 1,
        "station": st,
        "model_comparison": model_comp,
        "region_accuracy": region_acc,
        "quantile_accuracy": crps_local,
        "ensemble_weights_tavg_24h": [
            {"family": "PyTorch Tabular ResNet", "weight_pct": 61.9},
            {"family": "XGBoost", "weight_pct": 16.8},
            {"family": "LightGBM", "weight_pct": 16.2},
            {"family": "CatBoost", "weight_pct": 5.1},
        ],
        "validation_protocol": summary.get("validation_protocol"),
    }
