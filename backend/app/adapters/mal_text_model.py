"""Model teks buatan Mal, dijalankan DI BACKEND (bukan di browser). Port Python dari public/profile.js (versi repo hotel-apps-demo).

Dua jalur, sama seperti di website:
  * 1 paragraf (atau < 5 review): `profile_text`  -> kemungkinan tiap bintang ala naive Bayes dari tabel `heat`, dengan nada kalimat.
  * >= 5 review satu hotel       : `profile_reviews` -> regresi logistik multinomial atas porsi review per topik + wilayah.
Jalur 1 paragraf: tema foto ikut menghitung bintang (suku `themeTerms` seperti profile.js versi 2, tabel `photo_rate_model.json`).
Jalur >= 5 review: regresi tidak punya fitur foto, jadi foto tidak ikut dan itu dicatat sebagai warning.
Kebenaran port diuji terhadap profile.js asli lewat node: tests/test_parity_js.py.
"""
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from ..errors import ApiError

VERSION = "mal-text-1"
_M = None


def _model():
    global _M
    if _M is None:
        p = Path(os.getenv("PROFILE_MODEL_PATH", Path(__file__).resolve().parents[2] / "data/profile_model/profile_model.json"))
        m = json.loads(p.read_text(encoding="utf-8"))
        m["_stop"] = set(m["stop"])
        m["_lex"] = [set(t["lexicon"]) for t in m["topics"]]
        _M = m
    return _M


_PM = None


def _photo_model():
    global _PM
    if _PM is None:
        p = Path(os.getenv("PHOTO_RATE_MODEL_PATH", Path(__file__).resolve().parents[2] / "data/photo_themes/photo_rate_model.json"))
        _PM = json.loads(p.read_text(encoding="utf-8"))
    return _PM


def get_meta():
    m = _model()
    return {"version": VERSION, "is_dummy": False,
            "features": [{"id": t["id"], "name": t["id"], "kind": "text_topic"} for t in m["topics"]],
            "eval": m.get("eval"), "data": m.get("data")}


# ---------------------------------------------------------------- teks -> topik
def sentence_tokens(text, stop):
    out = []
    for s in re.split(r"[.!?\n;]+", str(text).lower()):
        tk = [w for w in re.findall(r"[a-z]{3,}", s) if w not in stop]
        if len(tk) >= 2:
            out.append(tk)
    return out


def review_terms(text, stop):
    terms = set()
    for tk in sentence_tokens(text, stop):
        terms.update(tk)
        terms.update(f"{a} {b}" for a, b in zip(tk, tk[1:]))
    return terms


def topic_flags(text, m):
    terms = review_terms(text, m["_stop"])
    return [1 if terms & s else 0 for s in m["_lex"]], bool(terms)


def softmax(z):
    mx = max(z)
    e = [math.exp(v - mx) for v in z]
    s = sum(e)
    return [v / s for v in e]


# ---------------------------------------------------------------- jalur banyak review
def predict(shares, region, m):
    M, n = m["model"], len(shares)
    x = list(shares) + [1.0 if region == "bali" else 0.0 if region == "jakarta" else M["mu"][n]]
    z = [(v - M["mu"][j]) / M["sd"][j] for j, v in enumerate(x)]
    logits = [sum(w * zj for w, zj in zip(row, z)) + M["intercept"][k] for k, row in enumerate(M["coef"])]
    p = softmax(logits)
    classes = M["classes"]
    expected = sum(pk * c for pk, c in zip(p, classes))
    drivers = []
    for j in range(n):
        wbar = sum(p[k] * M["coef"][k][j] for k in range(len(p)))
        grad = sum(classes[k] * p[k] * (M["coef"][k][j] - wbar) for k in range(len(p)))
        drivers.append(grad * z[j])
    return p, classes, expected, drivers


def quartiles(m, region, tier):
    for scope in (region, "all"):
        b = m["bench"].get(f"{scope}|{tier}")
        if b:
            return scope, b
    return None, None


MARGIN = 0.05


def position(share, tid, tier, region, m):
    _, own = quartiles(m, region, tier)
    peer_tier = tier + 1 if tier < 5 else tier
    _, peer = quartiles(m, region, peer_tier)
    if not own:
        return "unknown", None, None, peer_tier
    q25, med, q75 = own[tid]
    hi = peer[tid][2] if peer else q75
    label = "typical"
    if share < q25 and med - share >= MARGIN:
        label = "below"
    elif share > hi and share - med >= MARGIN:
        label = "above"
    return label, (q25, med, q75), (peer[tid][1] if peer else None), peer_tier


