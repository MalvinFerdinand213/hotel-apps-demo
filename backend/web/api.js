/* Klien API untuk website. Semua perhitungan (prediksi bintang, analisis foto) dikerjakan BACKEND; file ini hanya mengirim dan membaca hasil.
   Pakai: <script src="api.js"></script>, lalu HotelAPI.configure("https://USERNAME-SPACE.hf.space"). */
(function (root) {
  "use strict";
  let BASE = "";
  const fail = async (r) => {
    let j = {}; try { j = await r.json(); } catch (_) {}
    const e = new Error((j.error && j.error.message) || `Galat ${r.status}`);
    e.code = j.error && j.error.code; e.status = r.status; e.detail = j.error && j.error.detail; throw e;
  };

  const HotelAPI = {
    configure(base) { BASE = String(base).replace(/\/$/, ""); },
    /** batas input, daftar wilayah, dan daftar tema foto (untuk dropdown koreksi) */
    async meta() { const r = await fetch(`${BASE}/meta`); if (!r.ok) await fail(r); return r.json(); },
    /** Langkah 1: tebak tema tiap foto. files: File[]. Hasil: {photos:[{name,theme_id,theme,uncertain}], choices:[{id,name}]} */
    async predictPhotos(files) {
      const fd = new FormData(); files.forEach((f) => fd.append("photos", f, f.name));
      const r = await fetch(`${BASE}/photos`, { method: "POST", body: fd });
      if (r.ok) return r.json();
      if (r.status === 503) {  // CADANGAN: model foto mati -> tetap kembalikan daftar tema supaya pengguna memilih manual
        const j = await r.json().catch(() => ({}));
        const ch = (j.error && j.error.detail && j.error.detail.choices) || (await this.meta()).photo_themes || [];
        return { manual: true, message: j.error && j.error.message, choices: ch, photos: files.map((f) => ({ name: f.name, theme_id: null, theme: null, uncertain: true })) };
      }
      await fail(r);
    },
    /** Langkah 2: profilkan. text: satu paragraf. corrections: {namaFile: theme_id} hanya untuk foto yang pengguna ganti. */
    async profile({ text, tier, region = "all", files = [], corrections = {} }) {
      const payload = { text, tier, region, photo_themes: corrections };
      let r;
      if (files.length) {
        const fd = new FormData(); fd.append("payload", JSON.stringify(payload)); files.forEach((f) => fd.append("photos", f, f.name));
        r = await fetch(`${BASE}/profile`, { method: "POST", body: fd });
      } else {
        r = await fetch(`${BASE}/profile`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      }
      if (!r.ok) await fail(r); return r.json();
    },
  };
  root.HotelAPI = HotelAPI;
})(window);
