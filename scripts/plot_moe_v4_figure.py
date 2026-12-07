"""Regenerates figure 15_moe_global_vs_5_regional_experts.png from the latest v4.0 ULTIMATE MoE CSVs."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ALL_KZ_DIR = Path(__file__).resolve().parents[1] / "output/weather-all-kazakhstan-20261123"
FIG_OUT = ALL_KZ_DIR / "figures/15_moe_global_vs_5_regional_experts.png"

mt = pd.read_csv(ALL_KZ_DIR / "moe_regional_temperature_comparison_2025_2026.csv")
mc = pd.read_csv(ALL_KZ_DIR / "moe_regional_classification_comparison_2025_2026.csv")
mp = mc[mc["task_id"] == "precip_01mm_24h"].copy()

labels_t = [s.split("_", 1)[1].replace("_", " ") for s in mt["macro_region"]]
labels_p = [s.split("_", 1)[1].replace("_", " ") for s in mp["macro_region"]]

fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.6), dpi=160)
fig.patch.set_facecolor("white")

# Left: Temperature +24h MAE (Global vs Regional Only vs MoE)
x = np.arange(len(labels_t))
w = 0.27
ax = axes[0]
b1 = ax.bar(x - w, mt["global_mae"], w, label="Global Only (XGB v4.0)", color="#94A3B8", edgecolor="#334155", linewidth=0.7)
b2 = ax.bar(x, mt["regional_only_mae"], w, label="Regional Expert Only", color="#60A5FA", edgecolor="#1E40AF", linewidth=0.7)
b3 = ax.bar(x + w, mt["moe_mae"], w, label="Hybrid MoE (Global + Regional)", color="#0F766E", edgecolor="#134E4A", linewidth=0.8)
for i, (g_v, m_v, d_v) in enumerate(zip(mt["global_mae"], mt["moe_mae"], mt["delta_vs_global"])):
    ax.text(i + w, m_v + 0.025, f"{m_v:.3f}°C\n({d_v:+.3f})", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color="#0F766E")
ax.set_xticks(x)
ax.set_xticklabels(labels_t, rotation=18, ha="right", fontsize=8.8)
ax.set_ylabel("MAE +24ч (°C, ниже = лучше)", fontsize=9.5, fontweight="bold")
ax.set_title("Температура +24ч (v4.0): Global vs 5 Regional MoE\n(MoE побеждает во всех 5 макрорегионах РК)", fontsize=10.5, fontweight="bold", color="#1D3557")
ax.set_ylim(0, max(mt["global_mae"].max(), mt["regional_only_mae"].max()) + 0.35)
ax.grid(axis="y", linestyle="--", alpha=0.45)
ax.legend(fontsize=8.2, frameon=True, loc="upper right")

# Right: Precipitation >= 0.1 mm ROC-AUC & F1 (Global vs MoE)
x2 = np.arange(len(labels_p))
w2 = 0.34
ax2 = axes[1]
ax2.bar(x2 - w2 / 2, mp["global_auc"], w2, label="Global Only ROC-AUC", color="#CBD5E1", edgecolor="#475569", linewidth=0.7)
ax2.bar(x2 + w2 / 2, mp["moe_auc"], w2, label="MoE (Global + Regional) ROC-AUC", color="#2563EB", edgecolor="#1E3A8A", linewidth=0.8)
for i, (auc_v, f1_v, acc_v) in enumerate(zip(mp["moe_auc"], mp["moe_f1_pct"], mp["moe_acc_pct"])):
    ax2.text(i + w2 / 2, auc_v + 0.008, f"AUC {auc_v:.3f}\nF1 {f1_v:.1f}%", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color="#1E3A8A")
ax2.set_xticks(x2)
ax2.set_xticklabels(labels_p, rotation=18, ha="right", fontsize=8.8)
ax2.set_ylabel("ROC-AUC (выше = лучше)", fontsize=9.5, fontweight="bold")
ax2.set_title("Осадки ≥ 0.1 мм (v4.0): Global vs 5 Regional MoE\n(Восток/Алтай AUC=0.880, Юго-Восток AUC=0.870)", fontsize=10.5, fontweight="bold", color="#1D3557")
ax2.set_ylim(0.75, 0.93)
ax2.grid(axis="y", linestyle="--", alpha=0.45)
ax2.legend(fontsize=8.2, frameon=True, loc="lower right")

plt.tight_layout()
plt.savefig(FIG_OUT, dpi=160, bbox_inches="tight")
plt.close(fig)
print("Saved updated MoE figure:", FIG_OUT)
