#!/usr/bin/env python3
"""Binance spot signal scanner. Signals only; never places orders."""
import json, os, sqlite3, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE=os.getenv("BINANCE_BASE_URL","https://data-api.binance.vision")
DB=os.getenv("DB_PATH","binance_signal_bot/signals.sqlite3")
TOP_N=int(os.getenv("TOP_N","60")); MIN_SCORE=float(os.getenv("MIN_SCORE","4.5"))
QUOTE_ASSETS=set(os.getenv("QUOTE_ASSETS","USDT").split(","))
HORIZONS=(5,)

def api(path,params=None):
    url=BASE+path+(("?"+urllib.parse.urlencode(params)) if params else "")
    req=urllib.request.Request(url,headers={"User-Agent":"event-contract-signal-bot/1.0"})
    with urllib.request.urlopen(req,timeout=15) as r: return json.loads(r.read().decode())

def connect():
    os.makedirs(os.path.dirname(DB) or ".",exist_ok=True)
    c=sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS signals(
      id INTEGER PRIMARY KEY AUTOINCREMENT,symbol TEXT NOT NULL,horizon INTEGER NOT NULL,
      candle_time INTEGER NOT NULL,entry_price REAL NOT NULL,direction TEXT NOT NULL,
      score REAL NOT NULL,reasons TEXT NOT NULL,expiry_ms INTEGER NOT NULL,
      exit_price REAL,outcome TEXT,settled_ms INTEGER,UNIQUE(symbol,horizon,candle_time))""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_pending ON signals(outcome,expiry_ms)")
    return c

def ema(a,n):
    if len(a)<n:return None
    k=2/(n+1); v=sum(a[:n])/n
    for x in a[n:]:v=x*k+v*(1-k)
    return v

def rsi(a,n=14):
    if len(a)<=n:return None
    ds=[b-a for a,b in zip(a[-n-1:-1],a[-n:])]
    gain=sum(max(x,0) for x in ds)/n; loss=sum(max(-x,0) for x in ds)/n
    return 100.0 if loss==0 else 100-100/(1+gain/loss)

def candles(symbol):
    raw=api("/api/v3/klines",{"symbol":symbol,"interval":"1m","limit":1000})
    now=int(time.time()*1000)
    return [{"t":int(x[0]),"o":float(x[1]),"h":float(x[2]),"l":float(x[3]),"c":float(x[4]),"v":float(x[5]),"ct":int(x[6])} for x in raw if int(x[6])<now]

