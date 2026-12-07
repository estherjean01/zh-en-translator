"""
翻譯工作站自動化測試
參考 Anthropic 官方 webapp-testing Skill（github.com/anthropics/skills，Apache-2.0）的做法：
  1. 用原生 Python Playwright 撰寫測試
  2. 靜態 HTML 直接用 file:// 開啟（static_html_automation 的做法）
  3. 先等 networkidle，再截圖、找元素（reconnaissance-then-action）
  4. 同時記錄瀏覽器 console 訊息（console_logging 的做法）
為了讓結果穩定，測試時把翻譯 API 換成固定的假資料（不連外網）。

執行方式：
  pip install playwright
  playwright install chromium
  python tests/test_translator.py
截圖會存到 tests/screenshots/
"""
import json
import pathlib
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / "index.html").as_uri()
SHOTS = ROOT / "tests" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)

FAKE = {
    "今天天氣很好，我們一起去公園散步吧。": "The weather is nice today, let's go for a walk in the park together.",
    "請問車站怎麼走？": "駅へはどう行けばいいですか？",
}


def fake_api(route):
    q = parse_qs(urlparse(route.request.url).query).get("q", [""])[0]
    body = {"responseData": {"translatedText": FAKE.get(q, "[test] " + q)}}
    route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


def check(name, ok):
    print(("✅ " if ok else "❌ ") + name)
    return ok


def main():
    results, logs = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        page.on("console", lambda m: logs.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: logs.append(f"[error] {e}"))
        page.on("requestfailed", lambda r: None if "fonts.g" in r.url else logs.append(f"[error] 載入失敗 {r.url}"))
        page.route("**/api.mymemory.translated.net/**", fake_api)

        # 1. 偵察：開頁、等待、截圖
        page.goto(PAGE)
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(SHOTS / "01_home.png"), full_page=True)
        results.append(check("首頁標題正確", "翻譯工作站" in page.title()))

        # 2. 範例一鍵翻譯
        page.get_by_role("button", name="日常對話").click()
        page.wait_for_function("document.getElementById('status').textContent==='翻譯完成'")
        out = page.locator("#outputText").inner_text()
        results.append(check("中翻英範例翻譯成功", out.startswith("The weather")))
        results.append(check("翻譯紀錄新增一筆", page.locator("#history li").count() == 1))
        page.screenshot(path=str(SHOTS / "02_translate.png"), full_page=True)

        # 3. 快捷鍵 Ctrl+Enter
        page.fill("#inputText", "請問車站怎麼走？")
        page.select_option("#targetLang", "ja")
        page.press("#inputText", "Control+Enter")
        page.wait_for_function("document.getElementById('outputText').textContent.includes('駅')")
        results.append(check("Ctrl+Enter 可翻譯（中翻日）", True))

        # 4. theme-factory 流程：開啟 → 預覽 → 套用
        page.click("#themeBtn")
        page.get_by_role("button", name="Midnight Galaxy").click()
        page.click("#applyTheme")
        theme = page.evaluate("document.documentElement.getAttribute('data-theme-name')")
        results.append(check("主題套用為 Midnight Galaxy", theme == "galaxy"))
        page.screenshot(path=str(SHOTS / "03_theme.png"), full_page=True)

        # 5. 重新整理後主題與紀錄仍保留
        page.reload()
        page.wait_for_load_state("networkidle")
        kept = page.evaluate("document.documentElement.getAttribute('data-theme-name')")
        results.append(check("重新整理後主題仍保留", kept == "galaxy"))
        results.append(check("重新整理後紀錄仍保留", page.locator("#history li").count() == 2))

        # 6. 手機版畫面
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        mobile.route("**/api.mymemory.translated.net/**", fake_api)
        mobile.goto(PAGE)
        mobile.wait_for_load_state("networkidle")
        wide = mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        results.append(check("手機寬度沒有左右捲動", wide))
        mobile.screenshot(path=str(SHOTS / "04_mobile.png"), full_page=True)

        browser.close()

    # 「Failed to load resource」只是資源載入訊息，真正失敗的網址已由 requestfailed 記錄（字型除外）
    errors = [l for l in logs if l.startswith("[error]") and "Failed to load resource" not in l]
    results.append(check("瀏覽器 console 沒有錯誤", not errors))
    for e in errors:
        print("   ", e)
    print(f"\n通過 {sum(results)} / {len(results)} 項，截圖存在 {SHOTS}")


if __name__ == "__main__":
    main()
