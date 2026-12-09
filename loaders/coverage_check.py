#!/usr/bin/env python3
"""Check Yahoo Finance field coverage across the S&P 500 (or a supplied ticker list)."""
import argparse, csv, io, math, os, statistics, time
import pandas as pd
import yfinance as yf
import requests

WIKI_URL = 'https://en.wikipedia.org/wiki/List_of_S%26P_500_companies'
FIELDS = ['sector','dividendRate','dividendYield','fiveYearAvgDividendYield','payoutRatio','exDividendDate','sharesOutstanding','beta','debtToEquity','currentRatio','freeCashflow','overallRisk','trailingPE','forwardPE']

def clean(s): return str(s).strip().upper().replace('.', '-')
def load_tickers(path=None):
    if path:
        df = pd.read_csv(path)
        col = next((c for c in df.columns if c.lower() in ('ticker','symbol')), df.columns[0])
        return list(dict.fromkeys(clean(x) for x in df[col].dropna()))
    response = requests.get(WIKI_URL, headers={'User-Agent':'Mozilla/5.0'}, timeout=30)
    response.raise_for_status()
    return list(dict.fromkeys(clean(x) for x in pd.read_html(io.StringIO(response.text))[0]['Symbol']))

def numeric(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(float(x))
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--tickers-file'); p.add_argument('--tickers', help='comma-separated override')
    p.add_argument('--pause',type=float,default=2.0); p.add_argument('--outdir',default='data')
    p.add_argument('--limit',type=int); args=p.parse_args()
    tickers=[clean(x) for x in args.tickers.split(',')] if args.tickers else load_tickers(args.tickers_file)
    if args.limit: tickers=tickers[:args.limit]
    os.makedirs(args.outdir,exist_ok=True); rows=[]
    for i,t in enumerate(tickers,1):
        err=''; info={}
        for attempt in range(2):
            try:
                info=yf.Ticker(t).info
                if info and len(info)>2: break
                err='empty Yahoo response'
            except Exception as e: err=f'{type(e).__name__}: {e}'
            time.sleep(max(args.pause,2))
        row={'ticker':t,'error':err,'is_payer':int(numeric(info.get('dividendRate')) and info['dividendRate']>0)}
        row.update({f:info.get(f) for f in FIELDS}); rows.append(row)
        print(f'[{i}/{len(tickers)}] {t}: {"ERROR "+err if err else "OK"}',flush=True)
        time.sleep(args.pause)
    df=pd.DataFrame(rows); df.to_csv(os.path.join(args.outdir,'coverage_report.csv'),index=False)
    good=df[df.error.fillna('')=='']; payers=good[good.is_payer==1]; summary=[]
    for f in FIELDS:
        vals=good[f].dropna() if f in good else pd.Series(dtype=float)
        nums=[float(v) for v in vals if numeric(v)]
        pv=payers[f].dropna() if f in payers else []
        summary.append({'field':f,'tickers_requested':len(tickers),'tickers_ok':len(good),'n_present':len(vals),'pct_present':round(100*len(vals)/len(good),1) if len(good) else None,'payers':len(payers),'n_present_payers':len(pv),'pct_present_payers':round(100*len(pv)/len(payers),1) if len(payers) else None,'min':min(nums) if nums else None,'median':statistics.median(nums) if nums else None,'max':max(nums) if nums else None})
    pd.DataFrame(summary).to_csv(os.path.join(args.outdir,'coverage_summary.csv'),index=False)
    print(f'\nFinished: {len(good)}/{len(tickers)} tickers returned usable info; {len(payers)} payers.')
    print(f'Wrote {args.outdir}/coverage_report.csv and coverage_summary.csv')
    if len(good)<len(tickers): print('Some requests failed. Rerun with --pause 3 or higher; inspect the error column.')
if __name__=='__main__': main()
