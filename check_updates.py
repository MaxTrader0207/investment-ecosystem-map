#!/usr/bin/env python3
"""每週檢查各實體自上次資料截止日（meta.asOf）後的新交易與公告，寫成 pending.json（待人工確認），
再重建 Dashboard。不會自動改 data.json：新資訊一律要人工查證後才併入。

目錄結構（repo 根目錄）：
  template.html、build.py           ← 從 skill 取出
  data/<slug>/data.json             ← 各實體資料
  docs/<Slug>_Ecosystem_Capital_Map.html  ← 輸出（GitHub Pages）
環境變數：ANTHROPIC_API_KEY（必填）、ANTHROPIC_MODEL（預設 claude-sonnet-5-5）、MAX_ITEMS（預設 8）
"""
import datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.request

API = "https://api.anthropic.com/v1/messages"
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
MAX_ITEMS = int(os.environ.get("MAX_ITEMS", "8"))

# —— 去重：同一件事常被不同媒體各報一次，或上週已收錄、已在待確認、已查證後排除，這裡在寫入 pending.json 前先濾掉 ——
def _norm(s): return re.sub(r"[\s\W_]+", "", str(s or "").lower().replace("更新：", "").replace("更新:", ""))
def _grams(s):
    s = _norm(s); return {s[i:i + 2] for i in range(len(s) - 1)} or {s}
def _nums(s): return set(re.findall(r"\d+(?:\.\d+)?", str(s or "").replace(",", "")))
def _days(a, b):
    try:
        f = lambda d: time.mktime(time.strptime(str(d)[:10], "%Y-%m-%d"))
        return abs(f(a) - f(b)) / 86400
    except Exception: return 0 if str(a)[:7] == str(b)[:7] else 99
_COMMON = set()   # 各家公司與交易對象的名稱：太常出現，不能當成「同一件事」的依據
def _words(s): return {w for w in re.findall(r"[a-z][a-z0-9\-]{4,}", str(s or "").lower())}
def load_common(root="."):
    for slug in os.listdir(os.path.join(root, "data")):
        p = os.path.join(root, "data", slug, "data.json")
        if not os.path.exists(p): continue
        d = json.load(open(p, encoding="utf-8"))
        _COMMON.update(_words(d["meta"].get("entity")) | _words(d["meta"].get("ticker")))
        for n in d.get("nodes", []): _COMMON.update(_words(n.get("name")))
def same_event(a, b):
    """兩筆是不是同一件事：日期相近，且標題的兩字片段重疊夠高；對象相同或金額數字相同時，門檻放寬。"""
    cpg = (_grams(a.get("counterparty")) if a.get("counterparty") else set()) | (_grams(b.get("counterparty")) if b.get("counterparty") else set())
    ga, gb = (_grams(a.get("t")) - cpg) or _grams(a.get("t")), (_grams(b.get("t")) - cpg) or _grams(b.get("t"))   # 對象名稱本身不算相似，否則同一對象的兩件事會被當成同一件
    j = len(ga & gb) / max(1, len(ga | gb))
    dd = _days(a.get("d"), b.get("d"))
    if dd > 10: return False            # 相隔超過十天一律當成新進展（例如「宣布收購」與幾個月後的「完成收購」），不濾
    if j >= 0.6: return True
    if dd > 4: return False
    ca, cb = _norm(a.get("counterparty")), _norm(b.get("counterparty"))
    same_cp = bool(ca) and (ca == cb or ca in cb or cb in ca)
    na, nb = _nums(str(a.get("t")) + str(a.get("x"))) - {"2025", "2026", "2027"}, _nums(str(b.get("t")) + str(b.get("x"))) - {"2025", "2026", "2027"}
    big = {n for n in na & nb if len(n.replace(".", "")) >= 2}
    if j >= 0.3 and (same_cp or len(big) >= 2) or j >= 0.42: return True
    # 標題寫法不同時，再比「短的那一邊有多少出現在另一邊的標題＋說明裡」
    fa, fb = _grams(str(a.get("t")) + str(a.get("x") or "")), _grams(str(b.get("t")) + str(b.get("x") or ""))
    ov = max(len(ga & fb) / max(1, len(ga)), len(gb & fa) / max(1, len(gb)))
    if ov >= 0.55 and (same_cp or len(big) >= 1): return True
    # 兩邊都提到同一個少見的英文專有名詞（產品、案名、公司），而且內容有一定重疊：多半是同一件事的不同寫法
    cpw = _words(a.get("counterparty")) | _words(b.get("counterparty")) | _COMMON
    return bool((_words(a.get("t")) & _words(b.get("t"))) - cpw) and ov >= 0.35
