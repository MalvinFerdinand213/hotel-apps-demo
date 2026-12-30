---
title: Profil Hotel API
emoji: 🏨
sdk: docker
app_port: 7860
pinned: false
---

# Profil Hotel — Backend

API untuk memperkirakan bintang hotel dari isi review. Input awal: **teks saja** (satu paragraf cukup, tidak ada minimum review). Foto nonaktif secara bawaan.

Dibangun di Starlette + pydantic (bukan FastAPI; sandbox tempat dibuat tidak bisa mengunduh FastAPI). Perilaku API sama saja.

## Endpoint

| Metode | Path | Fungsi |
|---|---|---|
| GET | `/health` | cek hidup |
| GET | `/meta` | versi model, wilayah, batas input, apakah foto aktif |
| POST | `/profile` | jalankan analisis (JSON, atau multipart bila foto aktif) |
| POST | `/photos` | analisis foto sungguhan: tema tiap foto + ringkasan (multipart, field `photos`). Perlu `PHOTOS_ENABLED=1` dan model foto |
| GET | `/jobs/{id}` | hasil untuk `POST /profile?wait=false` (202) |

### Contoh permintaan

```json
{ "text": "Kamarnya bersih, stafnya ramah, sarapan enak tapi AC agak berisik.", "tier": 3, "region": "bali" }
```

Atau banyak review: `"reviews": [{"text": "...", "rating": 4}, ...]`. `tier` (1–5) adalah bintang yang tampil di Google. Teks kosong: 422 `empty_text`. Kurang dari `RECOMMENDED_REVIEWS` teks: hasil tetap keluar, ditambah warning `few_texts`.

### Kode error

`empty_text`, `too_many_reviews`, `invalid_region`, `photos_disabled`, `unsupported_image` (415), `unknown_photo`, `adapter_not_implemented` (501), `adapter_contract_error` (500), `adapter_error` (500), 413 (terlalu besar), 429 (rate limit), 503 (sibuk).

## Alur website (prediksi di backend)

Website hanya menampilkan; semua perhitungan ada di server. Klien siap pakai: `web/api.js`. Halaman uji: `web/demo.html`.

1. Pengguna memilih foto -> `HotelAPI.predictPhotos(files)` (`POST /photos`) -> tebakan tema tiap foto + `choices` untuk dropdown.
2. Pengguna boleh mengganti tema tiap foto lewat dropdown (koreksi setelah prediksi).
3. Tekan "Profilkan" -> `HotelAPI.profile({text, tier, files, corrections})` (`POST /profile`). `corrections` = `{nama_file: theme_id}` hanya untuk foto yang diganti. Backend menghitung perkiraan bintang dan tema foto akhir (tebakan + koreksi) lalu mengembalikan `estimate`, `features`, `drivers`, `photo_analysis`.

Model bintang bawaan (`MODEL_ADAPTER=app.adapters.mal_text_model`) adalah port Python dari `profile.js` (regresi logistik + jalur satu paragraf dengan nada kalimat). Kecocokan dengan `profile.js` asli diuji di `tests/test_parity_js.py` (probabilitas, kontribusi, dan tanda topik sama sampai 1e-9). Di jalur satu paragraf, tema foto ikut menghitung bintang (tabel `data/photo_themes/photo_rate_model.json`, sama dengan `profile.js` ver-2). Di jalur 5 review atau lebih, regresinya tidak punya fitur foto, jadi foto tidak ikut dan ada warning `photos_not_in_estimate`.

Coba alur tanpa torch: `PHOTOS_ENABLED=1 MODEL_ADAPTER=app.adapters.mal_text_model python scripts/dev_server_fake_photos.py`, lalu buka `web/demo.html`. Tema foto di server uji ini ACAK (encoder palsu), hanya untuk mencoba tampilan.

## Cadangan bila model gagal

| Kegagalan | Perilaku |
|---|---|
| Model utama error, timeout (`ADAPTER_TIMEOUT_S`, bawaan 20 dtk), atau hasilnya melanggar kontrak | Pakai `FALLBACK_ADAPTER` (disarankan `mal_text_model`). Hasil bertanda `model.fallback=true`, `model.primary_error=<kode>`, plus warning `fallback_model`. |
| Model utama dan cadangan sama-sama gagal | `503 model_unavailable` (`Retry-After: 30`). Tidak pernah mengarang angka. |
| Model foto gagal di `/profile` | Teks tetap diproses. Warning `photo_model_unavailable`. Tema foto yang dipilih pengguna sendiri tetap dipakai (`predicted_theme_id: null`). |
| Model foto gagal di `/photos` | `503 photo_model_unavailable` dengan `detail.choices` (16 tema) supaya website menampilkan dropdown manual. `web/api.js` sudah menanganinya (`manual: true`). |
| Salah input pengguna (teks tak terbaca, tema tidak dikenal) | Galat 4xx biasa; TIDAK memicu cadangan. |

