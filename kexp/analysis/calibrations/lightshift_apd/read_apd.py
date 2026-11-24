"""Print the APD v/t vs amp table of one APD run (uses analyze_cal.apd_run). Usage: python -m kexp.analysis.calibrations.lightshift_apd.read_apd RUN_ID [--out DIR]"""
import os
import json
import argparse
import numpy as np
from . import cal as a

_p = argparse.ArgumentParser(description="APD v/t vs amp table of one APD run")
_p.add_argument("run", type=int)
_p.add_argument("--out", default=os.getcwd(), help="folder for apd_<run>.json (default: here)")
_args = _p.parse_args()
rid = _args.run
r = a.apd_run(rid)
t = list(r['t'])
print("\nper-amp v/t (V/s), mean +/- SE over the repeats:")
print("   amp   " + "".join(f"{tt*1e6:>6.0f} us          " for tt in t))
for i, x in enumerate(r['amps']):
    print(f"  {x:.2f}  " + "".join(f"{r['mean'][i,j]:8.1f} +/- {r['sem'][i,j]:5.1f}  " for j in range(len(t))))
out = dict(run=rid, amps=r['amps'].tolist(), t=[float(v) for v in t], mean=r['mean'].tolist(), sem=r['sem'].tolist(),
           fits={f"{k*1e6:.0f}us": dict(a=float(v['p'][0]), b=float(v['p'][1]),
                                         a_err=float(np.sqrt(v['cov'][0, 0])), b_err=float(np.sqrt(v['cov'][1, 1])),
                                         chi2=v['chi2'], dof=v['dof']) for k, v in r['fits'].items()},
           v_dark_mean=float(np.nanmean(r['vdark'])), v_dark_sd=float(np.nanstd(r['vdark'])))
with open(os.path.join(_args.out, f"apd_{rid}.json"), "w") as fh:
    json.dump(out, fh, indent=1)