def dedupe(items, existing, seen_urls):
    """existing：已收錄的事件、待確認、已排除（都是含 d、t 的 dict）。回傳（保留的, 被濾掉的筆數）。"""
    keep, drop = [], 0
    for i in items:
        if i.get("url") in seen_urls or any(same_event(i, e) for e in existing) or any(same_event(i, k) for k in keep): drop += 1
        else: keep.append(i)
    return keep, drop

def ask(entity, ticker, since, known, skip=(), rep_hint="", uses=6):
    prompt = f"""請用網路搜尋，找出「{entity}（{ticker}）」在 {since} 之後新公布的：投資、入股、收購、處分、合資、大型採購或算力合約、融資發債，以及財報、監管裁定等重大公告。
已收錄的交易對象（若只是既有交易的進展，也要列出並在 t 開頭標「更新：」）：{', '.join(known[:60])}
{("以下事項已經收錄、已在待確認，或查證後已排除，不要再列，除非有新的金額、日期或狀態：" + "；".join(skip[:40]) + chr(10)) if skip else ""}同一件事只列一筆，選最原始的來源（公司公告、申報文件優先於轉載）。
只回傳 JSON 陣列，不要其他文字。每筆格式：{{"d":"YYYY-MM-DD","t":"一句標題","x":"一句說明（含金額）","url":"原始來源網址","counterparty":"對象名稱或空字串"}}。
{rep_hint}沒有就回傳 []。最多 {MAX_ITEMS} 筆，日期必須晚於 {since}，網址必須是你實際搜尋到的頁面。"""
    body = {"model": MODEL, "max_tokens": 4000, "messages": [{"role": "user", "content": prompt}],
            "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": uses}]}
    req = urllib.request.Request(API, data=json.dumps(body).encode(), headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"})
    res = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=300) as r: res = json.load(r)
            break
        except urllib.error.HTTPError as e:
            # 把 API 回的錯誤內容讀出來：只看「400 Bad Request」無從判斷是餘額不足、模型名稱錯，還是請求格式有問題
            raw = e.read().decode("utf-8", "replace")
            try: msg = json.loads(raw).get("error", {}).get("message", "") or raw
            except Exception: msg = raw
            msg = " ".join(msg.split())[:300]
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < 2:
                wait = int(e.headers.get("retry-after") or 0) or 20 * (attempt + 1)
                print(f"   …{entity}：HTTP {e.code}，{min(wait, 90)} 秒後重試（{msg[:120]}）"); time.sleep(min(wait, 90)); continue
            raise RuntimeError(f"HTTP {e.code}：{msg}")
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 2: print(f"   …{entity}：連線問題，20 秒後重試（{e}）"); time.sleep(20); continue
            raise
    text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
    m = re.search(r"\[.*\]", text, re.S)
    try: items = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError: items = []
    return [i for i in items if isinstance(i, dict) and str(i.get("d", "")) > since and str(i.get("url", "")).startswith("http")]

def rep_hint(d, today=None):
    """下次財報日還沒經公司確認（沒填，或是推估且在 60 天內）時，請模型順便查公司是否已公告日期。確認後 data.json 改成 conf:true 就不會再問。"""
    rep = (d.get("fin") or {}).get("rep")
    if not isinstance(rep, dict) or rep.get("conf"): return ""
    nxt = rep.get("next"); today = today or datetime.date.today().isoformat()
    if nxt and not (0 <= _days(today, nxt) <= 60 and str(nxt) >= today): return ""
    return (f"另外請查：公司是否已正式公告下一次財報（或法說會）的發布日期？" + (f"目前只有推估日 {nxt}。" if nxt else "目前沒有日期。") +
            "若已公告，加一筆，t 以「財報日確認：」開頭並寫明日期，d 填公告日，url 填公司投資人關係頁或公告；還沒公告就不要列。\n")

# —— 人事與治理：美股公司一律以 SEC Form 8-K 為準 ——
def is_sec_filer(M):
    """會向 SEC 申報 8-K 的公司：代號是純英文字母（NVDA、MSFT…）。外國發行人（如 TSM 申報 6-K）與未上市公司不算；
    需要例外時在 data.json 的 meta 寫 "sec": true 或 false。"""
    if isinstance(M.get("sec"), bool): return M["sec"]
    return bool(re.fullmatch(r"[A-Z]{1,5}", str(M.get("ticker", "")).strip()))
