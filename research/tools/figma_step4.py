"""新建 Figma 应用并尝试读取一次性 Client Secret。"""
import json
from playwright.sync_api import sync_playwright

NAME = "dsh-figma"
REDIRECT = "http://127.0.0.1:38517/callback"
OUT = r"D:\新建文件夹\wx\out\figma_new.png"


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        page = b.contexts[0].pages[0]
        # 关掉可能开着的弹窗
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        page.wait_for_timeout(800)
        page.get_by_role("button", name="Create a new app").first.click()
        page.wait_for_timeout(3000)
        print("--- after click ---")
        print(page.inner_text("body")[-1200:])
        inputs = page.query_selector_all("input")
        print("inputs:", [(i.get_attribute("placeholder"), i.input_value()) for i in inputs][:6])
        page.screenshot(path=OUT, full_page=True)
        print("shot:", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
