"""Adapter PALSU untuk mencoba website dan backend sebelum model asli ada.

Angka dihitung dari kata kunci sederhana dan tabel pembanding karangan. BUKAN hasil model apa pun.
Hasilnya selalu diberi model.is_dummy = true.
"""
import hashlib
import math
import re
from datetime import datetime, timezone

VERSION = "dummy-0.1"

# id, nama, kata kunci, (median bintang 1, median bintang 5) -- karangan
TOPICS = [
    ("staff", "Keramahan staf", ["ramah", "staf", "staff", "friendly", "pelayanan", "helpful"], (0.45, 0.65), 0.35),
    ("clean", "Kebersihan", ["bersih", "clean", "rapi"], (0.34, 0.22), 0.25),
    ("room", "Kamar dan tempat tidur", ["kamar", "room", "bed", "kasur", "tidur"], (0.55, 0.50), 0.10),
    ("pool", "Kolam dan fasilitas luar", ["kolam", "renang", "pool", "gym", "taman"], (0.17, 0.40), 0.45),
    ("food", "Sarapan dan makanan", ["sarapan", "breakfast", "makan", "food", "enak"], (0.33, 0.50), 0.40),
    ("loc", "Lokasi dan akses", ["lokasi", "strategis", "dekat", "location", "akses"], (0.25, 0.26), 0.05),
    ("price", "Harga dan nilai", ["harga", "murah", "price", "worth", "mahal"], (0.28, 0.10), -0.40),
    ("noise", "Kebisingan", ["bising", "berisik", "noisy", "noise", "ribut"], (0.02, 0.02), -0.30),
]
PHOTO_THEMES = [("room", "Kamar tidur", "room"), ("bath", "Kamar mandi", None), ("lobby", "Lobi dan fasad", None)]
RATING = {"staff": (0.29, 0.001), "clean": (0.46, 0.0), "pool": (0.13, 0.20), "food": (0.34, 0.0), "noise": (-0.41, 0.01), "price": (0.08, 0.40)}
ID_MARK = set("yang dan di ke dari untuk dengan ini itu ada tidak gak banget sekali tapi nya juga".split())
EN_MARK = set("the and was is very good nice room staff friendly but not".split())


def get_meta():
    feats = [{"id": t[0], "name": t[1], "kind": "text_topic"} for t in TOPICS]
    feats += [{"id": f"photo_{p[0]}", "name": p[1], "kind": "photo_theme"} for p in PHOTO_THEMES]
    return {"version": VERSION, "is_dummy": True, "features": feats}


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _med(t, tier):
    lo, hi = t[3]
    return lo + (hi - lo) * (tier - 1) / 4


def _lang(reviews):
    a = b = 0
    for r in reviews:
        w = re.findall(r"[a-z]+", r.text.lower())
        i, e = sum(x in ID_MARK for x in w), sum(x in EN_MARK for x in w)
        a += i > e
        b += e > i
    n = (a + b) or 1
    return {"id": a / n, "en": b / n}


def profile_hotel(reviews, photos, region, tier):
    n = len(reviews)
    low = [r.text.lower() for r in reviews]
    shares = {t[0]: sum(any(k in x for k in t[2]) for x in low) / n for t in TOPICS}
    nxt = tier + 1 if tier < 5 else 4
    score = sum(t[4] * (shares[t[0]] - _med(t, 3)) for t in TOPICS)
    center = min(5.0, max(1.0, 3 + 3 * score))
    raw = [math.exp(-((k - center) ** 2) / (2 * 0.8**2)) for k in range(1, 6)]
    probs = [x / sum(raw) for x in raw]
    pmax = max(probs)
    feats = []
    for t in TOPICS:
        m, mn, s = _med(t, tier), _med(t, nxt), shares[t[0]]
        q = {"q25": max(0, m - 0.1), "median": m, "q75": min(1, m + 0.1)}
        pos = "below" if s < q["q25"] and m - s >= 0.05 else "above" if s > max(q["q75"], mn) and s - m >= 0.05 else "typical"
        feats.append({"id": t[0], "name": t[1], "kind": "text_topic", "share": round(s, 4), "own_tier": q,
                      "next_tier": {"tier": nxt, "median": mn}, "position": pos})
    drivers = [{"feature_id": t[0], "contribution": round(3 * t[4] * (shares[t[0]] - _med(t, 3)), 4)} for t in TOPICS]
    links = [{"feature_id": k, "coef": c, "p": p, "ci_low": c - 0.1, "ci_high": c + 0.1} for k, (c, p) in RATING.items()]

    photo_only = None
    if photos:
        kinds = [int(hashlib.sha256(_read(p.path)).hexdigest(), 16) % 3 for p in photos]
        for i, th in enumerate(PHOTO_THEMES):
            ids = [p.id for p, k in zip(photos, kinds) if k == i]
            sh = len(ids) / len(photos)
            feats.append({"id": f"photo_{th[0]}", "name": th[1], "kind": "photo_theme", "share": round(sh, 4),
                          "own_tier": {"q25": 0.1, "median": 0.3, "q75": 0.5}, "next_tier": {"tier": nxt, "median": 0.3},
                          "position": "typical"})
        photo_only = {"rate": 0.38, "peer_median": 0.31, "themes": [
            {"theme_id": f"photo_{th[0]}", "name": th[1], "share_without_text": 0.5,
             "example_photo_ids": [p.id for p, k in zip(photos, kinds) if k == i][:3]} for i, th in enumerate(PHOTO_THEMES)]}

    return {
        "model": {"version": VERSION, "is_dummy": True, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "input": {"n_reviews_received": n, "n_duplicates": 0, "n_reviews_used": n, "n_photos_received": len(photos),
                  "n_photos_used": len(photos), "language_mix": _lang(reviews), "avg_rating": None},
        "peers": {"scope": region, "n_hotels": 100, "tier": tier, "next_tier": nxt},
        "estimate": {"probs": {str(k + 1): round(p, 6) for k, p in enumerate(probs)},
                     "tier_hat": probs.index(pmax) + 1,
                     "confidence": "low" if n < 8 or pmax < 0.35 else "high" if pmax >= 0.55 and n >= 10 else "medium"},
        "features": feats, "drivers": drivers, "rating_links": links, "photo_only": photo_only,
    }
