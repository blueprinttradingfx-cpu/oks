#!/usr/bin/env python3
"""REJECTED idea, kept for the record: after a profit-lock exit, re-enter on a fresh N-bar closing extreme while the raw signal is still
active. 4 cells x 3 strategies; it roughly doubled trades and deepened drawdown on 2 of 3 (see AUDIT.md v2.12). Untested script."""
import sys, copy, numpy as np, pandas as pd
ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[1]); sys.path.insert(0, ROOT)
import strategy_engine as E, signals as sg
BASES={"EMA Cons":"strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml","BO Slow":"strategies/families/breakout_slow.yaml","BO Cons":"strategies/families/breakout_conservative.yaml"}

def lock_reentry(raw, close, atr, A=4.0, g=0.35, N=None):
    n=len(raw); out=np.zeros(n,int); cur=0; ref=a0=np.nan; peak=0.0; blocked=0
    cs=pd.Series(close)
    hh=cs.shift(1).rolling(N).max().to_numpy() if N else None
    ll=cs.shift(1).rolling(N).min().to_numpy() if N else None
    for i in range(n):
        r=int(raw[i])
        if blocked and r!=blocked: blocked=0
        if cur!=0 and r!=cur: cur=0
        if cur==0 and r!=0:
            if r!=blocked:
                cur,ref,a0,peak=r,close[i],atr[i],0.0
            elif N and not np.isnan(hh[i]) and ((r==1 and close[i]>hh[i]) or (r==-1 and close[i]<ll[i])):
                cur,ref,a0,peak,blocked=r,close[i],atr[i],0.0,0       # re-enter on a fresh N-bar extreme
        elif cur!=0:
            if not np.isnan(a0) and a0>0:
                gain=cur*(close[i]-ref)/a0; peak=max(peak,gain)
                if peak>=A and gain<=peak*(1-g): blocked,cur=cur,0
        out[i]=cur
    return out

rows=[]
for name,p in BASES.items():
    cfg=E.load_config(f"{ROOT}/{p}"); df,htf=E.load_data(cfg); fund=E.load_funding(cfg)
    mark=(E.load_mark_data(cfg,expected_index=df.index)
          if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy","okx_isolated_tiered_mark_proxy"} else None)
    margin_spec=(E.load_margin_spec(cfg) if cfg["risk"]["margin_model"]=="okx_isolated_tiered_mark_proxy" else None)
    sig=E.build_signals(df,htf,cfg); raw=sig["raw_target"].to_numpy(int); c=sig["close"].to_numpy(float)
    atr=sg.atr(sig["high"],sig["low"],sig["close"],96).to_numpy(float)
    st=copy.deepcopy(cfg); st["costs"]["fee_per_side"]=st["costs"]["slippage_per_side"]=0.0005
    for lab,N in [("lock only",None),("lock + re-entry N=48",48),("lock + re-entry N=96",96),("lock + re-entry N=192",192)]:
        s2=sig.copy(); s2["target"]=lock_reentry(raw,c,atr,N=N); plan=E.build_positions(s2,cfg,funding=fund)
        m=E.simulate(plan,cfg,fund,mark=mark,margin_spec=margin_spec)[0]; s=E.simulate(plan,st,fund,mark=mark,margin_spec=margin_spec)[0]
        rows.append((name,lab,m["net_return"]*100,m["max_drawdown"]*100,m["in_sample"]["net_return"]*100,m["out_of_sample"]["net_return"]*100,s["net_return"]*100,m["trades"]))
df=pd.DataFrame(rows,columns=["strategy","variant","net","mdd","IS","OOS","stress","trades"]).round(1)
print(df.to_string(index=False))
