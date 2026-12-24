"""True forward test: rules that passed the search on data to one date, scored ONLY on the days after it.
    python3 research/overnight_search/old_passers_forward.py OLD_RESULTS.json"""
import json, sys, time
sys.path[:0] = [".", "research/overnight_search"]
import numpy as np
import search as Q
old = json.load(open(sys.argv[1]))
cut = old["test_days"][1]
cap = {}
class Done(Exception): pass
b0 = Q.build
def build(pan):
    r = b0(pan); cap["td"] = r[0]; return r
def grab(Mp, Mn, OV, RAW, ND, coins, full=True):
    cap.update(Mp=Mp, Mn=Mn, coins=coins); raise Done
Q.build, Q.pass_test, Q.log = build, grab, lambda *a, **k: None
try: Q.main()
except Done: pass
day = np.array([time.strftime("%Y-%m-%d", time.gmtime(int(d) * 86400)) for d in cap["td"]])
new = day > cut
print("rules passing on data to", cut, "| scored on", day[new][0], "to", day[new][-1], "=", int(new.sum()), "days")
up, tb, tp = 0, 0, 0.0
for c in old["passing"]:
    r = dict(Q.decode(c["id"], cap["coins"])); r.pop("ci", None)
    assert Q.fmt_cfg(r) == c["rule_text"], (Q.fmt_cfg(r), c["rule_text"])
    p, n = cap["Mp"][c["id"], new].astype(float), cap["Mn"][c["id"], new]
    t = p.mean() / (p.std(ddof=1) / len(p) ** .5) if p.std() else 0
    b = int(n.sum()); up += p.sum() > 0; tb += b; tp += p.sum()
    print(f"{c['rule_text']:58} was {c['cents_per_bet']:+6.2f}c ({c['bets']}b) -> new {100*p.sum()/max(b,1):+6.2f}c ({b}b) t {t:+.2f}")
print(f"{up}/{len(old['passing'])} still up; all together {100*tp/max(tb,1):+.2f}c over {tb} bets (rules overlap heavily)")
