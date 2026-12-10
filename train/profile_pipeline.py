"""Profil hotel: topik teks -> fitur per hotel -> model tier (+ benchmark, asosiasi rating, hotel contoh).

    python profile_pipeline.py --data data_clean.csv      # tulis ../public/profile_model.json + reports/profile_*.csv

Unit analisis = HOTEL (bukan review): tiap hotel punya porsi review yang membahas tiap topik.
Model: regresi logistik multinomial pada porsi topik + wilayah. Evaluasi: hold-out 20% hotel (stratified per bintang).
"""
import argparse
import json
import os
from collections import Counter

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split

from profile_topics import STOP, TOPICS, discover, review_terms, sentence_tokens

MIN_QUALIFIED = 5       # minimal review berteks agar hotel ikut dilatih / dianalisis
MIN_PEER = 8            # minimal hotel per (wilayah,tier) agar benchmark pakai wilayah itu
SEED = 42
NEG_TOPICS = {"Keluhan kebersihan", "Kebisingan"}  # topik berisi keluhan: sering dibahas = sinyal negatif


def topic_matrix(texts, lex):
    names = list(lex)
    sets = {t: set(v) for t, v in lex.items()}
    M = np.zeros((len(texts), len(names)), dtype=np.int8)
    ok = np.zeros(len(texts), dtype=bool)
    for i, t in enumerate(texts):
        terms = review_terms(t)
        ok[i] = len(terms) > 0
        for j, n in enumerate(names):
            M[i, j] = 1 if terms & sets[n] else 0
    return M, ok


def hotel_table(d, M, ok, names):
    rows = []
    for pid, idx in d.groupby("place_id").indices.items():
        idx = idx[ok[idx]]
        if len(idx) < MIN_QUALIFIED:
            continue
        g = d.iloc[idx]
        rows.append({"place_id": pid, "hotel_name": g.hotel_name.iloc[0], "tier": int(g.hotel_stars.iloc[0]),
                     "region": g.region.iloc[0], "n": len(idx), **dict(zip(names, M[idx].mean(0)))})
    return pd.DataFrame(rows)


def features(share_df, names):
    X = share_df[names].to_numpy(float)
    bali = (share_df["region"] == "bali").to_numpy(float)[:, None]
    return np.hstack([X, bali])


