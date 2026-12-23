import json, os, time, urllib.request, urllib.parse

# ตัดช่องว่างและการขึ้นบรรทัดที่ติดมากับค่า secret
TOKEN = "".join(os.environ.get("TELEGRAM_TOKEN", "").split())
CHAT = "".join(os.environ.get("TELEGRAM_CHAT_ID", "").split())
STATE_FILE = "state.json"
UA = {"User-Agent": "Mozilla/5.0 (gold-alert)"}


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
        return json.loads(r.read().decode())


def spot_price():
    try:
        return float(get_json("https://api.gold-api.com/price/XAU")["price"])
    except Exception:
        return None


def bars_yahoo():
    for host in ("query1", "query2"):
        try:
            j = get_json(f"https://{host}.finance.yahoo.com/v8/finance/chart/XAUUSD%3DX?range=5d&interval=60m")
            res = j["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            return [dict(t=t, o=q["open"][i], h=q["high"][i], l=q["low"][i], c=q["close"][i])
                    for i, t in enumerate(res["timestamp"])], "Yahoo Finance"
        except Exception:
            continue
    return None, None


def bars_binance(spot):
    if spot is None:
        return None, None
    for host in ("api.binance.com", "data-api.binance.vision"):
        try:
            j = get_json(f"https://{host}/api/v3/klines?symbol=PAXGUSDT&interval=1h&limit=120")
            out = [dict(t=k[0] // 1000, o=float(k[1]), h=float(k[2]), l=float(k[3]), c=float(k[4])) for k in j]
            shift = spot - out[-1]["c"]
            if abs(shift) > 40:
                continue
            for b in out:
                for key in "ohlc":
                    b[key] += shift
            return out, "Binance PAXG"
        except Exception:
            continue
    return None, None


def clean(bars):
    now = time.time()
    ok = [b for b in bars
          if all(isinstance(b[k], (int, float)) and b[k] > 0 for k in "ohlc") and b["t"] + 3600 <= now]
    ok.sort(key=lambda b: b["t"])
    if len(ok) < 24 or now - ok[-1]["t"] > 8 * 3600:
        return None
    return ok


def rd(v):
    return round(v * 2) / 2


def zones(bars):
    rec = bars[-24:]
    ref = bars[-1]["c"]
    atr = sum(b["h"] - b["l"] for b in bars[-14:]) / 14
    cl = [b["c"] for b in bars]
    ema = sum(cl[:20]) / 20
    for c in cl[20:]:
        ema += (c - ema) * 2 / 21
    hi = max(b["h"] for b in rec)
    lo = min(b["l"] for b in rec)
    sh, sl = [], []
    for i in range(2, len(rec) - 2):
        w = [rec[i - 2], rec[i - 1], rec[i + 1], rec[i + 2]]
        if all(rec[i]["h"] >= x["h"] for x in w):
            sh.append(rec[i]["h"])
        if all(rec[i]["l"] <= x["l"] for x in w):
            sl.append(rec[i]["l"])
    above = [v for v in sh if v > ref + 0.3 * atr] + ([ema] if ema > ref + 0.3 * atr else [])
    R = min(above) if above else (hi if hi > ref + 0.3 * atr else ref + 1.5 * atr)
    below = [v for v in sl if v < ref - 0.3 * atr]
    S0 = max(below) if below else (lo if lo < ref - 0.3 * atr else min(lo, ref - 0.3 * atr))
    if (R - 0.5 * atr) - (S0 + 0.5 * atr) < atr:
        S0 = R - 2.5 * atr
    sz = [rd(R - 0.5 * atr), rd(R)]
    bz = [rd(S0), rd(S0 + 0.5 * atr)]
    return dict(sell=sz, buy=bz, sell_stop=rd(R + atr), buy_stop=rd(S0 - atr), target=rd((sz[0] + bz[1]) / 2))


def send(text):
    if not TOKEN or not CHAT:
        raise SystemExit("ยังไม่ได้ตั้ง TELEGRAM_TOKEN หรือ TELEGRAM_CHAT_ID")
    url = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT, "text": text}).encode()
    urllib.request.urlopen(url, data=data, timeout=15).read()


def load():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"setup": None, "armed": True}


def run(p, z, st, src):
    s = st.get("setup")
    in_sell = z["sell"][0] <= p <= z["sell"][1]
    in_buy = z["buy"][0] <= p <= z["buy"][1]
    if s:
        d = 1 if s["side"] == "buy" else -1
        pl = d * (p - s["entry"]) - 0.3
        if d * (p - s["stop"]) <= 0:
            send(f"🛑 โดนตัดขาดทุน {s['side'].upper()} ที่ ${p:,.2f}\nเข้า ${s['entry']:,.2f}\nผล {pl:+.2f} USD (0.01 lot รวมสเปรด)")
            st["setup"] = None
            st["armed"] = False
        elif d * (p - s["target"]) >= 0:
            send(f"🎯 ถึงเป้า {s['side'].upper()} ที่ ${p:,.2f}\nเข้า ${s['entry']:,.2f}\nผล {pl:+.2f} USD (0.01 lot รวมสเปรด)")
            st["setup"] = None
            st["armed"] = False
    elif st.get("armed", True) and (in_sell or in_buy):
        side = "sell" if in_sell else "buy"
        stop = z["sell_stop"] if in_sell else z["buy_stop"]
        label = "🔴 SELL" if in_sell else "🟢 BUY"
        send(f"{label} XAUUSD 0.01 lot\nราคา ${p:,.2f}\nตัดขาดทุน ${stop:,.2f}\nเป้า ${z['target']:,.2f}\n(ข้อมูล: {src})")
        st["setup"] = dict(side=side, entry=p, stop=stop, target=z["target"])
        st["armed"] = False
    if not st.get("setup") and not (in_sell or in_buy):
        st["armed"] = True
    return st


def confirm(p, z):
    """เช็กซ้ำอีก 2 ครั้ง ห่างกัน 1 นาที คืนราคาล่าสุดถ้ายังอยู่โซนเดิม"""
    for key in ("sell", "buy"):
        lo, hi = z[key]
        if lo <= p <= hi:
            for n in (2, 3):
                time.sleep(60)
                p = spot_price()
                if p is None or not (lo <= p <= hi):
                    print("not confirmed at check", n, p)
                    return None
            return p
    return p  # อยู่นอกโซน ไม่ต้องยืนยัน


def main():
    if os.environ.get("TEST") == "1":
        send("✅ ทดสอบแจ้งเตือนทอง: ตั้งค่า Telegram ถูกต้อง")
        return
    spot = spot_price()
    bars, src = bars_yahoo()
    bars = clean(bars) if bars else None
    if not bars:
        bars, src = bars_binance(spot)
        bars = clean(bars) if bars else None
    if not bars:
        print("no fresh H1 candles: skip")
        return
    if spot is None:
        spot = bars[-1]["c"]
    z = zones(bars)
    print(src, spot, z)
    st = load()
    if not st.get("setup") and st.get("armed", True):
        spot = confirm(spot, z)
        if spot is None:
            return
    st = run(spot, z, st, src)
    with open(STATE_FILE, "w") as f:
        json.dump(st, f)


if __name__ == "__main__":
    main()
