"""ML-02 descriptive statistics; standalone CLI accepts normalized actual long-form CSV."""
from __future__ import annotations
import argparse,statistics,json,math
from collections import Counter
import numpy as np

def summarize(values):
    a=np.asarray(values,dtype=float)
    if not len(a) or not np.isfinite(a).all():raise ValueError('At least one finite reading required.')
    freq=Counter(float(v) for v in a);highest=max(freq.values())
    modes=sorted(k for k,v in freq.items() if v==highest) if highest>1 else []
    return dict(count=int(len(a)),mean=float(a.mean()),median=float(np.median(a)),modes=modes,mode_frequency=highest if modes else 0,
                variance=float(a.var(ddof=0)),std=float(a.std(ddof=0)),minimum=float(a.min()),maximum=float(a.max()))
def histogram(a,b=None,bins=12):
    x=np.asarray(a,dtype=float);all_values=x if b is None else np.concatenate([x,np.asarray(b,dtype=float)])
    edges=np.histogram_bin_edges(all_values,bins=bins)
    def counts(v):return np.histogram(v,bins=edges)[0].tolist()
    return dict(edges=edges.tolist(),before=counts(x),after=counts(b) if b is not None else None)
def check_manual(subset,entry):
    if not isinstance(entry,dict):entry={}
    expected=summarize(subset)
    out={}
    for key in ('mean','median'):
        v=entry.get(key,'')
        try:actual=float(v);valid=math.isfinite(actual)
        except (TypeError,ValueError):actual=None;valid=False
        out[key]=dict(entered=actual if valid else None,expected=expected[key],correct=bool(valid and abs(actual-expected[key])<=.0050000001))
    mode=str(entry.get('mode','')).strip().lower()
    expected_modes=expected['modes']
    try:
        entered=[] if mode in ('none','no mode') else sorted(set(float(x.strip()) for x in mode.split(',')))
        ok=len(entered)==len(expected_modes) and all(math.isfinite(x) and math.isclose(x,y,rel_tol=1e-9,abs_tol=1e-9) for x,y in zip(entered,expected_modes))
    except (ValueError,TypeError):entered=None;ok=False
    out['mode']=dict(entered=mode,expected=expected_modes,correct=bool(mode and ok))
    return out
def main():
    import pandas as pd
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',required=True);p.add_argument('--sensor',required=True)
    a=p.parse_args();df=pd.read_csv(a.input);part=df[df.sensor_name==a.sensor].sort_values('time');values=part.value.to_numpy(float)
    if len(values)<200:p.error('200 readings required.')
    print(json.dumps(dict(full_200=summarize(values[:200]),manual_20=summarize(values[:20])),indent=2))
if __name__=='__main__':main()
