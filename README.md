# Profil Hotel — hotelmu terasa bintang berapa? (siap deploy ke Vercel)

Website statis: tempel review satu hotel -> topik yang dibahas tamu -> perkiraan hotel itu paling mirip bintang berapa,
dibanding hotel sejenis. Semua dihitung **di browser** (tidak ada server, tidak ada API key, tidak ada model bahasa besar).

```
public/               website (index.html, styles.css, app.js, profile.js, profile_model.json, img/)
train/                pipeline data + model (tidak ikut di-deploy)
  audit_and_clean.py  pembersihan data (log di reports/)
  eda.py              eksplorasi data
  profile_topics.py   penemuan topik (NMF) -> leksikon topik
  profile_pipeline.py fitur per hotel, model bintang, benchmark, asosiasi rating, hotel contoh -> public/profile_model.json
  profile_figs.py     grafik halaman Hasil
  profile_ref.py + test_parity.py   uji: hasil Python = hasil JS
  qwen_*.py, compare_qwen.py        paket Qwen3-VL (opsional)
  arsip_skor_aspek/   versi lama (skor 6 aspek), tidak dipakai
vercel.json
```

## Deploy ke Vercel (tanpa terminal)
1. Upload SEMUA isi folder ini ke repo GitHub (kecuali `train/data_*.csv`, sudah di .gitignore).
2. vercel.com -> Add New -> Project -> pilih repo -> Import. Framework Preset = **Other**, kosongkan Build Command.
3. Deploy. Tidak ada Environment Variable yang dibutuhkan.

## Coba di laptop
```
python -m http.server 8000 -d public      # lalu buka http://localhost:8000
```

## Dataset bertambah
```
cd train
pip install -r requirements.txt
python update_all.py --data data_combine.csv
```
Lalu commit + push. Hotel dengan kurang dari 5 review berteks tidak ikut dilatih.

## Catatan
- Topik: NMF pada kalimat, 11 topik diberi nama dan kata kuncinya dilengkapi dari kosakata data (bukan BERTopic).
- Perkiraan bintang: regresi logistik pada % review per topik + wilayah. Diuji pada 20% hotel yang disisihkan.
- Foto belum dianalisis (bagian "difoto tapi tidak ditulis" menunggu tema foto).
- Hotel contoh disamarkan; mereka tidak dipakai saat model belajar.
