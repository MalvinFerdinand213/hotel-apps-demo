/* Klien backend untuk website versi 3. Perkiraan bintang dan pengenalan foto dihitung di BACKEND.
   Atur alamat backend di index.html: <script>window.HOTEL_API_URL = "https://NAMA-SPACE.hf.space"</script>
   Kalau alamat kosong atau backend tidak menjawab, website memakai cadangan di browser (profile.js, teks saja; tema foto dipilih manual). */
(function (root) {
  "use strict";
  const BASE = () => root.HOTEL_API_URL === "same" ? location.origin : String(root.HOTEL_API_URL || "").replace(/\/$/, "");  // "same" = halaman dan API satu alamat
  const TIMEOUT_MS = 60000;  // server hemat biaya bisa tidur: request pertama menunggu model dimuat

  async function req(path, opts) {
    if (!BASE()) { const e = new Error("Alamat backend belum diatur."); e.code = "no_backend"; throw e; }
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), TIMEOUT_MS);
    let r;
    try { r = await fetch(BASE() + path, { ...opts, signal: ctl.signal }); }
    catch (_) { const e = new Error("Backend tidak terjangkau."); e.code = "unreachable"; throw e; }
    finally { clearTimeout(t); }
    if (r.ok) return r.json();
    let j = {}; try { j = await r.json(); } catch (_) {}
    const e = new Error((j.error && j.error.message) || "Galat " + r.status);
    e.code = (j.error && j.error.code) || "http_" + r.status; e.status = r.status; e.detail = j.error && j.error.detail; throw e;
  }

  /** tebak tema tiap foto. -> {photos:[{name,theme_id,uncertain}]}; error 503/unreachable = pakai pilihan manual */
  function predictPhotos(files) {
    const fd = new FormData(); files.forEach((f) => fd.append("photos", f, f.name));
    return req("/photos", { method: "POST", body: fd });
  }

  /** profilkan. corrections: {namaFile: theme_id} hanya untuk foto yang diganti pengguna */
  function profile({ text, tier, region = "all", files = [], corrections = {} }) {
    const payload = { text, tier, region, photo_themes: corrections };
    if (files.length) {
      const fd = new FormData(); fd.append("payload", JSON.stringify(payload)); files.forEach((f) => fd.append("photos", f, f.name));
      return req("/profile", { method: "POST", body: fd });
    }
    return req("/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  }

  /** hasil backend -> bentuk objek yang dipakai tampilan (sama dengan Profile.profileText). local = hasil lokal untuk kerangka tampilan. */
  function toView(j, local, model) {
    const idx = new Map(model.topics.map((t, i) => [t.id, i]));
    const tf = j.features.filter((f) => f.kind === "text_topic");
    if (tf.some((f) => !idx.has(f.id))) { const e = new Error("Daftar topik backend berbeda dari data tampilan."); e.code = "topic_mismatch"; throw e; }
    const res = { ...local };
    const probs = [1, 2, 3, 4, 5].map((k) => j.estimate.probs[String(k)]);
    const classes = [1, 2, 3, 4, 5];
    const drivers = j.drivers.map((d) => {
      const m = /^photo_theme_(\d+)$/.exec(d.feature_id);
      if (m) return { kind: "photo", theme: Number(m[1]), count: (local.photoThemes || []).find((p) => p.id === Number(m[1]))?.n || 0, contrib: d.contribution };
      return idx.has(d.feature_id) ? { kind: "topic", topic: idx.get(d.feature_id), contrib: d.contribution } : null;
    }).filter(Boolean);
    res.pred = { probs, classes, expected: probs.reduce((a, p, i) => a + p * classes[i], 0), drivers };
    res.tierHat = j.estimate.tier_hat; res.confidence = j.estimate.confidence;
    res.status = local.status === "too_few" ? "ok" : local.status;
    res.topics = local.topics.map((t, i) => {
      const f = tf.find((x) => idx.get(x.id) === i);
      return f && f.tier_rate != null ? { ...t, said: !!f.said, counted: !!f.counted, neutral: !!f.neutral, tone: f.tone, rate: f.tier_rate, peerRate: f.next_tier_rate } : t;
    });
    res.nTopics = res.topics.filter((t) => t.said).length;
    res.warnings = j.warnings || [];
    res.modelVersion = j.model && j.model.version; res.fromBackend = true;
    return res;
  }

  root.HotelAPI = { predictPhotos, profile, toView, enabled: () => !!BASE() };
})(window);
