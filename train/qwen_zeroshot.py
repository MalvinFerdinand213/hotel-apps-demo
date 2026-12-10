"""Zero-shot Qwen3-VL: nilai 6 aspek tiap review (teks, + foto kalau ada).

Jalankan di mesin ber-GPU (Colab T4 cukup untuk 2B/4B):
    pip install -U transformers accelerate pillow pandas
    python qwen_zeroshot.py --data data_clean.csv --per-star 100          # sampel 500, teks saja
    python qwen_zeroshot.py --data data_clean.csv --per-star 100 --images-root "D:/.../jakarta_1star_v2/.."  # + foto
    python qwen_zeroshot.py --data data_clean.csv --all                   # semua review

Hasil ditambah baris demi baris ke qwen_results.jsonl, jadi kalau terputus tinggal jalankan lagi (lanjut otomatis).
Setelah selesai: python compare_qwen.py
"""
import argparse
import json
import os
import re
import sys

import pandas as pd

ASPECTS = ["Lokasi", "Kebersihan", "Pelayanan", "Kamar dan fasilitas", "Harga", "Makanan dan minuman"]
MODEL_ID = "Qwen/Qwen3-VL-4B-Instruct"  # ganti ke Qwen/Qwen3-VL-2B-Instruct kalau memori GPU kurang

PROMPT = """Kamu menganalisis review hotel dari Google Maps. Nilai setiap aspek di bawah dari 1 sampai 5
berdasarkan HANYA apa yang dikatakan review (dan foto, jika ada).
1 = sangat buruk, 2 = buruk, 3 = biasa/netral, 4 = baik, 5 = sangat baik.
Jika sebuah aspek TIDAK dibahas sama sekali, isi null. Jangan menebak dari rating bintang atau dari aspek lain.

Aspek: Lokasi, Kebersihan, Pelayanan, Kamar dan fasilitas, Harga, Makanan dan minuman.

Balas HANYA dengan satu objek JSON, tanpa teks lain, dengan format:
{"Lokasi": 4, "Kebersihan": null, "Pelayanan": 5, "Kamar dan fasilitas": 3, "Harga": null, "Makanan dan minuman": null}

Review:
\"\"\"%s\"\"\""""


def parse_scores(text: str) -> dict:
    """Ambil JSON dari keluaran model; nilai di luar 1-5 jadi None."""
    m = re.search(r"\{.*?\}", text, re.S)
    out = {a: None for a in ASPECTS}
    if not m:
        return out
    try:
        obj = json.loads(m.group(0))
    except Exception:  # noqa: BLE001
        return out
    for a in ASPECTS:
        v = obj.get(a)
        try:
            v = float(v)
            out[a] = v if 1 <= v <= 5 else None
        except (TypeError, ValueError):
            out[a] = None
    return out


def pick_sample(df, per_star, use_all, seed=42):
    if use_all:
        return df
    parts = [g.sample(min(per_star, len(g)), random_state=seed) for _, g in df.groupby("hotel_stars")]
    return pd.concat(parts).reset_index(drop=True)


def find_images(row, root, max_img=3):
    if not root or not isinstance(row.get("all_image_paths_json"), str):
        return []
    try:
        paths = json.loads(row["all_image_paths_json"])
    except Exception:  # noqa: BLE001
        return []
    found = []
    for p in paths:
        p = p.replace("\\", "/")
        for cand in (os.path.join(root, p), os.path.join(root, os.path.basename(p))):
            if os.path.exists(cand):
                found.append(cand)
                break
        if len(found) >= max_img:
            break
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data_clean.csv")
    ap.add_argument("--per-star", type=int, default=100)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--images-root", default="")
    ap.add_argument("--out", default="qwen_results.jsonl")
    ap.add_argument("--model", default=MODEL_ID)
    ap.add_argument("--limit", type=int, default=0, help="uji cepat: hanya N review pertama")
    a = ap.parse_args()

    df = pd.read_csv(a.data)
    df = df[df["review_text"].fillna("").str.strip().str.len() > 0]
    df = pick_sample(df, a.per_star, a.all)
    if a.limit:
        df = df.head(a.limit)
    df[["review_key", "hotel_stars"]].to_csv("qwen_sample.csv", index=False)

    done = set()
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            done = {json.loads(l)["review_key"] for l in f if l.strip()}
    todo = df[~df["review_key"].isin(done)]
    print(f"{len(df)} review dalam sampel, {len(done)} sudah selesai, {len(todo)} dikerjakan.")
    if todo.empty:
        return

    import torch
    from PIL import Image
    from transformers import AutoModelForImageTextToText, AutoProcessor

    dtype = torch.float16  # T4 tidak mendukung bfloat16
    model = AutoModelForImageTextToText.from_pretrained(a.model, torch_dtype=dtype, device_map="auto")
    proc = AutoProcessor.from_pretrained(a.model)

    with open(a.out, "a", encoding="utf-8") as fout:
        for i, (_, r) in enumerate(todo.iterrows(), 1):
            imgs = find_images(r, a.images_root)
            content = [{"type": "image"} for _ in imgs] + [{"type": "text", "text": PROMPT % str(r["review_text"])[:2500]}]
            msgs = [{"role": "user", "content": content}]
            prompt = proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
            pil = [Image.open(p).convert("RGB") for p in imgs] or None
            inputs = proc(text=[prompt], images=pil, return_tensors="pt").to(model.device)
            with torch.no_grad():
                out = model.generate(**inputs, max_new_tokens=120, do_sample=False)
            raw = proc.batch_decode(out[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]
            rec = {"review_key": r["review_key"], "n_images": len(imgs), "raw": raw, **parse_scores(raw)}
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()
            if i % 20 == 0:
                print(f"{i}/{len(todo)}", file=sys.stderr)
    print("Selesai ->", a.out)


if __name__ == "__main__":
    main()
