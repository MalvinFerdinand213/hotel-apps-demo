"""Referensi Python untuk public/profile.js (dipakai uji paritas)."""
import json

import numpy as np

from profile_topics import review_terms


def predict(shares, region, m):
    M = m["model"]
    x = np.array(list(shares) + [1.0 if region == "bali" else 0.0])
    z = (x - np.array(M["mu"])) / np.array(M["sd"])
    logits = np.array(M["coef"]) @ z + np.array(M["intercept"])
    p = np.exp(logits - logits.max()); p /= p.sum()
    return p


def profile(texts, region, m):
    lex = [set(t["lexicon"]) for t in m["topics"]]
    seen, uniq = set(), []
    for t in texts:
        k = " ".join(str(t).split()).lower()
        if k and k not in seen:
            seen.add(k); uniq.append(t)
    flags = []
    for t in uniq:
        terms = review_terms(t)
        if terms:
            flags.append([1 if terms & s else 0 for s in lex])
    nq = len(flags)
    shares = np.mean(flags, axis=0) if nq else np.zeros(len(lex))
    return {"nq": nq, "shares": shares.tolist(), "probs": predict(shares, region, m).tolist() if nq else None}