def ols_assoc(sub, M, names):
    """rating ~ topik(0/1) + log panjang kata + bali. Kembalikan koef + p (OLS klasik)."""
    X = np.column_stack([np.ones(len(sub)), M, np.log1p(sub.word_count.to_numpy(float)), (sub.region == "bali").to_numpy(float)])
    y = sub.review_rating.to_numpy(float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    dof = len(y) - X.shape[1]
    s2 = res @ res / dof
    cov = s2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    p = 2 * stats.t.sf(np.abs(beta / se), dof)
    return {n: {"coef": float(beta[1 + j]), "p": float(p[1 + j]),
                "ci": [float(beta[1 + j] - 1.96 * se[1 + j]), float(beta[1 + j] + 1.96 * se[1 + j])]}
            for j, n in enumerate(names)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data_clean.csv")
    ap.add_argument("--out", default=os.path.join("..", "public", "profile_model.json"))
    ap.add_argument("--reports", default="reports")
    a = ap.parse_args()
    os.makedirs(a.reports, exist_ok=True)

    d = pd.read_csv(a.data).reset_index(drop=True)
    d["review_text"] = d["review_text"].fillna("")
    d["word_count"] = d["word_count"].fillna(d["review_text"].str.split().str.len())

    lex, members, n_sent = discover(d.review_text)
    names = list(TOPICS)
    discovered = {t: bool(members[t]) for t in names}
    print(f"{n_sent} kalimat; topik muncul sebagai komponen NMF: {sum(discovered.values())}/{len(names)}")
    df_cnt = Counter()
    for t in d.review_text:
        df_cnt.update(review_terms(t))
    top = {n: sorted(lex[n], key=lambda w: -df_cnt[w])[:12] for n in names}
    M, ok = topic_matrix(d.review_text.tolist(), lex)
    H = hotel_table(d, M, ok, names)
    print(f"{len(H)} hotel memenuhi syarat (>= {MIN_QUALIFIED} review berteks)", H.tier.value_counts().sort_index().to_dict())

    # ---------------- model tier ----------------
    X = features(H, names)
    y = H.tier.to_numpy()
    tr, te = train_test_split(np.arange(len(H)), test_size=0.2, stratify=y, random_state=SEED)
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
    Z = (X - mu) / sd
    best = None
    skf = StratifiedKFold(5, shuffle=True, random_state=SEED)
    for C in (0.01, 0.03, 0.1, 0.3, 1.0):
        pred = cross_val_predict(LogisticRegression(C=C, max_iter=2000), Z[tr], y[tr], cv=skf)
        acc = accuracy_score(y[tr], pred)
        print(f"  C={C}: CV acc {acc:.3f}")
        if best is None or acc > best[1]:
            best = (C, acc)
    clf = LogisticRegression(C=best[0], max_iter=2000).fit(Z[tr], y[tr])
    P = clf.predict_proba(Z[te]); pred = clf.classes_[P.argmax(1)]
    maj = np.bincount(y[tr]).argmax()
    reg_only = LogisticRegression(max_iter=1000).fit(Z[tr][:, [-1]], y[tr]).predict(Z[te][:, [-1]])
    ev = {
        "n_train": int(len(tr)), "n_test": int(len(te)), "C": best[0], "cv_acc": best[1],
        "acc": float(accuracy_score(y[te], pred)),
        "acc_pm1": float((np.abs(pred - y[te]) <= 1).mean()),
        "macro_f1": float(f1_score(y[te], pred, average="macro")),
        "mae_tier": float(np.abs(pred - y[te]).mean()),
        "base_majority_acc": float((y[te] == maj).mean()),
        "base_region_acc": float(accuracy_score(y[te], reg_only)),
        "base_random_acc": 0.2,
        "confusion": pd.crosstab(pd.Series(y[te], name="aktual"), pd.Series(pred, name="prediksi")).reindex(
            index=range(1, 6), columns=range(1, 6), fill_value=0).values.tolist(),
    }
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in ev.items() if k != "confusion"})
    # latih ulang di semua hotel (model produksi), statistik standardisasi dari semua hotel
    mu, sd = X.mean(0), X.std(0) + 1e-9
    clf = LogisticRegression(C=best[0], max_iter=2000).fit((X - mu) / sd, y)
    classes = [int(c) for c in clf.classes_]

    # ---------------- benchmark per (wilayah, tier) ----------------
    bench = {}
    for scope in ("all", "jakarta", "bali"):
        sub = H if scope == "all" else H[H.region == scope]
        for t in range(1, 6):
            g = sub[sub.tier == t]
            if len(g) < MIN_PEER:
                continue
            bench[f"{scope}|{t}"] = {"n": int(len(g)), **{n: [float(g[n].quantile(q)) for q in (.25, .5, .75)] for n in names}}

    # ---------------- asosiasi dengan rating review, per tier ----------------
    assoc = {}
    for t in range(1, 6):
        idx = np.where((d.hotel_stars == t) & ok & d.review_rating.notna())[0]
        assoc[str(t)] = {"n": int(len(idx)), "topics": ols_assoc(d.iloc[idx], M[idx], names)}

    # ---------------- hotel contoh (held-out), dianonimkan ----------------
    demo = []
    rng = np.random.default_rng(SEED)
    for t in range(1, 6):
        cand = [i for i in te if H.tier.iloc[i] == t and H.n.iloc[i] >= 10]
        for k, i in enumerate(rng.permutation(cand)[:2]):
            g = d[d.place_id == H.place_id.iloc[i]]
            demo.append({"id": f"b{t}-{k + 1}", "label": f"Hotel contoh bintang {t}{'abc'[k]}", "region": H.region.iloc[i], "tier": t,
                         "reviews": [{"text": r.review_text, "rating": int(r.review_rating)} for r in g.itertuples() if r.review_text.strip()]})
    # tabel peta panas topik x tier (semua hotel)
    heat = {n: [float(H[H.tier == t][n].mean()) for t in range(1, 6)] for n in names}  # rata-rata (median topik langka = 0)

    model = {
        "version": 1,
        "topics": [{"id": n, "en": TOPICS[n][0], "lexicon": lex[n], "top": top[n], "discovered": discovered[n], "neg": n in NEG_TOPICS} for n in names],
        "stop": sorted(STOP),
        "min_qualified": MIN_QUALIFIED, "min_peer": MIN_PEER,
        "model": {"features": names + ["bali"], "mu": mu.tolist(), "sd": sd.tolist(), "classes": classes,
                  "coef": clf.coef_.tolist(), "intercept": clf.intercept_.tolist()},
        "bench": bench, "assoc": assoc, "heat": heat, "eval": ev, "demo": demo,
        "data": {"n_reviews": int(len(d)), "n_hotels_all": int(d.place_id.nunique()), "n_hotels_used": int(len(H)),
                 "n_sentences": int(n_sent), "hotels_per_tier": {str(k): int(v) for k, v in H.tier.value_counts().sort_index().items()}},
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(model, f, ensure_ascii=False, separators=(",", ":"))
    H.round(4).to_csv(os.path.join(a.reports, "profile_hotel_features.csv"), index=False)
    json.dump({"eval": ev, "discovered": discovered, "data": model["data"]}, open(os.path.join(a.reports, "profile_eval.json"), "w"), indent=1)
    print("OK ->", a.out, f"{os.path.getsize(a.out) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