def confidence(pmax, nq):
    if nq < 8 or pmax < 0.35:
        return "low"
    if pmax >= 0.55 and nq >= 10:
        return "high"
    return "medium"


def profile_reviews(texts, region, tier, m):
    seen, uniq = set(), []
    for t in texts:
        k = " ".join(str(t).split()).lower()
        if k and k not in seen:
            seen.add(k)
            uniq.append(t)
    flags = []
    for t in uniq:
        f, ok = topic_flags(t, m)
        if ok:
            flags.append(f)
    nq, T = len(flags), len(m["topics"])
    shares = [sum(f[j] for f in flags) / nq if nq else 0.0 for j in range(T)]
    out = {"nq": nq, "shares": shares}
    if nq < m["min_qualified"]:
        return out
    p, classes, expected, drivers = predict(shares, region, m)
    out.update(probs=p, classes=classes, expected=expected, drivers=drivers, tier_hat=classes[p.index(max(p))],
               confidence=confidence(max(p), nq))
    return out


# ---------------------------------------------------------------- nada + jalur satu paragraf
POS = set(("bagus baik bersih rapi nyaman enak ramah murah terjangkau strategis dekat mudah lengkap luas besar wangi harum sejuk tenang aman "
           "cepat sigap membantu puas mantap oke ok okay recommended worth sesuai memuaskan sopan hangat lancar nyenyak empuk terawat baru "
           "modern cantik indah lezat nikmat fresh segar terbaik keren asik asyik suka senang cocok juara top sempurna istimewa helpful "
           "friendly clean comfortable cozy cheap affordable spacious good great nice excellent amazing tidy convenient delicious tasty perfect best "
           "lovely quiet safe fast responsif higienis ekonomis terang praktis profesional betah menyenangkan kinclong sehat bersahabat adem dingin "
           "sebanding mewah megah elegan luar_biasa").split(" "))
NEG = set(("kotor jorok bau apek lembab lembap bocor rusak mati jelek buruk mahal jauh sempit berisik bising ribet susah sulit lambat jutek cuek "
           "judes ketus kasar kecewa parah zonk kecoa kecoak nyamuk semut tikus kutu kumuh lusuh usang dirty smelly noisy rude expensive "
           "small broken bad terrible awful worst horrible poor mold moldy disappointing disappointed uncomfortable slow unfriendly overprice "
           "overpriced menyesal sampah debu berdebu noda bernoda pengap gelap kecil bobrok seram angker panas pricey macet mengecewakan "
           "standar biasa seadanya terbatas tua jadul tipis putus lama").split(" "))
NEGATORS = set("tidak bukan belum kurang tanpa no not never gak ga nggak ngga enggak tdk tak".split(" "))
INTENS = set("banget sekali sangat amat very really super extremely terlalu paling".split(" "))
DAMP = set("cukup lumayan agak sedikit quite fairly".split(" "))
CLAUSE_SPLIT = re.compile(r"[.!?;\n,:()/]+|\b(?:tapi|namun|tetapi|sayangnya|but|however|although|cuma|walau|walaupun|meski|meskipun)\b")
RATING_BY_TIER = {1: [157, 121, 1797], 2: [327, 152, 1559], 3: [239, 111, 1712], 4: [133, 80, 1850], 5: [105, 49, 1878]}


def tone_of(tokens):
    s, hits = 0.0, 0
    for j, t in enumerate(tokens):
        base = t[:-3] if t.endswith("nya") and len(t) > 5 else t
        pol = 1 if base in POS else -1 if base in NEG else 0
        if not pol:
            continue
        hits += 1
        prev = tokens[max(0, j - 2):j]
        near = tokens[max(0, j - 1):j] + tokens[j + 1:j + 2]
        if any(w in NEGATORS for w in prev):
            pol *= -0.8
        if any(w in INTENS for w in near):
            pol *= 1.5
        elif any(w in DAMP for w in prev):
            pol *= 0.6
        s += pol
    return math.tanh(s / 1.5) if hits else None


