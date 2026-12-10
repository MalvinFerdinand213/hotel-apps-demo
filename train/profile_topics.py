"""Penemuan topik teks: kalimat -> TF-IDF -> NMF -> komponen diberi nama konsep (jangkar kata) -> leksikon topik.

Dipakai oleh profile_pipeline.py. Hasil akhir: {topik: set(term)}; sebuah review 'membahas' topik bila
tokennya (unigram/bigram) memuat salah satu term leksikon topik tersebut.
"""
import re

import numpy as np
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer

STOP = set("""yang dan di ke dari untuk dengan ini itu ada tidak tak gak ga nya juga saya aku kami kita sangat banget sekali
lebih sudah udah akan bisa dapat pada atau karena jadi saja aja yg dg dgn sih nih lah kok deh the and was is are for with this
that very but not have had has were been you our they their there from out all just also its it a an of to in on at as be by so we
my me if or no too can will would could more than when what which who how one get got hotel hotelnya tempat semua banyak
kasih terima atas mas pak kak your only really""".split())

# Topik = konsep yang diberi nama peneliti; jangkar = potongan kata untuk memetakan komponen NMF ke konsep.
TOPICS = {
    "Keramahan staf":        ("Staff friendliness",   ["ramah", "staf", "staff", "pelayanan", "membantu", "helpful", "friendly", "service", "resepsionis", "receptionist", "kind", "welcoming"]),
    "Kebersihan":            ("Cleanliness",          ["bersih", "clean", "higienis", "rapi", "wangi"]),
    "Keluhan kebersihan":    ("Cleanliness complaints", ["kotor", "dirty", "bau", "smell", "debu", "jamur", "mold", "noda", "stain", "kecoa", "cockroach", "semut", "lembab", "apek"]),
    "Kamar dan tempat tidur": ("Room and bed",        ["kamar", "room", "bed", "kasur", "luas", "spacious", "tidur", "sempit", "bantal", "sleep"]),
    "Kamar mandi dan air":   ("Bathroom and water",   ["mandi", "bathroom", "shower", "air panas", "hot water", "toilet", "wc", "air hangat"]),
    "Kolam dan fasilitas luar": ("Pool and outdoor",  ["kolam", "renang", "pool", "gym", "taman", "garden", "fasilitas", "facilities", "villa"]),
    "Sarapan dan makanan":   ("Breakfast and dining", ["makan", "sarapan", "breakfast", "food", "menu", "delicious", "restaurant", "restoran", "kopi", "coffee", "dinner", "enak"]),
    "Lokasi dan akses":      ("Location and access",  ["lokasi", "strategis", "dekat", "location", "akses", "parkir", "parking", "central", "pusat", "stasiun", "bandara"]),
    "Harga dan nilai":       ("Price and value",      ["harga", "murah", "terjangkau", "price", "value", "worth", "mahal", "expensive", "cheap", "biaya"]),
    "Pemandangan dan suasana": ("View and atmosphere", ["view", "pemandangan", "sunset", "tenang", "quiet", "suasana", "peaceful", "atmosphere", "sawah", "pantai"]),
    "Kebisingan":            ("Noise",                ["bising", "berisik", "noise", "noisy", "loud", "suara", "ribut"]),
}
GENERIC = set("bagus good nice great oke cukup lagi again back best stay here place semua banyak enak".split()) - {"enak"}


def sentence_tokens(text):
    out = []
    for s in re.split(r"[.!?\n;]+", str(text).lower()):
        tk = [w for w in re.findall(r"[a-z]{3,}", s) if w not in STOP]
        if len(tk) >= 2:
            out.append(tk)
    return out


def review_terms(text):
    """Himpunan unigram+bigram (dalam kalimat) sebuah review. Harus identik dengan versi JS."""
    terms = set()
    for tk in sentence_tokens(text):
        terms.update(tk)
        terms.update(f"{a} {b}" for a, b in zip(tk, tk[1:]))
    return terms


def _hit(term, anchors):
    """Term memuat jangkar sebagai awal kata (mis. 'kamarnya' memuat 'kamar'; 'air panas' sebagai frasa)."""
    words = term.split()
    for a in anchors:
        if " " in a:
            if a in term:
                return True
        elif any(w.startswith(a) for w in words):
            return True
    return False


def discover(texts, k=40, top=14, seed=0, min_df=10):
    sents = [" ".join(tk) for t in texts for tk in sentence_tokens(t)]
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=min_df, max_df=0.3, sublinear_tf=True)
    X = vec.fit_transform(sents)
    nmf = NMF(k, init="nndsvda", random_state=seed, max_iter=400).fit(X)
    vocab = np.array(vec.get_feature_names_out())
    comps = []
    for r in nmf.components_:
        idx = r.argsort()[::-1][:top]
        comps.append(list(zip(vocab[idx], r[idx] / r[idx[0]])))
    # komponen -> konsep lewat jangkar (untuk memeriksa topik benar-benar muncul sebagai komponen NMF)
    members = {t: [] for t in TOPICS}
    for ci, comp in enumerate(comps):
        best, best_share = None, 0.0
        for t, (_, anchors) in TOPICS.items():
            share = sum(w for term, w in comp if _hit(term, anchors)) / sum(w for _, w in comp)
            if share > best_share:
                best, best_share = t, share
        if best and best_share >= 0.35:
            members[best].append((ci, round(float(best_share), 2), [t for t, _ in comp[:6]]))
    # leksikon: kosakata korpus (unigram/bigram, df>=5) yang memuat kata jangkar topik
    vec2 = TfidfVectorizer(ngram_range=(1, 2), min_df=5, max_df=1.0, use_idf=False, norm=None, binary=True)
    vec2.fit(sents)
    final = {}
    for t, (_, anchors) in TOPICS.items():
        phrases = [a for a in anchors if " " in a]
        final[t] = sorted(term for term in vec2.get_feature_names_out()
                          if _hit(term, anchors) and not all(p in GENERIC for p in term.split())
                          and (" " not in term or any(p in term for p in phrases)))
    return final, members, len(sents)


if __name__ == "__main__":
    import pandas as pd
    d = pd.read_csv("data_clean.csv")
    final, members, n = discover(d.review_text.fillna(""))
    print(n, "kalimat")
    for t in TOPICS:
        print(f"\n## {t}  (komponen: {[(m[0], m[1]) for m in members[t]]})\n  {', '.join(final[t])}")
