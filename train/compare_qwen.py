"""Bandingkan hasil Qwen3-VL zero-shot dengan model demo (TF-IDF+Ridge+leksikon).

    python compare_qwen.py --data data_clean.csv --qwen qwen_results.jsonl
Output (folder reports/):
    qwen_compare.csv     metrik per aspek (cakupan, kecocokan, korelasi, MAE, AUC)
    benchmark_qwen.csv   rata-rata skor Qwen per aspek x bintang hotel
"""
import argparse
import json
import os

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

from aspect_model import ASPECTS, DEFAULT_MODEL_PATH, load_model, score_text

MIN_N = 5


def auc(y_low, s):
    """AUC untuk membedakan rating <=3 (positif=rating tinggi) dari skor aspek."""
    y = np.asarray(y_low)
    if len(set(y)) < 2:
        return np.nan
    return roc_auc_score(y, s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data_clean.csv")
    ap.add_argument("--qwen", default="qwen_results.jsonl")
    ap.add_argument("--outdir", default="reports")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)

    df = pd.read_csv(a.data)
    q = pd.DataFrame([json.loads(l) for l in open(a.qwen, encoding="utf-8") if l.strip()])
    d = df.merge(q, on="review_key", suffixes=("", "_q"))
    print(f"{len(d)} review punya hasil Qwen.")
    parse_fail = d[ASPECTS].isna().all(axis=1).mean()
    print(f"Gagal parse JSON / semua aspek kosong: {parse_fail:.1%}")

    model = load_model(DEFAULT_MODEL_PATH)
    demo = pd.DataFrame([score_text(t, model) for t in d["review_text"].fillna("")], index=d.index)
    rate_hi = (d["review_rating"] >= 4).astype(int)
    mask_rated = d["review_rating"].isin([1, 2, 3, 4, 5]) & (d["review_rating"] != 3)  # AUC: <=2 vs >=4 lebih bersih
    rows = []
    for asp in ASPECTS:
        qs, ds = d[asp], demo[asp]
        both = qs.notna() & ds.notna()
        row = {
            "aspek": asp,
            "cakupan_qwen": qs.notna().mean(),
            "cakupan_demo": ds.notna().mean(),
            "sepakat_disebut": (qs.notna() == ds.notna()).mean(),
            "n_dua_model": int(both.sum()),
        }
        if both.sum() >= MIN_N:
            row["spearman_qwen_vs_demo"] = spearmanr(qs[both], ds[both])[0]
            row["MAE_qwen_vs_demo"] = (qs[both] - ds[both]).abs().mean()
        for name, s in (("qwen", qs), ("demo", ds)):
            m = s.notna() & mask_rated
            row[f"AUC_{name}"] = auc(rate_hi[m], s[m]) if m.sum() >= MIN_N else np.nan
            row[f"spearman_rating_{name}"] = spearmanr(d.loc[m, "review_rating"], s[m])[0] if m.sum() >= MIN_N else np.nan
        rows.append(row)
    res = pd.DataFrame(rows).round(3)
    res.to_csv(os.path.join(a.outdir, "qwen_compare.csv"), index=False)
    print(res.to_string(index=False))

    bench = (d.melt(id_vars=["hotel_stars"], value_vars=ASPECTS, var_name="aspek", value_name="skor")
               .dropna(subset=["skor"]).groupby(["aspek", "hotel_stars"])["skor"]
               .agg(rata2="mean", n="count").reset_index())
    bench.loc[bench["n"] < MIN_N, "rata2"] = np.nan
    bench.round(3).to_csv(os.path.join(a.outdir, "benchmark_qwen.csv"), index=False)
    print("\nRata-rata Qwen per aspek x bintang:")
    print(bench.pivot(index="aspek", columns="hotel_stars", values="rata2").round(2).to_string())


if __name__ == "__main__":
    main()
