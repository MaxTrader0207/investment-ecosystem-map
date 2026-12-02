#!/usr/bin/env python3
"""每週更新後的通知：開 GitHub Issue（repo 擁有者預設會收到 email）。
1. 有公司燈號變動時通知。
2. 新動態檢查不完整時通知：API 餘額不足或金鑰失效（之後每週都會失敗，需要處理），或一次有 3 家以上查詢失敗。
   只有一兩家暫時失敗不通知，下週會自動重試。
用法：python notify_changes.py [repo 根目錄]   需要環境變數 GH_TOKEN（GitHub Actions 內建的 GITHUB_TOKEN 即可）。
同一個標題只會開一次。"""
import json, os, subprocess, sys

root = sys.argv[1] if len(sys.argv) > 1 else "."
SITE = "https://maxtrader0207.github.io/investment-ecosystem-map/Ecosystem_Network_Map.html"
FOOT = ["", "_此為資訊整理，非投資建議。這則通知由每週更新流程自動產生。_"]

def open_issue(title, body):
    try:
        have = subprocess.run(["gh", "issue", "list", "--state", "all", "--search", f'"{title}" in:title', "--json", "title"],
                              capture_output=True, text=True, check=True).stdout
        if any(i.get("title") == title for i in json.loads(have or "[]")):
            print("已經通知過：", title); return
        subprocess.run(["gh", "issue", "create", "--title", title, "--body", body], check=True)
        print("已開 Issue：", title)
    except Exception as ex:   # 通知失敗不該讓整個更新流程失敗
        print("⚠️ 通知未送出：", ex)

def lights_notice():
    p = os.path.join(root, "data", "changelog.json")
    log = json.load(open(p, encoding="utf-8")).get("log", []) if os.path.exists(p) else []
    if not log: return None
    e = log[0]
    lights = [x for x in e.get("auto", []) if x.get("t") == "燈號變動"]
    if not lights: print("沒有燈號變動，不通知"); return None
    names = "、".join(x["e"] for x in lights[:4]) + ("…" if len(lights) > 4 else "")
    title = f"燈號變動 {e['d']}：{names}（共 {len(lights)} 家）"
    body = "\n".join([f"資料日期 **{e['d']}**（上一期 {e.get('from', '—')}），以下公司的風險燈號有變動：", ""]
                     + [f"- **{x['e']}**：{x.get('x', '')}（{x.get('why', '')}）" for x in lights]
                     + ["", f"完整內容：{SITE}#s-chg"] + FOOT)
    return title, body

def check_notice():
    p = os.path.join(root, ".check_report.json")
    if not os.path.exists(p): return None
    r = json.load(open(p, encoding="utf-8")); failed = r.get("failed") or []; stop = r.get("stop") or ""
    if not stop and len(failed) < 3:
        print(f"新動態檢查：{len(failed)} 家失敗，未達通知門檻"); return None
    run = (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
           if all(k in os.environ for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")) else "")
    title = f"每週檢查未完成 {r.get('date', '')}：{stop or str(len(failed)) + ' 家查詢失敗'}"
    todo = ("請到 Claude Console 儲值或確認額度，處理後到 GitHub Actions 手動執行一次。在處理之前，之後每週的新動態檢查都會失敗。" if "餘額" in stop
            else "請到 Claude Console 重新產生金鑰，更新 GitHub Secrets 的 ANTHROPIC_API_KEY，再手動執行一次。" if "金鑰" in stop
            else "多半是暫時性的連線或服務問題，下週會自動重試；想立刻補查可到 GitHub Actions 手動執行。")
    body = "\n".join([f"這次的新動態檢查沒有完成：成功 {r.get('checked', 0)} 家、失敗 {len(failed)} 家、本週不輪到 {r.get('skipped', 0)} 家。", "",
                      f"**該怎麼做**：{todo}", "", "現值、市值與頁面重建不受影響，仍照常更新。", "", "| 公司 | 原因 |", "|---|---|"]
                     + [f"| {a} | {str(b)[:120].replace('|', '／')} |" for a, b in failed[:30]]
                     + ((["", f"執行紀錄：{run}"]) if run else []) + FOOT)
    return title, body

if __name__ == "__main__":
    for fn in (lights_notice, check_notice):
        try:
            n = fn()
            if n: open_issue(*n)
        except Exception as ex:
            print("⚠️ 通知未送出：", ex)
