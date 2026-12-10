"""Gambar untuk halaman Hasil: python profile_figs.py  (membaca ../public/profile_model.json)"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

m = json.load(open(os.path.join("..", "public", "profile_model.json")))
out = os.path.join("..", "public", "img")
names = [t["id"] for t in m["topics"]]
INK, ACC = "#1d1d1f", "#fa5400"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#bbb", "axes.labelcolor": INK, "text.color": INK,
                     "xtick.color": INK, "ytick.color": INK})


def save(fig, name):
    fig.savefig(os.path.join(out, name), dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# 1) porsi review yang membahas tiap topik, per bintang (median hotel)
H = np.array([m["heat"][n] for n in names]) * 100
fig, ax = plt.subplots(figsize=(7.2, 4.6))
im = ax.imshow(H, cmap="Oranges", aspect="auto")
ax.set_xticks(range(5), [f"{t}★" for t in range(1, 6)]); ax.set_yticks(range(len(names)), names)
for i in range(H.shape[0]):
    for j in range(5):
        ax.text(j, i, f"{H[i, j]:.0f}%", ha="center", va="center", color="white" if H[i, j] > H.max() * .6 else INK, fontsize=9)
ax.set_title("Rata-rata hotel: % review yang membahas topik", loc="left", fontsize=11, fontweight="bold")
for s in ax.spines.values(): s.set_visible(False)
save(fig, "fig_p1_topik_per_bintang.png")

# 2) matriks kebingungan model tier (hotel hold-out)
C = np.array(m["eval"]["confusion"]); Cn = C / np.maximum(C.sum(1, keepdims=True), 1)
fig, ax = plt.subplots(figsize=(5, 4.4))
ax.imshow(Cn, cmap="Oranges", vmin=0, vmax=1)
for i in range(5):
    for j in range(5):
        ax.text(j, i, f"{C[i, j]}", ha="center", va="center", color="white" if Cn[i, j] > .55 else INK, fontsize=11, fontweight="bold" if i == j else None)
ax.set_xticks(range(5), [f"{t}★" for t in range(1, 6)]); ax.set_yticks(range(5), [f"{t}★" for t in range(1, 6)])
ax.set_xlabel("Bintang yang diperkirakan model"); ax.set_ylabel("Bintang sebenarnya")
ax.set_title(f"Hotel yang belum pernah dilihat model (n={m['eval']['n_test']})", loc="left", fontsize=11, fontweight="bold")
for s in ax.spines.values(): s.set_visible(False)
save(fig, "fig_p2_tier_confusion.png")

# 3) hubungan topik dengan rating review di tiap bintang
A = np.array([[m["assoc"][str(t)]["topics"][n]["coef"] for t in range(1, 6)] for n in names])
P = np.array([[m["assoc"][str(t)]["topics"][n]["p"] for t in range(1, 6)] for n in names])
v = max(abs(A).max(), .1)
fig, ax = plt.subplots(figsize=(7.2, 4.6))
ax.imshow(A, cmap="RdBu", vmin=-v, vmax=v, aspect="auto")
ax.set_xticks(range(5), [f"{t}★" for t in range(1, 6)]); ax.set_yticks(range(len(names)), names)
for i in range(A.shape[0]):
    for j in range(5):
        ax.text(j, i, f"{A[i, j]:+.2f}" + ("" if P[i, j] < .05 else "·"), ha="center", va="center", fontsize=8.5,
                color="white" if abs(A[i, j]) > v * .6 else INK)
ax.set_title("Selisih rating review bila topik dibahas (bintang)", loc="left", fontsize=11, fontweight="bold")
ax.text(0, -0.1, "Titik (·) = belum jelas berbeda dari nol (p ≥ 0,05). Biru = rating lebih tinggi, merah = lebih rendah.", fontsize=8, color="#666", va="top", transform=ax.transAxes)
for s in ax.spines.values(): s.set_visible(False)
save(fig, "fig_p3_topik_vs_rating.png")
print("OK")
