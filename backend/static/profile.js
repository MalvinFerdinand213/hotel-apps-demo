/* Mesin profil hotel (jalan di browser; tidak ada data yang dikirim ke server).
   Harus identik dengan train/profile_ref.py (uji paritas: node train/test_parity.js). */
(function (root) {
  "use strict";

  function sentenceTokens(text, stop) {
    const out = [];
    for (const s of String(text).toLowerCase().split(/[.!?\n;]+/)) {
      const tk = (s.match(/[a-z]{3,}/g) || []).filter((w) => !stop.has(w));
      if (tk.length >= 2) out.push(tk);
    }
    return out;
  }

  function reviewTerms(text, stop) {
    const terms = new Set();
    for (const tk of sentenceTokens(text, stop)) {
      for (let i = 0; i < tk.length; i++) {
        terms.add(tk[i]);
        if (i + 1 < tk.length) terms.add(tk[i] + " " + tk[i + 1]);
      }
    }
    return terms;
  }

  function prepare(model) {
    return {
      stop: new Set(model.stop),
      lex: model.topics.map((t) => new Set(t.lexicon)),
    };
  }

  /** flags[i][j] = 1 bila review i membahas topik j; ok[i] = review punya kalimat yang bisa dibaca */
  function topicFlags(texts, model, prep) {
    prep = prep || prepare(model);
    const flags = [], ok = [];
    for (const t of texts) {
      const terms = reviewTerms(t, prep.stop);
      ok.push(terms.size > 0);
      flags.push(prep.lex.map((set) => {
        for (const w of terms) if (set.has(w)) return 1;
        return 0;
      }));
    }
    return { flags, ok };
  }

  function softmax(z) {
    const m = Math.max(...z), e = z.map((v) => Math.exp(v - m)), s = e.reduce((a, b) => a + b, 0);
    return e.map((v) => v / s);
  }

  /** probabilitas tier + kontribusi tiap topik (gradien E[tier] x z, perkiraan linear) */
  function predict(shares, region, model) {
    const M = model.model, n = shares.length;
    // tanpa wilayah ("all"): fitur wilayah diisi rata-rata data latih (netral)
    const x = shares.concat([region === "bali" ? 1 : region === "jakarta" ? 0 : M.mu[n]]);
    const z = x.map((v, j) => (v - M.mu[j]) / M.sd[j]);
    const logits = M.coef.map((w, k) => w.reduce((a, wj, j) => a + wj * z[j], M.intercept[k]));
    const p = softmax(logits);
    const expected = p.reduce((a, pk, k) => a + pk * M.classes[k], 0);
    const drivers = [];
    for (let j = 0; j < n; j++) {
      const wbar = M.coef.reduce((a, w, k) => a + p[k] * w[j], 0);
      const grad = M.coef.reduce((a, w, k) => a + M.classes[k] * p[k] * (w[j] - wbar), 0);
      drivers.push({ topic: j, z: z[j], contrib: grad * z[j] });
    }
    return { probs: p, classes: M.classes, expected, drivers };
  }

  function quartiles(model, region, tier) {
    return model.bench[region + "|" + tier] ? [region, model.bench[region + "|" + tier]]
      : model.bench["all|" + tier] ? ["all", model.bench["all|" + tier]] : [null, null];
  }

  const MARGIN = 0.05;

  /** Posisi tiap topik terhadap hotel di bintang yang tampil (dan bintang tetangganya). */
  function position(share, topicId, tier, region, model) {
    const [, own] = quartiles(model, region, tier);
    const peerTier = tier < 5 ? tier + 1 : tier;
    const [, peer] = quartiles(model, region, peerTier);
    if (!own) return { label: "none" };
    const [q25, med, q75] = own[topicId];
    const hi = peer ? peer[topicId][2] : q75;
    let label = "typical";
    if (share < q25 && med - share >= MARGIN) label = "below";
    else if (share > hi && share - med >= MARGIN) label = "above";
    return { label, q25, med, q75, peerTier, peerMed: peer ? peer[topicId][1] : null };
  }

  function confidence(pmax, nq) {
    if (nq < 8 || pmax < 0.35) return "low";
    if (pmax >= 0.55 && nq >= 10) return "high";
    return "medium";
  }

  const ID_MARK = new Set("yang dan di ke dari untuk dengan ini itu ada tidak gak banget sekali tapi kamar bersih ramah dekat sarapan harga nya juga".split(" "));
  const EN_MARK = new Set("the and was is very good nice clean room staff friendly location breakfast price stay great but not".split(" "));
  function langMix(texts) {
    let id = 0, en = 0;
    for (const t of texts) {
      let a = 0, b = 0;
      for (const w of String(t).toLowerCase().match(/[a-z]+/g) || []) { if (ID_MARK.has(w)) a++; if (EN_MARK.has(w)) b++; }
      if (a > b) id++; else if (b > a) en++;
    }
    const tot = id + en || 1;
    return { id: id / tot, en: en / tot };
  }

  /** reviews: [{text, rating?}] */
  function profile(reviews, opts, model) {
    const prep = prepare(model);
    const seen = new Set(), uniq = [];
    let dupes = 0;
    for (const r of reviews) {
      const k = String(r.text).replace(/\s+/g, " ").trim().toLowerCase();
      if (!k) continue;
      if (seen.has(k)) { dupes++; continue; }
      seen.add(k); uniq.push(r);
    }
    const { flags, ok } = topicFlags(uniq.map((r) => r.text), model, prep);
    const keep = uniq.map((_, i) => i).filter((i) => ok[i]);
    const nq = keep.length, T = model.topics.length;
    const shares = model.topics.map((_, j) => (nq ? keep.reduce((a, i) => a + flags[i][j], 0) / nq : 0));
    const ratings = uniq.map((r) => r.rating).filter((v) => v >= 1 && v <= 5);
    const res = {
      nTotal: reviews.length, nUnique: uniq.length, dupes, nq, shares,
      avgRating: ratings.length ? ratings.reduce((a, b) => a + b, 0) / ratings.length : null,
      lang: langMix(uniq.map((r) => r.text)),
      status: nq < model.min_qualified ? "too_few" : nq < 8 ? "few" : "ok",
    };
    if (nq < model.min_qualified) return res;
    const pr = predict(shares, opts.region, model);
    const best = pr.probs.indexOf(Math.max(...pr.probs));
    res.pred = pr;
    res.tierHat = pr.classes[best];
    res.confidence = confidence(pr.probs[best], nq);
    res.pos = model.topics.map((t, j) => ({ topic: j, share: shares[j], ...position(shares[j], t.id, opts.tier, opts.region, model) }));
    res.scope = quartiles(model, opts.region, opts.tier)[0];
    res.peerTier = opts.tier < 5 ? opts.tier + 1 : opts.tier;
    const a = model.assoc[String(opts.tier)];
    res.assoc = a ? model.topics.map((t, j) => ({ topic: j, ...a.topics[t.id] })) : [];
    res.assocN = a ? a.n : 0;
    return res;
  }

  /* ---------------- Nada (positif/negatif) ----------------
     Kamus sentimen dari train/aspect_model.py (POS/NEG, negasi, penguat), ditambah beberapa kata
     "biasa saja". Dipakai per klausa: klausa dipecah di tanda baca dan kata seperti "tapi". */
  const POS = new Set(("bagus baik bersih rapi nyaman enak ramah murah terjangkau strategis dekat mudah lengkap luas besar wangi harum sejuk tenang aman " +
    "cepat sigap membantu puas mantap oke ok okay recommended worth sesuai memuaskan sopan hangat lancar nyenyak empuk terawat baru " +
    "modern cantik indah lezat nikmat fresh segar terbaik keren asik asyik suka senang cocok juara top sempurna istimewa helpful " +
    "friendly clean comfortable cozy cheap affordable spacious good great nice excellent amazing tidy convenient delicious tasty perfect best " +
    "lovely quiet safe fast responsif higienis ekonomis terang praktis profesional betah menyenangkan kinclong sehat bersahabat adem dingin " +
    "sebanding mewah megah elegan luar_biasa").split(" "));
  const NEG = new Set(("kotor jorok bau apek lembab lembap bocor rusak mati jelek buruk mahal jauh sempit berisik bising ribet susah sulit lambat jutek cuek " +
    "judes ketus kasar kecewa parah zonk kecoa kecoak nyamuk semut tikus kutu kumuh lusuh usang dirty smelly noisy rude expensive " +
    "small broken bad terrible awful worst horrible poor mold moldy disappointing disappointed uncomfortable slow unfriendly overprice " +
    "overpriced menyesal sampah debu berdebu noda bernoda pengap gelap kecil bobrok seram angker panas pricey macet mengecewakan " +
    "standar biasa seadanya terbatas tua jadul tipis putus lama").split(" "));
  const NEGATORS = new Set("tidak bukan belum kurang tanpa no not never gak ga nggak ngga enggak tdk tak".split(" "));
  const INTENS = new Set("banget sekali sangat amat very really super extremely terlalu paling".split(" "));
  const DAMP = new Set("cukup lumayan agak sedikit quite fairly".split(" "));
  const CLAUSE_SPLIT = /[.!?;\n,:()/]+|\b(?:tapi|namun|tetapi|sayangnya|but|however|although|cuma|walau|walaupun|meski|meskipun)\b/;

  /** skor nada -1..1 untuk daftar kata, atau null bila tidak ada kata bernada */
  function toneOf(tokens) {
    let s = 0, hits = 0;
    tokens.forEach((t, j) => {
      const base = t.endsWith("nya") && t.length > 5 ? t.slice(0, -3) : t;
      let pol = POS.has(base) ? 1 : NEG.has(base) ? -1 : 0;
      if (!pol) return;
      hits++;
      const prev = tokens.slice(Math.max(0, j - 2), j), near = tokens.slice(Math.max(0, j - 1), j).concat(tokens.slice(j + 1, j + 2));
      if (prev.some((w) => NEGATORS.has(w))) pol *= -0.8;
      if (near.some((w) => INTENS.has(w))) pol *= 1.5;
      else if (prev.some((w) => DAMP.has(w))) pol *= 0.6;
      s += pol;
    });
    return hits ? Math.tanh(s / 1.5) : null;
  }

  /** nada per topik (rata-rata klausa yang menyebut topik) + nada keseluruhan */
  function topicTones(text, model, prep) {
    const sums = model.topics.map(() => [0, 0]);
    let all = 0, allN = 0;
    for (const clause of String(text).toLowerCase().split(CLAUSE_SPLIT)) {
      if (!clause) continue;
      const toks = clause.match(/[a-z]+/g) || [];
      const tone = toneOf(toks);
      if (tone == null) continue;
      all += tone; allN++;
      const tk = toks.filter((w) => w.length >= 3 && !prep.stop.has(w));
      const terms = new Set();
      tk.forEach((w, i) => { terms.add(w); if (i + 1 < tk.length) terms.add(w + " " + tk[i + 1]); });
      prep.lex.forEach((set, j) => { for (const w of terms) if (set.has(w)) { sums[j][0] += tone; sums[j][1]++; break; } });
    }
    return { topic: sums.map(([a, n]) => (n ? a / n : null)), overall: allN ? all / allN : null };
  }

  /* Sebaran rating review per kelas bintang (train/reports/tbl_bintang_rating.csv): rating 1-2, 3, 4-5 */
  const RATING_BY_TIER = { 1: [157, 121, 1797], 2: [327, 152, 1559], 3: [239, 111, 1712], 4: [133, 80, 1850], 5: [105, 49, 1878] };

  /* ---------------- Satu paragraf ----------------
     Model regresi di atas butuh banyak review per hotel (% review per topik). Untuk SATU paragraf,
     paragraf diperlakukan sebagai satu review dan dibandingkan dengan peluang sebuah review di tiap
     kelas bintang membahas tiap topik (model.heat), lalu digabung ala naive Bayes (prior seragam). */
  /* ---------------- Foto (versi 2) ----------------
     photos = daftar id tema foto (0-16), satu per foto. Peluang tiap tema per kelas bintang dari
     skripsi (photo_model.json: rata-rata per hotel bagian foto tiap tema). Tiap foto diberi bobot
     1/akar(jumlah foto) supaya banyak foto tidak membuat hasil terlalu yakin. */
  function themeList(photos) {
    const cnt = new Map();
    (photos || []).forEach((t) => cnt.set(t, (cnt.get(t) || 0) + 1));
    return [...cnt.entries()].map(([id, n]) => ({ id, n }));
  }
  function themeTerms(photos, pm, c) {
    if (!pm || !photos || !photos.length) return [];
    const w = 1 / Math.sqrt(photos.length);
    return themeList(photos).map((th) => th.n * w * Math.log(pm.rate[c][th.id]));
  }

  function tierLikelihood(flags, model, overall, photos, pm) {
    const names = model.topics.map((t) => t.id), classes = [1, 2, 3, 4, 5];
    // nada keseluruhan -> bobot rating 1-2 / 3 / 4-5 (null = tidak dipakai)
    const w = overall == null ? null : overall <= -0.2 ? [0.75, 0.25, 0] : overall < 0.2 ? [0.2, 0.6, 0.2] : [0, 0.1, 0.9];
    const terms = classes.map((c) => names.map((n, j) => {
      const p = Math.min(0.97, Math.max(0.03, model.heat[n][c - 1]));
      return flags[j] == null ? 0 : flags[j] ? Math.log(p) : Math.log(1 - p);
    }).concat(themeTerms(photos, pm, c))
      .concat(w ? [Math.log(RATING_BY_TIER[c].reduce((a, v, b) => a + w[b] * v, 0) / RATING_BY_TIER[c].reduce((a, v) => a + v, 0))] : []));
    const ll = terms.map((row) => row.reduce((a, b) => a + b, 0));
    const probs = softmax(ll);
    const expected = probs.reduce((a, pk, k) => a + pk * classes[k], 0);
    // kontribusi topik: seberapa bukti topik itu menggeser perkiraan bintang (kovarian bintang x log-likelihood)
    const contribOf = (j) => {
      const mean = terms.reduce((a, row, k) => a + probs[k] * row[j], 0);
      return terms.reduce((a, row, k) => a + probs[k] * (classes[k] - expected) * (row[j] - mean), 0);
    };
    const drivers = names.map((_, j) => ({ kind: "topic", topic: j, contrib: contribOf(j) }));
    if (pm) themeList(photos).forEach((th, i) => drivers.push({ kind: "photo", theme: th.id, count: th.n, contrib: contribOf(names.length + i) }));
    return { probs, classes, expected, drivers };
  }

  function profileText(text, opts, model, pm) {
    const photos = (opts.photos || []).filter((t) => pm && pm.themes[t]);
    const prep = prepare(model);
    text = String(text || "").slice(0, 20000);
    const nSent = sentenceTokens(text, prep.stop).length;
    const { flags, ok } = topicFlags([text], model, prep);
    const raw = flags[0] || model.topics.map(() => 0);
    const nTopics = raw.reduce((a, b) => a + b, 0);
    const tones = topicTones(text, model, prep);
    // Nada dipakai untuk topik "kualitas": staf yang dibahas negatif ("resepsionis jutek") dan harga
    // yang dibahas negatif ("mahal") dibuat netral, karena di data, staf lebih sering dibahas di bintang
    // tinggi dan harga di bintang rendah (soal "murah"). Topik fasilitas (kolam, sarapan, pemandangan)
    // tetap dihitung walau nadanya negatif: "kolamnya kecil" tetap berarti hotelnya punya kolam.
    const f = raw.map((v, j) => {
      const t = model.topics[j], tone = tones.topic[j];
      if (!v || t.neg || tone == null || tone > -0.2) return v;
      return /staf|harga/i.test(t.id) ? null : v;   // null = netral: tidak dihitung ke arah mana pun
    });
    const res = {
      nSent, nTopics, flags: f, overallTone: tones.overall, lang: langMix([text]),
      nPhotos: photos.length,
      status: !ok[0] && !photos.length ? "too_few" : (nSent < 3 || nTopics < 2) && photos.length < 3 ? "few" : "ok",
    };
    if (!ok[0] && !photos.length) return res;
    const pr = tierLikelihood(ok[0] ? f : f.map(() => null), model, ok[0] ? tones.overall : null, photos, pm);
    const best = pr.probs.indexOf(Math.max(...pr.probs));
    res.pred = pr;
    res.tierHat = pr.classes[best];
    res.confidence = pr.probs[best] >= 0.5 && res.status === "ok" ? "medium" : "low";
    const peerTier = opts.tier < 5 ? opts.tier + 1 : opts.tier;
    res.peerTier = peerTier;
    res.topics = model.topics.map((t, j) => ({
      topic: j, said: raw[j] === 1, counted: f[j] === 1, neutral: f[j] === null, tone: tones.topic[j],
      rate: model.heat[t.id][opts.tier - 1], peerRate: model.heat[t.id][peerTier - 1],
    }));
    const a = model.assoc[String(opts.tier)];
    res.assoc = a ? model.topics.map((t, j) => ({ topic: j, ...a.topics[t.id] })) : [];
    res.assocN = a ? a.n : 0;
    // foto per tema + "difoto tapi tidak ditulis": tema foto yang topik teksnya tidak dibahas
    if (photos.length) {
      const idx = new Map(model.topics.map((t, j) => [t.id, j]));
      res.photoThemes = themeList(photos).map((th) => {
        const T = pm.themes[th.id], j = T.topic ? idx.get(T.topic) : undefined;
        return { ...th, name: T.name, misc: T.misc, topic: j, written: j === undefined ? null : raw[j] === 1,
          rate: pm.rate[opts.tier][th.id], peerRate: pm.rate[peerTier][th.id] };
      }).sort((a, b) => b.n - a.n);
      res.photoNotText = res.photoThemes.filter((p) => p.written === false && !p.misc);
    }
    return res;
  }

  /* ---------------- CSV ---------------- */
  function parseCSV(text) {
    text = String(text).replace(/^﻿/, "");
    const first = text.split(/\r?\n/, 1)[0];
    const delim = [",", ";", "\t"].map((d) => [d, first.split(d).length]).sort((a, b) => b[1] - a[1])[0][0];
    const rows = []; let row = [], cur = "", q = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (q) {
        if (c === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += c;
      } else if (c === '"') q = true;
      else if (c === delim) { row.push(cur); cur = ""; }
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(cur); cur = "";
        if (row.length > 1 || row[0] !== "") rows.push(row);
        row = [];
      } else cur += c;
    }
    if (cur !== "" || row.length) { row.push(cur); rows.push(row); }
    return rows;
  }

  const TEXT_COL = /^(review_text|review|text|teks|ulasan|komentar|content|isi_review)$/i;
  const RATE_COL = /^(rating|review_rating|bintang|stars?|skor)$/i;

  /** CSV -> {reviews, textCol, ratingCol} ; tanpa header yang cocok: kolom dengan teks terpanjang */
  function reviewsFromCSV(text) {
    const rows = parseCSV(text);
    if (!rows.length) return { reviews: [] };
    const head = rows[0].map((h) => h.trim());
    let ti = head.findIndex((h) => TEXT_COL.test(h)), ri = head.findIndex((h) => RATE_COL.test(h));
    let body = rows.slice(1);
    if (ti < 0) {
      const len = head.map((_, j) => rows.slice(0, 50).reduce((a, r) => a + (r[j] || "").length, 0));
      ti = len.indexOf(Math.max(...len));
      if (rows[0].length === 1) body = rows;   // tanpa header
    }
    const reviews = body.map((r) => ({ text: (r[ti] || "").trim().slice(0, 3000), rating: ri >= 0 ? parseFloat(r[ri]) : NaN }))
      .filter((r) => r.text);
    return { reviews, textCol: head[ti], ratingCol: ri >= 0 ? head[ri] : null };
  }

  function reviewsFromLines(text) {
    return String(text).split(/\n+/).map((s) => ({ text: s.trim().slice(0, 3000), rating: NaN })).filter((r) => r.text);
  }

  const api = { sentenceTokens, reviewTerms, topicFlags, predict, profile, profileText, tierLikelihood, themeTerms, themeList, topicTones, toneOf, parseCSV, reviewsFromCSV, reviewsFromLines, softmax, position };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.Profile = api;
})(typeof window !== "undefined" ? window : globalThis);
