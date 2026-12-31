"""在已登录的 Chrome(CDP) 里打开 Figma 开发者应用页，输出可见文本便于定位按钮。"""
import json
import sys
from playwright.sync_api import sync_playwright

URL = "https://www.figma.com/developers/apps"


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        ctx = b.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)
        print("url:", page.url)
        print("title:", page.title())
        txt = page.inner_text("body")
        print("--- body(1500) ---")
        print(txt[:1500])
        # 列出可点元素
        print("--- clickable ---")
        items = []
        for el in page.query_selector_all("a, button"):
            try:
                t = (el.inner_text() or "").strip()
                if t:
                    items.append(t)
            except Exception:
                pass
        print(json.dumps(items[:40], ensure_ascii=False))
        page.screenshot(path=r"D:\新建文件夹\wx\out\figma_apps.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
