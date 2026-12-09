#!/usr/bin/env python3
"""Load generated CSVs into team_risk. Requires mysql-connector-python."""
import argparse, os
import pandas as pd
import mysql.connector
from datetime import date

def val(x):
    if pd.isna(x) or x == '': return None
    return x.item() if hasattr(x,'item') else x

def main():
    p=argparse.ArgumentParser(); p.add_argument('--metrics',default='data/pilot_metrics.csv'); p.add_argument('--prices',default='data/daily_prices.csv'); p.add_argument('--skip-prices',action='store_true'); a=p.parse_args()
    if not os.path.exists(a.metrics): raise SystemExit(f'Missing {a.metrics}; run build_pilot_dataset.py first.')
    cn=mysql.connector.connect(host=os.getenv('DB_HOST','localhost'),port=int(os.getenv('DB_PORT','3306')),user=os.environ['DB_USER'],password=os.environ['DB_PASSWORD'],database=os.getenv('DB_NAME','team_risk'))
    cur=cn.cursor(); asof=date.today()
    m=pd.read_csv(a.metrics)
    m=m[m.error.fillna('')=='']
    # Reference rows: one company row per ticker; sector percentages are based on successfully fetched companies.
    for _,r in m.iterrows():
        cur.execute('INSERT INTO company (Ticker, Comp_Name, Sector) VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE Comp_Name=VALUES(Comp_Name), Sector=VALUES(Sector)',(r.ticker,(str(r.company_name)[:50] if pd.notna(r.get('company_name')) else None),val(r.sector)))
    counts=m[m.sector.notna() & (m.sector!='')].groupby('sector').size(); total=int(counts.sum())
    for sector,n in counts.items():
        cur.execute('INSERT INTO sector (sec_name,sec_percent) VALUES (%s,%s) ON DUPLICATE KEY UPDATE sec_percent=VALUES(sec_percent)',(sector,round(100*n/total,2) if total else None))
    div_cols=['dividend_rate','dividend_yield','five_year_avg_dividend_yield','payout_ratio','ex_dividend_date','shares_outstanding','fcf_dividend_coverage']
    risk_cols=['volatility_1y','max_drawdown_1y','debt_to_equity','current_ratio','free_cashflow','governance_overall_risk','price_days']
    for _,r in m.iterrows():
        t=r.ticker
        dv=[val(r.get(c)) for c in div_cols]
        cur.execute('''INSERT INTO dividend_metrics (ticker,as_of_date,dividend_rate,dividend_yield,five_year_avg_dividend_yield,payout_ratio,ex_dividend_date,shares_outstanding,fcf_dividend_coverage) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE dividend_rate=VALUES(dividend_rate),dividend_yield=VALUES(dividend_yield),five_year_avg_dividend_yield=VALUES(five_year_avg_dividend_yield),payout_ratio=VALUES(payout_ratio),ex_dividend_date=VALUES(ex_dividend_date),shares_outstanding=VALUES(shares_outstanding),fcf_dividend_coverage=VALUES(fcf_dividend_coverage)''',(t,asof,*dv))
        rv=[val(r.get(c)) for c in risk_cols]
        cur.execute('''INSERT INTO risk_metrics (ticker,as_of_date,volatility_1y,max_drawdown_1y,debt_to_equity,current_ratio,free_cashflow,governance_overall_risk,price_days) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE volatility_1y=VALUES(volatility_1y),max_drawdown_1y=VALUES(max_drawdown_1y),debt_to_equity=VALUES(debt_to_equity),current_ratio=VALUES(current_ratio),free_cashflow=VALUES(free_cashflow),governance_overall_risk=VALUES(governance_overall_risk),price_days=VALUES(price_days)''',(t,asof,*rv))
        cur.execute('''INSERT INTO daily_metrics (ticker,date,beta,trailing_pe,forward_pe) VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE beta=VALUES(beta),trailing_pe=VALUES(trailing_pe),forward_pe=VALUES(forward_pe)''',(t,asof,val(r.get('beta')),val(r.get('trailing_pe')),val(r.get('forward_pe'))))
    price_count=0
    if not a.skip_prices and os.path.exists(a.prices):
        prices=pd.read_csv(a.prices)
        sql='''INSERT INTO daily_price (ticker,date,open,high,low,close,volume,adj_close) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE open=VALUES(open),high=VALUES(high),low=VALUES(low),close=VALUES(close),volume=VALUES(volume),adj_close=VALUES(adj_close)'''
        batch=[]
        for _,r in prices.iterrows(): batch.append(tuple(val(r.get(c)) for c in ['ticker','date','open','high','low','close','volume','adj_close']))
        for start in range(0,len(batch),1000): cur.executemany(sql,batch[start:start+1000])
        price_count=len(batch)
    cn.commit()
    print(f'Loaded {len(m)} company/metric rows for as_of_date={asof}; {total} sector-classified companies; {price_count} daily_price rows.')
    cur.close(); cn.close()
if __name__=='__main__': main()
