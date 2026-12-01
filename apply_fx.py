#!/usr/bin/env python3
"""把 data.json 裡以當地貨幣記錄的金額，依 data/extras.json 的 fx 匯率換算成美元（US$ 十億）。
匯率只在 extras.json 一處維護：改了匯率後執行 `python apply_fx.py .`，再重建頁面即可。

可放 lc 的位置：fin、debt，以及 dues 的每一筆。
  "lc": {"cur": "JPY", "total": 32600}          → total ＝ 32600 ÷ 匯率（lc 的金額單位是「十億當地貨幣」）
  "lc": {"cur": "TWD", "total": 41.95, "totalUsd": 3.9}   → 另有美元計價的部分時，用 <欄位>Usd 直接相加
說明文字要跟著匯率變動時，寫在 <欄位>Tpl（例如 noteTpl、cashNoteTpl、whatTpl），可用兩種記號：
  {fx:JPY}          → 159.6
  {usd:JPY:32600}   → $2,043 億
沒有 lc 也沒有 Tpl 的欄位完全不動。"""
import json, os, re, sys

def fmt_yi(bn):
    y = bn * 10
    return f"${y:,.0f} 億" if y >= 100 else f"${y:.1f}".rstrip("0").rstrip(".") + " 億"
def fmt_rate(r): return f"{r:,.0f}" if r >= 1000 else f"{r:g}"

def apply(obj, fx, where, log):
    changed = False
    lc = obj.get("lc")
    if lc:
        cur = lc.get("cur")
        if cur not in fx: raise SystemExit(f"❌ {where}：extras.json 的 fx 沒有 {cur} 匯率")
        for k, v in lc.items():
            if k == "cur" or k.endswith("Usd") or v is None: continue
            new = round(v / fx[cur] + (lc.get(k + "Usd") or 0), 2 if v / fx[cur] < 10 else 1)
            if obj.get(k) != new: log.append(f"{where}.{k}：{obj.get(k)} → {new}"); obj[k] = new; changed = True
    for k in [k for k in obj if k.endswith("Tpl") and isinstance(obj[k], str)]:
        def rep(m):
            if m.group(2) not in fx: raise SystemExit(f"❌ {where}.{k}：extras.json 的 fx 沒有 {m.group(2)} 匯率")
            return fmt_rate(fx[m.group(2)]) if m.group(1) == "fx" else fmt_yi(float(m.group(3)) / fx[m.group(2)])
        new = re.sub(r"\{(fx|usd):([A-Z]{3})(?::([0-9.]+))?\}", rep, obj[k])
        if obj.get(k[:-3]) != new: obj[k[:-3]] = new; changed = True
    return changed

def main(root="."):
    ex = json.load(open(os.path.join(root, "data", "extras.json"), encoding="utf-8"))
    fx = {k: v for k, v in (ex.get("fx") or {}).items() if isinstance(v, (int, float))}
    if not fx: print("ℹ️ extras.json 沒有 fx，略過換算"); return
    log = []
    for slug in sorted(os.listdir(os.path.join(root, "data"))):
        p = os.path.join(root, "data", slug, "data.json")
        if not os.path.exists(p): continue
        d = json.load(open(p, encoding="utf-8")); ch = False
        for name in ("fin", "debt"):
            if isinstance(d.get(name), dict): ch |= apply(d[name], fx, f"{slug}/{name}", log)
        for i, u in enumerate(d.get("dues") or []): ch |= apply(u, fx, f"{slug}/dues[{i}]", log)
        if ch: json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"💱 匯率（{(ex.get('fx') or {}).get('asOf', '未標日期')}）：" + "、".join(f"{k} {fmt_rate(v)}" for k, v in fx.items()) + f"；更新 {len(log)} 個數字")
    for l in log: print("   ", l)

if __name__ == "__main__": main(sys.argv[1] if len(sys.argv) > 1 else ".")
