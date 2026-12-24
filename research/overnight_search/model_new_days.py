"""Read-only: the live edge model, walk-forward, before vs after Dec 9 2026 (days added after the edge loop stopped)."""
import sys,time; sys.path.insert(0,'.')
import numpy as np
from kalshi15m import edge as E
R=E.rows(E.load_panels(log=lambda *a:None)); p,td=E.walk_predict(R,lambda *a:None)
b=E.bets(R,p); L=['KXNEAR15M','KXSOL15M','KXXRP15M']
d=lambda s:int(time.mktime(time.strptime(s,'%Y-%m-%d'))//86400)
print('days',time.strftime('%m-%d',time.gmtime(int(td[0])*86400)),time.strftime('%m-%d',time.gmtime(int(td[-1])*86400)))
def show(n,m):
    x=b['pnl'][m]; dd=b['day'][m]
    if len(x)<5: print(n,len(x)); return
    u=td[(td>=dd.min())&(td<=dd.max())]; s=np.array([x[dd==i].sum() for i in u])
    print(f"{n:26} bets {len(x):5} {100*x.mean():+.2f}c  day-t {s.mean()/(s.std(ddof=1)/len(s)**.5):+.2f}  days up {(s>0).sum()}/{len(s)}")
liv=np.isin(b['coin'],L); D=b['day']
for a,z,n in (('2026-01-01','2026-12-09','to Dec 8'),('2026-12-09','2027-01-01','Dec 9 on (new)')):
    w=(D>=d(a))&(D<d(z)); show('live 3 coins '+n,liv&w); show('all 9 '+n,w)
    if n.startswith('Dec 9'):
        for c in np.unique(b['coin']): show('  '+c,(b['coin']==c)&w)