def gov_hint(M, since):
    if not is_sec_filer(M): return ""
    return (f"另外請查人事與治理異動，以 SEC EDGAR 的 Form 8-K 為準：找 {since} 之後申報、含 Item 5.02（董事或高階主管離任、任命、薪酬安排）、"
            "5.03（章程修訂）、5.07（股東會表決）、4.01／4.02（更換會計師、財報不可信賴）的 8-K。有就各列一筆："
            "t 以「治理異動（8-K）：」開頭並寫明 Item 編號、人名與職稱；d 填 8-K 的事件日（Date of earliest event reported），申報日寫在 x；"
            "url 必須是 sec.gov 上該份 8-K 或其附件。媒體有報導但查不到對應 8-K 的，t 改以「治理傳聞（未見 8-K）：」開頭。沒有就不要列。\n")

# —— 查詢頻率：每家隔週查一次；剛公布財報的公司（財報日在過去 8 天內）當週一定查。每次約可省一半 API 費用 ——
EVERY_DAYS = int(os.environ.get("CHECK_EVERY_DAYS", "12"))      # 距上次查詢滿幾天才再查（每週一執行時，12 天＝隔週）
EARN_DAYS = int(os.environ.get("CHECK_EARN_DAYS", "8"))         # 財報日過後幾天內視為「財報週」
def _since(a, b):
    """b 比 a 晚幾天（a、b 為 YYYY-MM-DD）；日期不完整時回傳 None。"""
    try: return (datetime.date.fromisoformat(str(b)[:10]) - datetime.date.fromisoformat(str(a)[:10])).days
    except Exception: return None
def should_check(d, last, today, force=False):
    """回傳（這次要不要查, 原因）。last＝上次成功查詢的日期，沒有紀錄時為 None。"""
    if force: return True, "全部查詢"
    rep = (d.get("fin") or {}).get("rep") or {}
    for k, label in (("last", "剛公布財報"), ("next", "預定財報日剛過")):
        n = _since(rep.get(k), today)
        if n is not None and 1 <= n <= EARN_DAYS and (last is None or str(last) <= str(rep.get(k))[:10]):   # 財報日之後還沒查過
            return True, f"{label}（{rep.get(k)}）"
    n = _since(last, today) if last else None
    if n is None: return True, "沒有查詢紀錄"
    if n >= EVERY_DAYS: return True, f"距上次查詢 {n} 天"
    return False, f"上次 {last} 已查，隔週再查"

