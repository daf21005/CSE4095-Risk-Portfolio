#!/usr/bin/env python3
"""Download one year of unadjusted OHLCV + adjusted close for S&P 500 tickers."""
import argparse, io, os, time
import pandas as pd
import requests, yfinance as yf
URL='https://en.wikipedia.org/wiki/List_of_S%26P_500_companies'
def tickers_from_web():
    r=requests.get(URL,headers={'User-Agent':'Mozilla/5.0'},timeout=30); r.raise_for_status()
    return [str(x).upper().replace('.','-') for x in pd.read_html(io.StringIO(r.text))[0]['Symbol']]
def main():
    p=argparse.ArgumentParser(); p.add_argument('--tickers-file'); p.add_argument('--tickers'); p.add_argument('--limit',type=int); p.add_argument('--pause',type=float,default=2.0); p.add_argument('--out',default='data/daily_prices.csv'); p.add_argument('--resume',action='store_true'); a=p.parse_args()
    if a.tickers: ts=[x.strip().upper() for x in a.tickers.split(',')]
    elif a.tickers_file:
        d=pd.read_csv(a.tickers_file); c=next((x for x in d if x.lower() in ('ticker','symbol')),d.columns[0]); ts=d[c].dropna().astype(str).str.upper().tolist()
    else: ts=tickers_from_web()
    ts=list(dict.fromkeys(ts)); ts=ts[:a.limit] if a.limit else ts
    os.makedirs(os.path.dirname(a.out) or '.',exist_ok=True); done=set(); frames=[]
    partial=a.out+'.partial'
    if a.resume and os.path.exists(partial):
        old=pd.read_csv(partial); frames=[old]; done=set(old.ticker.unique())
    for i,t in enumerate([x for x in ts if x not in done],1):
        err=''
        for attempt in range(2):
            try:
                h=yf.Ticker(t).history(period='1y',auto_adjust=False)
                if h is not None and not h.empty and 'Close' in h:
                    adj=h['Adj Close'] if 'Adj Close' in h else h['Close']
                    d=pd.DataFrame({'ticker':t,'date':h.index.date,'open':h['Open'].values,'high':h['High'].values,'low':h['Low'].values,'close':h['Close'].values,'volume':h['Volume'].values,'adj_close':adj.values})
                    d=d.dropna(subset=['close']); frames.append(d); break
                err='empty price history'
            except Exception as e: err=f'{type(e).__name__}: {e}'
            time.sleep(max(a.pause,2))
        else: print(f'{t}: ERROR {err}',flush=True)
        if i%20==0 and frames: pd.concat(frames,ignore_index=True).to_csv(partial,index=False)
        print(f'[{i}] {t}: {"OK" if not err else "check error above"}',flush=True); time.sleep(a.pause)
    if frames:
        out=pd.concat(frames,ignore_index=True).drop_duplicates(['ticker','date']).sort_values(['ticker','date'])
        out.to_csv(a.out,index=False)
        if os.path.exists(partial): os.remove(partial)
        print(f'Wrote {len(out)} daily rows to {a.out}; {out.ticker.nunique()} tickers.')
    else: print('No price rows were downloaded.')
if __name__=='__main__': main()