Adapter `dummy` tidak boleh dipakai sebagai cadangan: angkanya karangan.

## Analisis foto (sungguhan, bukan placeholder)

`POST /photos` mengubah tiap foto menjadi vektor OpenCLIP ViT-B-32 (laion2b_s34b_b79k), lalu memberi tema lewat 20 centroid K-means asli milik pipeline temanmu (`data/photo_themes/`, digabung jadi 16 tema). Hasil per foto: cluster, tema, jarak, margin, dan `uncertain` (lebih jauh dari 95% foto latih di cluster itu). Ringkasan: jumlah dan porsi foto per tema.

Aktifkan: `PHOTOS_ENABLED=1` dan pasang model (`pip install -r requirements-model.txt`, atau build Docker dengan `--build-arg WITH_PHOTO_MODEL=1`). Bobot model diunduh dari Hugging Face saat dipakai pertama kali.

**Status uji:** logika penugasan diuji dengan centroid asli dan encoder palsu (`tests/test_photos.py`). Encoder OpenCLIP sungguhan belum dijalankan di lingkungan pengembangan (tanpa torch dan bobot). Sebelum dipercaya, jalankan sekali di Colab/laptop:

```bash
python scripts/verify_photo_encoder.py --photos-dir FOTO_ASLI --assignments theme_outputs/photo_cluster_assignments.csv --n 300
```

Ini membandingkan cluster hasil backend dengan cluster tersimpan untuk 300 foto acak. Usulan ambang lulus 0,90.

Nama tema bisa diganti tanpa kode lewat `PhotoThemes(..., name_overrides={4: "Garden & Villa Grounds"})`. Tiga nama tema yang tidak cocok dengan isinya ada di `validasi_tema_foto.csv`.

## Kontrak hasil

Skema resmi: `schema/profile_result.schema.json`. Contoh: `schema/example_result.json`. Bentuk ringkas:
`model`, `input`, `peers`, `estimate` (probs bintang 1–5 jumlah 1, `tier_hat` = argmax, `confidence`), `features`, `drivers`, `rating_links`, `photo_only`, `warnings`. Server menolak hasil adapter yang melanggar kontrak (id fitur harus konsisten, dll).
Buat ulang skema: `python scripts/export_schema.py`.

## Memasang model temanmu

1. Salin `app/adapters/friend_template.py` jadi modulmu, isi `get_meta()` dan `profile_hotel(reviews, photos, tier, region)` sesuai TODO di dalamnya (ada pemetaan dari pipeline BERTopic/OpenCLIP ke kontrak).
2. Set `MODEL_ADAPTER=app.adapters.nama_modulmu`.
3. `pytest` harus tetap hijau; ubah `is_dummy` jadi `false` di `model`.

Adapter bawaan `dummy` hanya palsu untuk menguji alur (ditandai `is_dummy: true`). Jangan tampilkan angkanya sebagai hasil asli.

## Jalankan lokal

```bash
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload --port 7860
```

## Deploy (Hugging Face Spaces, Docker)

Buat Space tipe Docker, unggah isi folder ini, isi variabel di Settings (lihat `.env.example`). Set `ALLOWED_ORIGINS` ke alamat Vercel-mu. Kunci/token hanya di Secrets Space, tidak di kode atau GitHub.

## Panggil dari website (Vercel)

```js
const API = "https://USERNAME-NAMASPACE.hf.space";
const r = await fetch(`${API}/profile`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ text, tier, region: "jakarta" }),
});
const data = await r.json();
if (!r.ok) throw new Error(data.message || data.code);
```

Catatan: front end sekarang menghitung di browser (`profile.js`). Menyambung ke backend berarti mengganti `Profile.profileText(...)` dengan `fetch` di atas dan menyesuaikan `renderResults` ke bentuk kontrak.

## Satu alamat untuk semuanya (tanpa Vercel)
Kalau folder `static/` berisi `index.html`, backend ikut menyajikan halaman webnya di `/`, jadi frontend dan API satu alamat (tanpa CORS).
- Isi `static/` dengan `python scripts/sync_frontend.py /jalan/ke/hotel-demo-apps-type-2/public`. Skrip membuang model foto di browser (±180 MB), mengganti alamat API jadi `"same"`, dan memperbaiki teks yang menyebut cadangan di browser.
- `Dockerfile` sudah menyalin `static/`. Deploy tinggal satu layanan, misalnya Cloud Run: `gcloud run deploy profil-hotel --source backend --region asia-southeast1 --memory 2Gi --cpu 2 --max-instances 1 --allow-unauthenticated`.
- Kalau frontend berubah, jalankan lagi skrip itu lalu commit `static/`.