def main(root="."):
    summary = []; failed = []; stop = ""; dups = 0; skipped = []
    today = os.environ.get("CHECK_TODAY") or datetime.date.today().isoformat()
    force = (os.environ.get("CHECK_ALL") or "").strip().lower() in ("1", "true", "yes")
    st_p = os.path.join(root, "data", "check_state.json")
    state = json.load(open(st_p, encoding="utf-8")) if os.path.exists(st_p) else {}
    slugs = [x for x in sorted(os.listdir(os.path.join(root, "data"))) if os.path.exists(os.path.join(root, "data", x, "data.json"))]
    if not state:   # 第一次啟用：把公司分成兩半錯開，之後兩半輪流，每週的查詢量才會平均
        state = {x: (datetime.date.fromisoformat(today) - datetime.timedelta(days=14 if i % 2 == 0 else 7)).isoformat() for i, x in enumerate(slugs)}
    has_key = bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip())
    load_common(root)
    if not has_key: print("ℹ️ 未設定 ANTHROPIC_API_KEY：略過新動態檢查，只重建各家 Dashboard（讓更新後的現值與市值反映到頁面）")
    for slug in slugs:
        p = os.path.join(root, "data", slug, "data.json")
        d = json.load(open(p, encoding="utf-8")); M = d["meta"]
        known = [n["name"] for n in d["nodes"]]
        seen = {e.get("t") for e in d.get("events", [])}
        pend_p = os.path.join(root, "data", slug, "pending.json"); dis_p = os.path.join(root, "data", slug, "dismissed.json")
        old = json.load(open(pend_p, encoding="utf-8")) if os.path.exists(pend_p) else []
        dismissed = json.load(open(dis_p, encoding="utf-8")) if os.path.exists(dis_p) else []   # 查證後排除的項目：[{d,t,url,why}]
        recent = [e for e in d.get("events", []) if _days(e.get("d"), M["asOf"]) <= 60]
        existing = recent + old + dismissed
        seen_urls = {v[1] for v in d.get("sources", {}).values() if len(v) > 1} | {o.get("url") for o in old} | {o.get("url") for o in dismissed}
        skip = [f"{e.get('d')} {e.get('t')}" for e in sorted(existing, key=lambda e: str(e.get("d")), reverse=True)]
        items = []; dup = 0
        go, why = should_check(d, state.get(slug), today, force)
        if has_key and not go:
            skipped.append(M["entity"])
        elif has_key and stop:
            failed.append((M["entity"], "未查詢（" + stop + "）"))
        elif has_key:
            try:
                items = [i for i in ask(M["entity"], M.get("ticker", ""), M["asOf"], known, skip, rep_hint(d) + gov_hint(M, M["asOf"]), 8 if is_sec_filer(M) else 6) if i.get("t") not in seen]
                items, dup = dedupe(items, existing, seen_urls); dups += dup
                state[slug] = today
            except Exception as e:
                print(f"⚠️ {slug}：查詢失敗 {e}（仍會重建頁面）"); failed.append((M["entity"], str(e)))
                low = str(e).lower()
                # 餘額不足、金鑰無效這類問題，後面每一家都會失敗：不再逐家重試，直接講清楚
                if "credit balance" in low or "billing" in low: stop = "API 帳戶餘額不足"
                elif "401" in low or "authentication" in low or "invalid x-api-key" in low: stop = "API 金鑰無效或已過期"
                if stop: print(f"⛔ {stop}：其餘公司這次不再查詢，只重建頁面")
        urls = {o.get("url") for o in old}
        merged = old + [i for i in items if i.get("url") not in urls]
        if merged != old: json.dump(merged, open(pend_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        out = os.path.join(root, "docs", f"{M.get('fileSlug', slug)}_Ecosystem_Capital_Map.html")
        subprocess.run([sys.executable, os.path.join(root, "build.py"), p, os.path.join(root, "template.html"), out], check=True)
        new = len(merged) - len(old)
        summary.append(f"| {M['entity']} | {'—（' + why + '）' if has_key and not go else str(new) + '（' + why + '）' if has_key else new} | {len(merged)} |")
        if has_key and not go: print(f"⏭️ {M['entity']}：這次不查（{why}）")
        elif has_key and not (failed and failed[-1][0] == M["entity"]): print(f"✅ {M['entity']}：新增待確認 {new} 筆（累計 {len(merged)}）" + (f"，另濾掉重複 {dup} 筆" if dup else ""))
    if has_key:
        json.dump(state, open(st_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"📅 本次查詢 {len(slugs) - len(skipped)} 家、略過 {len(skipped)} 家（隔週輪流；剛公布財報的公司當週必查）")
    s = os.environ.get("GITHUB_STEP_SUMMARY")
    if s:
        with open(s, "a", encoding="utf-8") as f:
            f.write("## 投資生態圈每週檢查\n\n| 實體 | 本週新增待確認 | 累計待確認 |\n|---|---|---|\n" + "\n".join(summary) + "\n" + (f"\n本次查詢 {len(slugs) - len(skipped)} 家、略過 {len(skipped)} 家：每家隔週查一次，剛公布財報的公司當週必查；要一次查全部，手動執行時勾選「全部查詢」。\n" if has_key else "") + (f"\n已濾掉 {dups} 筆重複（同一件事的不同報導，或已收錄、已在待確認、已排除的項目）。\n" if dups else ""))
            if failed:
                f.write(f"\n### ⚠️ 這次沒查到新動態的公司：{len(failed)} 家\n\n" + (f"**原因：{stop}。** 請到 Claude Console 處理後，再手動執行一次。\n\n" if stop else "") + "| 實體 | 原因 |\n|---|---|\n" + "\n".join(f"| {a} | {b.replace('|', '/')} |" for a, b in failed) + "\n")
    if has_key:   # 給 notify_changes.py 用：查詢不完整時開 Issue 通知（這個檔案不會提交）
        json.dump({"date": today, "failed": failed, "stop": stop, "checked": len(slugs) - len(skipped) - len(failed), "skipped": len(skipped)},
                  open(os.path.join(root, ".check_report.json"), "w", encoding="utf-8"), ensure_ascii=False)
    if failed:
        print(f"\n⚠️ 共 {len(failed)} 家這次沒查到新動態：" + "、".join(a for a, _ in failed) + (f"（{stop}）" if stop else ""))
        # 讓 GitHub 在執行紀錄頁顯示黃色警告，不必點進紀錄才知道
        print(f"::warning title=新動態檢查不完整::{len(failed)} 家沒有查到：" + "、".join(a for a, _ in failed) + (f"。原因：{stop}" if stop else ""))

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