def aggregate(rows,m):
    span=m*60000; groups={}
    for x in rows:
        t=(x["t"]//span)*span
        b=groups.setdefault(t,{"t":t,"o":x["o"],"h":x["h"],"l":x["l"],"c":x["c"],"v":0.0,"ct":t+span-1,"n":0})
        b["h"]=max(b["h"],x["h"]); b["l"]=min(b["l"],x["l"]); b["c"]=x["c"]; b["v"]+=x["v"]; b["n"]+=1
    return [b for b in sorted(groups.values(),key=lambda z:z["t"]) if b["n"]==m]

def adx(rows, n=14):
    if len(rows) < n * 2 + 1:
        return None
    trs=[]; plus=[]; minus=[]
    for prev, cur in zip(rows[-(n*2+1):-1], rows[-(n*2):]):
        up=cur["h"]-prev["h"]; down=prev["l"]-cur["l"]
        plus.append(up if up>down and up>0 else 0.0)
        minus.append(down if down>up and down>0 else 0.0)
        trs.append(max(cur["h"]-cur["l"],abs(cur["h"]-prev["c"]),abs(cur["l"]-prev["c"])))
    dx=[]
    for i in range(n, len(trs)+1):
        tr=sum(trs[i-n:i])
        if not tr: continue
        p=100*sum(plus[i-n:i])/tr; m=100*sum(minus[i-n:i])/tr
        dx.append(100*abs(p-m)/(p+m) if p+m else 0.0)
    return sum(dx[-n:])/len(dx[-n:]) if dx else None

def evaluate(rows, higher_rows=None):
    if len(rows)<80 or higher_rows is None or len(higher_rows)<55:
        return None
    closes=[x["c"] for x in rows]
    last=closes[-1]; e9=ema(closes,9); e21=ema(closes,21); e50=ema(closes,50)
    rv=rsi(closes); macd=ema(closes,12)-ema(closes,26)
    macd_series=[ema(closes[:i+1],12)-ema(closes[:i+1],26) for i in range(25,len(closes))]
    signal=ema(macd_series,9); hist=macd-(signal or 0)
    mom=(last/closes[-2]-1)*10000 if closes[-2] else 0
    vavg=sum(x["v"] for x in rows[-21:-1])/20
    vr=rows[-1]["v"]/vavg if vavg else 0
    strength_adx=adx(rows)
    hi=[x["c"] for x in higher_rows]
    he9=ema(hi,9); he21=ema(hi,21); he50=ema(hi,50)
    if None in (e9,e21,e50,rv,he9,he21,he50,strength_adx):
        return None
    # Require the 15m trend to agree with the 5m trend; do not trade against it.
    up_trend=e9>e21>e50 and he9>he21>he50
    down_trend=e9<e21<e50 and he9<he21<he50
    if not (up_trend or down_trend):
        return None
    # Avoid sideways markets and unusually weak directional movement.
    if strength_adx < 18:
        return None
    # Reject near-flat candles / low participation.
    if vr < 0.75:
        return None
    up=down=0.0; why=[]
    if up_trend:
        up+=2.0; why.append("5m+15m趋势同向")
    else:
        down+=2.0; why.append("5m+15m趋势同向")
    if (up_trend and last>e50) or (down_trend and last<e50):
        (up if up_trend else down)
        if up_trend: up+=1.0
        else: down+=1.0
        why.append("价格位于EMA50趋势侧")
    if (up_trend and hist>0) or (down_trend and hist<0):
        if up_trend: up+=1.0
        else: down+=1.0
        why.append("MACD动能确认")
    # RSI must support trend without being at an extreme.
    if up_trend and 50<=rv<=68:
        up+=1.0; why.append("RSI多头健康区")
    elif down_trend and 32<=rv<=50:
        down+=1.0; why.append("RSI空头健康区")
    else:
        return None
    if (up_trend and mom>0) or (down_trend and mom<0):
        if up_trend: up+=0.5
        else: down+=0.5
        why.append("短线动量同向")
    if vr>=1.0:
        if up_trend: up+=0.5
        else: down+=0.5
        why.append("成交量确认")
    if strength_adx>=25:
        if up_trend: up+=0.5
        else: down+=0.5
        why.append("ADX趋势强")
    direction="UP" if up>down else "DOWN"
    score=max(up,down)
    return direction,score,"; ".join(why)+("; ADX=%.1f VOL=%.2fx RSI=%.1f"%(strength_adx,vr,rv)),last

def exact_expiry_candle(symbol,expiry):
    # expiry_ms stores the expected 1m candle close timestamp, not its open time.
    open_time=expiry-59999
    raw=api("/api/v3/klines",{"symbol":symbol,"interval":"1m","startTime":open_time,"endTime":open_time,"limit":1})
    if not raw or int(raw[0][6])!=expiry:return None
    x=raw[0]
    return {"t":int(x[0]),"o":float(x[1]),"h":float(x[2]),"l":float(x[3]),"c":float(x[4]),"v":float(x[5]),"ct":int(x[6])}

def settle(c,market,now):
    pending=c.execute("SELECT id,symbol,expiry_ms,entry_price,direction FROM signals WHERE outcome IS NULL AND expiry_ms<=? ORDER BY expiry_ms,id",(now,)).fetchall()
    settled=0; waiting=0
    for sid,sym,expiry,entry,direction in pending:
        data=market.get(sym)
        if data is None:
            try:data=candles(sym);market[sym]=data
            except Exception as e:
                print("settlement fetch failed",sym,str(e));waiting+=1;continue
        # Never substitute a later candle: that would distort the event-contract result.
        bar=next((x for x in data if x["ct"]==expiry),None)
        if bar is None:
            try:bar=exact_expiry_candle(sym,expiry)
            except Exception as e:
                print("exact settlement fetch failed",sym,expiry,str(e));bar=None
        if bar is None:
            print("SETTLEMENT WAIT %s expiry=%d: exact 1m close unavailable"%(sym,expiry))
            waiting+=1;continue
        exitp=bar["c"]
        outcome="WIN" if ((direction=="UP" and exitp>entry) or (direction=="DOWN" and exitp<entry)) else ("LOSS" if exitp!=entry else "FLAT")
        c.execute("UPDATE signals SET exit_price=?,outcome=?,settled_ms=? WHERE id=? AND outcome IS NULL",(exitp,outcome,now,sid))
        if c.execute("SELECT changes()").fetchone()[0]:settled+=1
    c.commit()
    print("SETTLEMENT settled_now=%d waiting_exact_price=%d pending_due=%d"%(settled,waiting,len(pending)))

def main():
    c=connect(); now=int(time.time()*1000)
    info=api("/api/v3/exchangeInfo")
    allowed={s["symbol"] for s in info["symbols"] if s.get("status")=="TRADING" and s.get("isSpotTradingAllowed",True) and s.get("quoteAsset") in QUOTE_ASSETS}
    tickers=api("/api/v3/ticker/24hr")
    ranked=sorted((x for x in tickers if x["symbol"] in allowed),key=lambda x:float(x.get("quoteVolume",0)),reverse=True)
    symbols=[s for s in ("BTCUSDT","ETHUSDT") if s in allowed]
    print("Scanning selected symbols only: %s"%(",".join(symbols)))
    market={}
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs={pool.submit(candles,s):s for s in symbols}
        for f in as_completed(jobs):
            s=jobs[f]
            try:market[s]=f.result()
            except Exception as e:print("market data error",s,str(e))
    settle(c,market,now); created=0
    for sym in symbols:
        one=market.get(sym)
        if one is None or len(one)<70:continue
        for h in HORIZONS:
            bars=one if h==1 else aggregate(one,h)
            higher_bars=aggregate(one,15)
            if len(bars)<80 or len(higher_bars)<55:continue
            result=evaluate(bars,higher_bars)
            if not result:continue
            direction,strength,reasons,price=result
            if strength<MIN_SCORE:continue
            # Use the actual open of the currently active 5-minute contract window.
            # The scheduled runner must arrive promptly; otherwise skip a stale entry.
            active_raw=api("/api/v3/klines",{"symbol":sym,"interval":"5m","limit":1})
            if not active_raw:
                print("SKIP %s: active 5m candle unavailable"%sym); continue
            active=active_raw[-1]
            contract_open=int(active[0]); contract_expiry=int(active[6])
            entry_price=float(active[1])
            age_ms=int(time.time()*1000)-contract_open
            if age_ms<0 or age_ms>90000:
                print("SKIP %s: scheduled run arrived %ds after 5m window open"%(sym,max(0,age_ms//1000))); continue
            try:
                c.execute("INSERT INTO signals(symbol,horizon,candle_time,entry_price,direction,score,reasons,expiry_ms) VALUES(?,?,?,?,?,?,?,?)",
                  (sym,h,contract_open,entry_price,direction,strength,reasons,contract_expiry))
                created+=1
                print("SIGNAL %s %dm %s entry=%s score=%.2f age=%ds expiry=%d"%(sym,h,direction,entry_price,strength,age_ms//1000,contract_expiry))
            except sqlite3.IntegrityError:pass
    c.commit();print("New signals:",created)
    for h in HORIZONS:
        total,wins,losses,flats,pending=c.execute("""SELECT
          SUM(outcome IS NOT NULL),SUM(outcome='WIN'),SUM(outcome='LOSS'),
          SUM(outcome='FLAT'),SUM(outcome IS NULL) FROM signals WHERE horizon=? AND symbol IN ('BTCUSDT','ETHUSDT')""",(h,)).fetchone()
        total=total or 0; wins=wins or 0; losses=losses or 0; flats=flats or 0; pending=pending or 0
        decided=wins+losses
        rate=("%.2f%%"%(wins/decided*100)) if decided else "N/A"
        print("STATS %dm settled=%d wins=%d losses=%d flats=%d decisive=%d pending=%d win_rate=%s"%(h,total,wins,losses,flats,decided,pending,rate))
    c.close()

if __name__=="__main__":main()