def topic_tones(text, m):
    sums = [[0.0, 0] for _ in m["topics"]]
    allv, alln = 0.0, 0
    for clause in CLAUSE_SPLIT.split(str(text).lower()):
        if not clause:  # re.split bisa menghasilkan None/kosong
            continue
        toks = re.findall(r"[a-z]+", clause)
        tone = tone_of(toks)
        if tone is None:
            continue
        allv += tone
        alln += 1
        tk = [w for w in toks if len(w) >= 3 and w not in m["_stop"]]
        terms = set()
        for i, w in enumerate(tk):
            terms.add(w)
            if i + 1 < len(tk):
                terms.add(w + " " + tk[i + 1])
        for j, lex in enumerate(m["_lex"]):
            if terms & lex:
                sums[j][0] += tone
                sums[j][1] += 1
    return [(a / n if n else None) for a, n in sums], (allv / alln if alln else None)


def theme_list(photos):
    cnt = {}
    for t in photos:
        cnt[t] = cnt.get(t, 0) + 1
    return [(i, n) for i, n in cnt.items()]


def tier_likelihood(flags, m, overall, photos=(), pm=None):
    names, classes = [t["id"] for t in m["topics"]], [1, 2, 3, 4, 5]
    w = None if overall is None else [0.75, 0.25, 0] if overall <= -0.2 else [0.2, 0.6, 0.2] if overall < 0.2 else [0, 0.1, 0.9]
    terms = []
    for c in classes:
        row = []
        for j, n in enumerate(names):
            p = min(0.97, max(0.03, m["heat"][n][c - 1]))
            row.append(0.0 if flags[j] is None else math.log(p) if flags[j] else math.log(1 - p))
        if pm and photos:
            wt = 1 / math.sqrt(len(photos))
            row += [n * wt * math.log(pm["rate"][str(c)][i]) for i, n in theme_list(photos)]
        if w:
            r = RATING_BY_TIER[c]
            row.append(math.log(sum(wi * v for wi, v in zip(w, r)) / sum(r)))
        terms.append(row)
    probs = softmax([sum(r) for r in terms])
    expected = sum(pk * c for pk, c in zip(probs, classes))
    drivers = []
    n_drv = len(names) + (len(theme_list(photos)) if pm and photos else 0)
    for j in range(n_drv):
        mean = sum(probs[k] * terms[k][j] for k in range(5))
        drivers.append(sum(probs[k] * (classes[k] - expected) * (terms[k][j] - mean) for k in range(5)))
    return probs, classes, expected, drivers


def profile_text(text, tier, m, photos=(), pm=None):
    photos = [t for t in photos if pm and isinstance(t, int) and 0 <= t < len(pm["themes"])]
    text = str(text or "")[:20000]
    n_sent = len(sentence_tokens(text, m["_stop"]))
    raw, ok = topic_flags(text, m)
    n_topics = sum(raw)
    tone_t, tone_all = topic_tones(text, m)
    f = []
    for j, v in enumerate(raw):
        t, tone = m["topics"][j], tone_t[j]
        if not v or t["neg"] or tone is None or tone > -0.2:
            f.append(v)
        else:
            f.append(None if re.search(r"staf|harga", t["id"], re.I) else v)
    res = {"n_sent": n_sent, "raw": raw, "flags": f, "tones": tone_t, "overall": tone_all,
           "status": "too_few" if not ok and not photos else "few" if (n_sent < 3 or n_topics < 2) and len(photos) < 3 else "ok"}
    if not ok and not photos:
        return res
    if not ok:  # hanya foto: teks tidak dihitung (JS: flags null, tanpa nada)
        f, tone_all = [None] * len(f), None
    probs, classes, expected, drivers = tier_likelihood(f, m, tone_all, photos, pm)
    res.update(photos=photos, probs=probs, classes=classes, expected=expected, drivers=drivers, tier_hat=classes[probs.index(max(probs))],
               confidence="medium" if max(probs) >= 0.5 and res["status"] == "ok" else "low")
    return res


# ---------------------------------------------------------------- bahasa
_ID = set("yang dan di ke dari untuk dengan ini itu ada tidak gak banget sekali tapi kamar bersih ramah dekat sarapan harga nya juga".split())
_EN = set("the and was is very good nice clean room staff friendly location breakfast price stay great but not".split())


def lang_mix(texts):
    i = e = 0
    for t in texts:
        ws = re.findall(r"[a-z]+", str(t).lower())
        a, b = sum(w in _ID for w in ws), sum(w in _EN for w in ws)
        i += a > b
        e += b > a
    tot = (i + e) or 1
    return {"id": i / tot, "en": e / tot}


# ---------------------------------------------------------------- ke kontrak ProfileResult
def _assoc(m, tier):
    a = m["assoc"].get(str(tier))
    if not a:
        return []
    out = []
    for t in m["topics"]:
        x = a["topics"].get(t["id"])
        if x:
            out.append({"feature_id": t["id"], "coef": x["coef"], "p": min(1.0, max(0.0, x["p"])), "ci_low": x["ci"][0], "ci_high": x["ci"][1]})
    return out


