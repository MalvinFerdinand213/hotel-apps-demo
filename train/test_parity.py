"""Uji paritas Python <-> JS: python test_parity.py"""
import json, subprocess, sys
import pandas as pd
from profile_ref import profile

m = json.load(open("../public/profile_model.json"))
d = pd.read_csv("data_clean.csv").fillna({"review_text": ""})
cases = []
for pid, g in list(d.groupby("place_id"))[:150]:
    texts = g.review_text.tolist()
    cases.append({"texts": texts, "region": g.region.iloc[0], "exp": profile(texts, g.region.iloc[0], m)})
json.dump(cases, open("/tmp/parity.json", "w"))
js = r"""
const P=require('../public/profile.js'),m=require('../public/profile_model.json'),c=require('/tmp/parity.json');
let bad=0,maxd=0;
for(const k of c){
  const r=P.profile(k.texts.map(t=>({text:t})),{region:k.region,tier:3},m);
  if(r.nq!==k.exp.nq){bad++;continue}
  if(!k.exp.probs||!r.pred)continue;
  const d=Math.max(...r.shares.map((s,i)=>Math.abs(s-k.exp.shares[i])),...r.pred.probs.map((p,i)=>Math.abs(p-k.exp.probs[i])));
  maxd=Math.max(maxd,d); if(d>1e-9)bad++;
}
console.log(JSON.stringify({cases:c.length,mismatch:bad,maxdiff:maxd}));process.exit(bad?1:0)
"""
r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
print(r.stdout.strip(), r.stderr.strip()[:300]); sys.exit(r.returncode)
