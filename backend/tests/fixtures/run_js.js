// Menjalankan profile.js asli (versi repo) pada kasus uji dan mencetak hasilnya sebagai JSON.
const fs = require("fs"), path = require("path");
const P = require("./profile.js");
const model = JSON.parse(fs.readFileSync(path.join(__dirname, "../../data/profile_model/profile_model.json"), "utf8"));
const pm = JSON.parse(fs.readFileSync(path.join(__dirname, "../../data/photo_themes/photo_rate_model.json"), "utf8"));
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const out = { single: cases.single.map(([t, tier, region, photos]) => { const r = P.profileText(t, { tier, region, photos: photos || [] }, model, pm); return { probs: r.pred && r.pred.probs, drivers: r.pred && r.pred.drivers.map(d => d.contrib), tierHat: r.tierHat, confidence: r.confidence, status: r.status, flags: r.flags }; }),
  multi: cases.multi.map(([ts, tier, region]) => { const r = P.profile(ts.map(t => ({ text: t })), { tier, region }, model); return { probs: r.pred && r.pred.probs, drivers: r.pred && r.pred.drivers.map(d => d.contrib), tierHat: r.tierHat, confidence: r.confidence, shares: r.shares, nq: r.nq }; }) };
console.log(JSON.stringify(out));