def profile_hotel(reviews, photos, region, tier):
    m = _model()
    texts = [r.text for r in reviews]
    peer_tier = tier + 1 if tier < 5 else tier
    warnings = []
    pm = _photo_model()
    theme_ids = [p.theme_id for p in photos if getattr(p, "theme_id", None) is not None]
    photo_used = []
    use_multi = len(texts) >= m["min_qualified"]
    if use_multi:
        r = profile_reviews(texts, region, tier, m)
        use_multi = "probs" in r  # kurang dari 5 review yang terbaca -> jatuh ke jalur satu paragraf
    if use_multi:
        feats = []
        for j, t in enumerate(m["topics"]):
            label, q, peer_med, _ = position(r["shares"][j], t["id"], tier, region, m)
            feats.append({"id": t["id"], "name": t["id"], "kind": "text_topic", "share": round(r["shares"][j], 4),
                          "own_tier": {"q25": q[0], "median": q[1], "q75": q[2]} if q else None,
                          "next_tier": {"tier": peer_tier, "median": peer_med} if peer_med is not None else None,
                          "position": label})
        if photos:
            warnings.append({"code": "photos_not_in_estimate",
                             "message": "Dengan 5 review atau lebih, perkiraan bintang memakai model teks saja. Foto dianalisis temanya, tetapi tidak ikut menghitung bintang."})
        scope, own = quartiles(m, region, tier)
        n_used, probs, drivers, conf, hat = r["nq"], r["probs"], r["drivers"], r["confidence"], r["tier_hat"]
        peers = {"scope": scope or "all", "n_hotels": int(own["n"]) if own else 0, "tier": tier, "next_tier": peer_tier}
    else:
        r = profile_text(" ".join(texts) if len(texts) > 1 else texts[0], tier, m, theme_ids, pm)
        if "probs" not in r:
            raise ApiError(422, "text_unreadable", "Teks terlalu pendek atau tidak ada kalimat yang bisa dibaca. Tulis beberapa kalimat tentang hotelmu.")
        if r["status"] == "few":
            warnings.append({"code": "short_text", "message": "Teksnya pendek atau membahas sedikit topik, jadi perkiraannya kurang stabil."})
        feats = []
        for j, t in enumerate(m["topics"]):
            fl = r["flags"][j]
            feats.append({"id": t["id"], "name": t["id"], "kind": "text_topic", "share": 1.0 if r["raw"][j] else 0.0,
                          "own_tier": None, "next_tier": None, "position": "unknown",
                          "said": bool(r["raw"][j]), "counted": fl == 1, "neutral": fl is None, "tone": r["tones"][j],
                          "tier_rate": m["heat"][t["id"]][tier - 1], "next_tier_rate": m["heat"][t["id"]][peer_tier - 1]})
        photo_used = r["photos"]
        n_used, probs, drivers, conf, hat = 1, r["probs"], r["drivers"], r["confidence"], r["tier_hat"]
        peers = {"scope": "all", "n_hotels": int(m["data"]["hotels_per_tier"][str(tier)]), "tier": tier, "next_tier": peer_tier}
    ids = [t["id"] for t in m["topics"]] + [f"photo_theme_{i}" for i, _ in theme_list(photo_used)]
    if photos and not use_multi and len(photo_used) < len(photos):
        warnings.append({"code": "photo_theme_missing", "message": "Sebagian foto belum punya tema, jadi tidak ikut menghitung bintang."})
    ps = [round(p, 6) for p in probs]
    ps[ps.index(max(ps))] += round(1 - sum(ps), 6)  # jumlah tepat 1 setelah pembulatan
    return {
        "model": {"version": VERSION, "is_dummy": False, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "input": {"n_reviews_received": len(texts), "n_duplicates": 0, "n_reviews_used": n_used, "n_photos_received": len(photos),
                  "n_photos_used": len(photo_used), "language_mix": lang_mix(texts), "avg_rating": None},
        "peers": peers,
        "estimate": {"probs": {str(k + 1): ps[k] for k in range(5)}, "tier_hat": hat, "confidence": conf},
        "features": feats,
        "drivers": [{"feature_id": i, "contribution": round(d, 6)} for i, d in zip(ids, drivers)],
        "rating_links": _assoc(m, tier), "photo_only": None, "warnings": warnings,
    }
