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
