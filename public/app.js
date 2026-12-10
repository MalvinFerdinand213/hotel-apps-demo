(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pct = (x) => Math.round(x * 100) + "%";
  const dec = (x, n = 2) => x.toFixed(n).replace(".", ",");
  const sgn = (x) => (x >= 0 ? "+" : "−") + dec(Math.abs(x));
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const MAX_REVIEWS = 1000;
  let MODEL = null, PREP = null;
  const S = { text: "", tier: 3, region: "all", res: null, mounted: false };

  const CONF = { low: "rendah", medium: "sedang", high: "tinggi" };

  /* ------------------------------------------------------------ util */
  async function loadJSON(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(url + " " + r.status);
    return r.json();
  }
  const T = (j) => MODEL.topics[j];

  function setStep(n) {
    document.querySelectorAll("#stepper li").forEach((li) => {
      const s = Number(li.dataset.s);
      li.classList.toggle("on", s === n);
      li.classList.toggle("done", s < n);
    });
  }

  /* ------------------------------------------------------------ input */
  function buildInput() {
    $("tierSeg").innerHTML = [1, 2, 3, 4, 5].map((t) =>
      `<span><input type="radio" name="tier" id="tier-${t}" value="${t}"${t === S.tier ? " checked" : ""}><label for="tier-${t}">${t}★</label></span>`).join("");
    $("tierSeg").addEventListener("change", (e) => { S.tier = Number(e.target.value); invalidate(); });
    $("paste").addEventListener("input", readSource);
    $("runBtn").addEventListener("click", run);
    readSource();
  }

  function readSource() {
    S.text = String($("paste").value).trim();
    invalidate();
  }

  function fail(msg) { const e = $("runError"); e.textContent = msg; e.hidden = !msg; }

  /* ------------------------------------------------------------ cek data */
  function invalidate() {
    fail("");
    $("results").hidden = true; $("empty").hidden = false; S.res = null;
    const r = S.text ? Profile.profileText(S.text, { tier: S.tier }, MODEL) : null;
    S.check = r;
    renderChecks(r);
    setStep(r && r.status !== "too_few" ? 2 : 1);
  }

  function renderChecks(r) {
    const row = (state, k, v) => `<div class="chk ${state}"><i aria-hidden="true">${state === "ok" ? "✓" : state === "warn" ? "!" : state === "bad" ? "×" : "–"}</i><span>${k}</span><b>${v}</b></div>`;
    if (!r) { $("checks").innerHTML = `<p class="note nomt">Muncul setelah review dimuat.</p>`; return; }
    const rows = [];
    rows.push(row(r.status === "too_few" ? "bad" : r.nSent >= 3 ? "ok" : "warn", "Kalimat yang bisa dibaca", r.nSent));
    rows.push(row(r.nTopics >= 2 ? "ok" : r.nTopics ? "warn" : "bad", "Topik yang terdeteksi", `${r.nTopics} dari ${MODEL.topics.length}`));
    if (r.overallTone != null) rows.push(row(r.overallTone <= -0.2 ? "warn" : "ok", "Nada keseluruhan", toneLbl(r.overallTone)));
    rows.push(row("ok", "Bahasa", `id ${pct(r.lang.id)} · en ${pct(r.lang.en)}`));
    rows.push(row("none", "Foto", "belum dipakai"));
    let msg = "";
    if (r.status === "too_few") msg = "Tulis minimal satu kalimat yang utuh, misalnya “Kamarnya bersih dan stafnya ramah.”";
    else if (r.status === "few") msg = "Paragraf masih pendek atau topiknya sedikit, jadi hasil kurang stabil. Ceritakan lebih banyak hal (kamar, staf, sarapan, fasilitas, lokasi, harga).";
    $("checks").innerHTML = rows.join("") + (msg ? `<p class="note">${msg}</p>` : "");
  }

  /* ------------------------------------------------------------ jalankan */
  function run() {
    fail("");
    if (!S.text) return fail("Belum ada teks. Tulis review hotelmu dalam satu paragraf dulu.");
    const res = Profile.profileText(S.text, { tier: S.tier }, MODEL);
    if (res.status === "too_few") return fail("Teksnya belum bisa dibaca. Tulis minimal satu kalimat yang utuh.");
    S.res = res;
    setStep(3);
    const btn = $("runBtn"); btn.disabled = true;
    setTimeout(() => {
      btn.disabled = false;
      $("empty").hidden = true;
      const box = $("results"); box.hidden = false;
      box.innerHTML = renderResults(res);
      box.classList.remove("enter"); void box.offsetWidth; box.classList.add("enter");
      bindResults();
      if (window.innerWidth < 980) box.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    }, reduce ? 0 : 280);
  }

  /* ------------------------------------------------------------ hasil */
  const toneLbl = (t) => (t == null ? "" : t >= 0.2 ? "positif" : t <= -0.2 ? "negatif" : "netral");
  function topicLine(p) {
    const tn = p.said && p.tone != null ? `Nada ${toneLbl(p.tone)}. ` : "";
    return `<li><b>${esc(T(p.topic).id)}</b><span>${tn}Biasanya dibahas ${pct(p.rate)} review hotel bintang ${S.tier}</span></li>`;
  }

  function renderResults(r) {
    const tier = S.tier, hat = r.tierHat, probs = r.pred.probs, classes = r.pred.classes;
    const pmax = Math.max(...probs);
    const order = classes.map((c, i) => [c, probs[i]]).sort((a, b) => b[1] - a[1]);
    const stars = [1, 2, 3, 4, 5].map((t) =>
      `<div class="st${t === hat ? " est" : ""}${t === tier ? " goog" : ""}" style="--i:${t}"><span>★</span><b>${t}</b></div>`).join("");
    const rel = hat === tier ? "Sama dengan bintang yang tampil di Google."
      : `Di Google tampil sebagai bintang ${tier}, tetapi isi review-nya lebih mirip hotel bintang ${hat}.`;

    const said = r.topics.filter((p) => p.said && !T(p.topic).neg).sort((a, b) => b.rate - a.rate);
    const down = r.topics.filter((p) => !p.said && !T(p.topic).neg && p.rate >= 0.3).sort((a, b) => b.rate - a.rate).slice(0, 3);
    const neg = r.topics.filter((p) => p.said && T(p.topic).neg);
    const list = (arr, empty) => arr.length ? `<ul class="tl">${arr.map(topicLine).join("")}</ul>` : `<p class="note nomt">${empty}</p>`;
    const ico = (d) => `<span class="ico" aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">${d}</svg></span>`;

    const simple = `
      <section class="verdict card-in" style="--i:0" aria-label="Hasil singkat">
        <p class="eyebrow">${r.nSent} kalimat · ${r.nTopics} topik · tampil bintang ${tier} di Google</p>
        <h3>Tamu menggambarkan hotelmu paling mirip hotel <em>bintang ${hat}</em>.</h3>
        <div class="starrow" role="img" aria-label="Perkiraan bintang ${hat}, tampil di Google bintang ${tier}">${stars}</div>
        <div class="starkey"><span><i class="k-est"></i>Perkiraan kami</span><span><i class="k-goog"></i>Tampil di Google</span></div>
        <p class="vsub">${rel} Keyakinan <strong>${CONF[r.confidence]}</strong>: bintang ${order[0][0]} (${pct(order[0][1])}), bintang ${order[1][0]} (${pct(order[1][1])}).</p>
      </section>
      <div class="trio">
        <section class="card mini card-in" style="--i:1"><div class="card-head">${ico('<path d="M7 10v12"/><path d="M15 5.9 14 10h5.8a2 2 0 0 1 1.9 2.5l-2.3 8a2 2 0 0 1-1.9 1.5H7V10l4.1-7.6A2 2 0 0 1 15 4.1Z"/>')}<h4>Kamu bahas</h4></div>${list(said, "Belum ada topik hotel yang terdeteksi.")}</section>
        <section class="card mini card-in" style="--i:2"><div class="card-head">${ico('<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>')}<h4>Belum kamu bahas</h4></div>${list(down, "Topik yang umum di hotel sejenis sudah kamu bahas semua.")}</section>
        <section class="card mini card-in" style="--i:3"><div class="card-head">${ico('<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>')}<h4>Keluhan</h4></div>${list(neg, "Tidak ada keluhan kebersihan atau kebisingan.")}</section>
      </div>
      <section class="card quiet card-in" style="--i:4"><p class="note nomt"><b>Foto belum dianalisis.</b> Bagian “difoto tapi tidak ditulis” akan aktif setelah tema foto selesai dibuat. Hasil di atas hanya dari teks review.</p></section>`;

    /* ---- detail analis ---- */
    const bars = order.slice().sort((a, b) => a[0] - b[0]).map(([c, p]) =>
      `<div class="pb${c === hat ? " top" : ""}"><span>Bintang ${c}${c === tier ? " ·G" : ""}</span><div class="track"><div class="bar" style="width:${(p * 100).toFixed(1)}%"></div></div><b>${pct(p)}</b></div>`).join("");
    // 3 topik yang paling menggeser perkiraan, dijelaskan dengan kalimat biasa (tanpa angka)
    const drv = r.pred.drivers.filter((d) => Math.abs(d.contrib) >= 0.01 && !r.topics[d.topic].neutral)
      .sort((a, b) => Math.abs(b.contrib) - Math.abs(a.contrib)).slice(0, 3);
    const why = (d) => {
      const n = `<b>${esc(T(d.topic).id.toLowerCase())}</b>`, up = d.contrib > 0;
      if (r.topics[d.topic].counted) return up
        ? `Kamu membahas ${n}. Topik ini lebih sering dibahas tamu hotel berbintang tinggi, jadi hotelmu terlihat lebih berbintang.`
        : `Kamu membahas ${n}. Topik ini lebih sering dibahas tamu hotel berbintang rendah, jadi perkiraannya turun.`;
      return up
        ? `Kamu tidak membahas ${n}. Topik ini lebih sering muncul di hotel berbintang rendah, jadi perkiraannya naik.`
        : `Kamu tidak membahas ${n}, padahal tamu hotel berbintang tinggi sering membahasnya. Jadi perkiraannya turun.`;
    };
    const drvHtml = drv.length ? `<ol class="why">${drv.map((d) => `<li><span class="why-tag ${d.contrib > 0 ? "up" : "dn"}">${d.contrib > 0 ? "↑ Menaikkan" : "↓ Menurunkan"}</span><p>${why(d)}</p></li>`).join("")}</ol>`
      : `<p class="note nomt">Tidak ada topik yang jelas menggeser perkiraan.</p>`;

    const peerHead = r.peerTier === tier ? `Bintang ${tier}` : `Bintang ${r.peerTier}`;
    const rows = r.topics.map((p) => `<tr><td>${esc(T(p.topic).id)}</td><td>${p.said ? `<span class="badge ${p.tone != null && p.tone <= -0.2 ? "badge-bad" : "badge-good"}">Dibahas${p.tone != null ? " · " + toneLbl(p.tone) : ""}</span>${p.neutral ? ` <small>(tidak dihitung)</small>` : ""}` : "–"}</td>
        <td>${pct(p.rate)}</td>${r.peerTier !== tier ? `<td>${pct(p.peerRate)}</td>` : ""}</tr>`).join("");
    const nPeer = (MODEL.data.hotels_per_tier || {})[tier] || 0;

    const assoc = r.assoc.filter((a) => a.p < 0.05).sort((a, b) => Math.abs(b.coef) - Math.abs(a.coef)).slice(0, 6);
    const assocHtml = assoc.length ? assoc.map((a) => `<div class="al"><span>${esc(T(a.topic).id)}</span><b class="${a.coef >= 0 ? "up" : "dn"}">${a.coef >= 0 ? "↑ rating lebih tinggi" : "↓ rating lebih rendah"} <small>${sgn(a.coef)}</small></b></div>`).join("")
      : `<p class="note nomt">Belum ada topik yang jelas berhubungan dengan rating di kelas ini.</p>`;

    const analyst = `
      <details class="analyst card-in" style="--i:5" open>
        <summary><span><strong>Detail untuk analis</strong></span><span class="adv-sub">Perbandingan lengkap, pendorong perkiraan, dan metode</span></summary>
        <div class="an-grid">
          <section class="card a"><h4>Perkiraan bintang</h4><div class="bignum">${hat}<small>paling mungkin</small></div><div class="pbs">${bars}</div>
            <p class="note">Paragrafmu dibandingkan dengan peluang sebuah review di tiap kelas bintang membahas tiap topik (dari ${MODEL.data.n_hotels_used} hotel). ·G = bintang di Google.</p></section>
          <section class="card a"><h4>Kenapa hasilnya bintang ${hat}?</h4>${drvHtml}
            <p class="note">Tiga topik yang paling berpengaruh. Nada tulisanmu (positif atau negatif) juga ikut dihitung.</p></section>
          <section class="card a wide"><h4>Perbandingan dengan hotel sejenis</h4>
            <div class="table-wrap"><table class="tbl"><thead><tr><th>Topik</th><th>Paragrafmu</th><th>% review bintang ${tier}</th>${r.peerTier !== tier ? `<th>% review ${peerHead.toLowerCase()}</th>` : ""}</tr></thead><tbody>${rows}</tbody></table></div>
            <p class="note">Pembanding: rata-rata hotel bintang ${tier} (${nPeer} hotel). Angka = persentase review di hotel itu yang membahas topik. Lebih tinggi atau rendah bukan berarti lebih baik atau buruk. Ini hanya menunjukkan apa yang dibicarakan tamu.</p></section>
          <section class="card a"><h4>Berhubungan dengan rating review di bintang ${tier}</h4><div class="als">${assocHtml}</div>
            <p class="note">Regresi pada ${r.assocN.toLocaleString("id-ID")} review hotel bintang ${tier}, mengontrol panjang review dan wilayah. Hubungan, bukan sebab-akibat.</p></section>
          <section class="card a"><h4>Cara hasil ini dibuat</h4>
            <ol class="how"><li>Paragraf dipecah per kalimat.</li><li>Paragraf dicocokkan dengan kata kunci ${MODEL.topics.length} topik.</li><li>Nada tiap topik dibaca (positif atau negatif). Staf atau harga yang dibahas negatif tidak dihitung.</li><li>Topik yang dibahas, ditambah nada keseluruhan, dibandingkan dengan kebiasaan review di tiap kelas bintang.</li><li>Kelas bintang yang paling cocok dipilih.</li></ol>
            <p class="note">Tidak ada model bahasa besar di alur ini. Review yang kamu tempel tidak dikirim dan tidak disimpan.</p></section>
        </div>
      </details>
      <div class="res-actions card-in" style="--i:6">
        <button class="pill pill-outline" id="againBtn" type="button">Coba hotel lain</button>
        <button class="pill pill-solid" id="dlBtn" type="button">Unduh laporan (CSV)</button>
      </div>
      <p class="disclaimer">Perkiraan dari isi review, bukan klasifikasi resmi bintang hotel.</p>`;
    return simple + analyst;
  }

  function bindResults() {
    $("againBtn").addEventListener("click", () => {
      $("results").hidden = true; $("empty").hidden = false; setStep(1);
      document.getElementById("coba").scrollIntoView({ behavior: reduce ? "auto" : "smooth" });
    });
    $("dlBtn").addEventListener("click", () => {
      const r = S.res; if (!r) return;
      const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
      const lines = [["topik", "dibahas", "nada", `persen_review_bintang_${S.tier}`].join(",")];
      r.topics.forEach((p) => lines.push([q(T(p.topic).id), p.said ? 1 : 0, p.said ? toneLbl(p.tone) : "", (p.rate * 100).toFixed(1)].join(",")));
      lines.push("", `perkiraan_bintang,${r.tierHat}`, `bintang_di_google,${S.tier}`, `kalimat,${r.nSent}`, `keyakinan,${r.confidence}`);
      r.pred.probs.forEach((p, i) => lines.push(`peluang_bintang_${r.pred.classes[i]},${(p * 100).toFixed(1)}`));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["﻿" + lines.join("\n")], { type: "text/csv;charset=utf-8" }));
      a.download = "profil-hotel.csv"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
  }

  /* ------------------------------------------------------------ per bintang (peta panas) */
  function buildBenchmark() {
    const names = MODEL.topics.map((t) => t.id), H = MODEL.heat;
    const per = MODEL.data.hotels_per_tier;
    const head = `<div class="hr hh"><span></span>${[1, 2, 3, 4, 5].map((t) => `<span>${t}★</span>`).join("")}</div>`;
    const rows = names.map((n, ni) => {
      const v = H[n], mn = Math.min(...v), mx = Math.max(...v), mean = v.reduce((a, b) => a + b, 0) / 5, span = mx - mn || 1;
      const cells = v.map((x, t) => {
        const d = x - mean, al = Math.min(0.9, 0.12 + Math.abs(d) / span * 0.8);
        return `<button type="button" class="hc ${d >= 0 ? "hi" : "lo"}" data-n="${ni}" data-t="${t + 1}" style="--al:${al.toFixed(2)}"${al > 0.45 ? " data-s" : ""} aria-label="${esc(n)}, bintang ${t + 1}: ${pct(x)}">${Math.round(x * 100)}</button>`;
      }).join("");
      return `<div class="hr"><div class="hl">${esc(n)}</div>${cells}</div>`;
    }).join("");
    $("heat").innerHTML = head + rows;
    $("bnHotels").textContent = MODEL.data.n_hotels_used.toLocaleString("id-ID");
    $("heat").addEventListener("click", (e) => {
      const b = e.target.closest(".hc"); if (!b) return;
      $("heat").querySelectorAll(".hc.on").forEach((x) => x.classList.remove("on")); b.classList.add("on");
      const n = names[+b.dataset.n], t = +b.dataset.t, v = H[n];
      $("heatDetail").innerHTML = `Di hotel <strong>bintang ${t}</strong>, rata-rata <strong>${pct(v[t - 1])}</strong> review membahas <strong>${esc(n.toLowerCase())}</strong> (${per[t]} hotel). Bintang 1: ${pct(v[0])}, bintang 5: ${pct(v[4])}.`;
    });
    const ins = names.map((n) => ({ n, v: H[n], r: Math.max(...H[n]) - Math.min(...H[n]) })).sort((a, b) => b.r - a.r).slice(0, 6);
    $("insights").innerHTML = ins.map((x) => {
      const d = x.v[4] - x.v[0], dirTxt = d >= 0 ? "naik" : "turun";
      return `<div class="ins"><div class="ins-a">${esc(x.n)}</div><p>Rata-rata ${dirTxt} dari <strong>${pct(x.v[0])}</strong> di bintang 1 menjadi <strong>${pct(x.v[4])}</strong> di bintang 5.</p></div>`;
    }).join("");
  }

  /* ------------------------------------------------------------ hasil penelitian & metode */
  function buildResults() {
    const e = MODEL.eval, d = MODEL.data;
    const bs = [
      [pct(e.acc), `perkiraan bintang tepat di hotel yang belum pernah dilihat model (tebakan acak: ${pct(e.base_random_acc)}, tebak kelas terbanyak: ${pct(e.base_majority_acc)})`],
      [pct(e.acc_pm1), "perkiraan meleset paling jauh satu bintang"],
      [d.n_hotels_used.toLocaleString("id-ID"), `hotel dipakai (dari ${d.n_hotels_all}), masing-masing punya minimal ${MODEL.train_min} review berteks`],
      [String(MODEL.topics.length), "topik teks yang dicari di tiap review"],
    ];
    $("bigstats").innerHTML = bs.map(([v, t]) => `<div class="bs reveal"><div class="bs-v">${v}</div><p>${t}</p></div>`).join("");
    const nd = MODEL.topics.filter((t) => t.discovered).length;
    $("metaTopics").innerHTML = `Kalimat dari ${d.n_reviews.toLocaleString("id-ID")} review dikelompokkan otomatis dengan NMF (${d.n_sentences.toLocaleString("id-ID")} kalimat). ${nd} dari ${MODEL.topics.length} topik muncul sebagai kelompok sendiri. Tiap topik diberi nama dan kata kuncinya dilengkapi dari kosakata data. Foto belum dipakai.`;
    $("metaModel").innerHTML = `Satu baris per hotel: % review yang membahas tiap topik, plus wilayah. Regresi logistik multinomial, diuji pada ${e.n_test} hotel yang disisihkan (${pct(e.acc)} tepat, rata-rata meleset ${dec(e.mae_tier, 1)} bintang).`;
    $("metaAssoc").innerHTML = `Di tiap kelas bintang, rating review dibandingkan antara review yang membahas dan tidak membahas sebuah topik (regresi OLS, memperhitungkan panjang review dan wilayah). Hasilnya hubungan, bukan sebab-akibat.`;
    $("topicList").innerHTML = MODEL.topics.map((t) => `<div class="tp"><b>${esc(t.id)}</b><span>${esc(t.top.join(", "))}</span></div>`).join("");
    $("ticker").innerHTML = [0, 1].map(() => MODEL.topics.map((t) => `<span>${esc(t.id)}</span>`).join("")).join("");
    $("statReviews").dataset.count = d.n_reviews; $("statHotels").dataset.count = d.n_hotels_all; $("statTopics").dataset.count = MODEL.topics.length;
    $("footReviews").textContent = d.n_reviews.toLocaleString("id-ID"); $("footHotels").textContent = d.n_hotels_all.toLocaleString("id-ID");
  }

  /* ------------------------------------------------------------ polesan */
  function polish() {
    const nav = $("nav");
    const onScroll = () => nav.classList.toggle("scrolled", window.scrollY > 8);
    onScroll(); window.addEventListener("scroll", onScroll, { passive: true });
    $("themeBtn").addEventListener("click", () => {
      const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      const next = cur === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("theme", next); } catch (e) { /* abaikan */ }
    });
  }
  function observeReveal() {
    const els = document.querySelectorAll(".reveal:not(.in)");
    if ("IntersectionObserver" in window && !reduce) {
      const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { threshold: 0.12 });
      els.forEach((el) => io.observe(el));
    } else els.forEach((el) => el.classList.add("in"));
  }
  function countUp() {
    document.querySelectorAll("[data-count]").forEach((el) => {
      const to = Number(el.dataset.count), fmt = (v) => Math.round(v).toLocaleString("id-ID");
      if (reduce) { el.textContent = fmt(to); return; }
      const t0 = performance.now(), dur = 1200;
      const tick = (t) => { const p = Math.min(1, (t - t0) / dur); el.textContent = fmt(to * (1 - Math.pow(1 - p, 3))); if (p < 1) requestAnimationFrame(tick); };
      requestAnimationFrame(tick);
    });
  }

  polish();
  observeReveal();
  loadJSON("profile_model.json").then((m) => {
    MODEL = m; PREP = Profile;
    MODEL.train_min = m.min_qualified; MODEL.min_qualified = 1;   // input satu paragraf: cukup satu kalimat yang bisa dibaca
    buildInput(); buildBenchmark(); buildResults(); observeReveal(); countUp();
  }).catch(() => {
    $("empty").innerHTML = `<h3>Data belum termuat</h3><p class="note">Muat ulang halaman. Jika masih gagal, pastikan file profile_model.json ikut ter-deploy.</p>`;
    countUp();
  });
})();
