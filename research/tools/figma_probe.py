"""通过 CDP 操作已登录的 Chrome，打开 Figma 开发者应用页并截屏。"""
import sys
from playwright.sync_api import sync_playwright

URL = "https://www.figma.com/developers/apps"
SHOT = r"D:\新建文件夹\wx\out\figma_dev.png"


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9333")
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)
        print("url:", page.url)
        print("title:", page.title())
        body = page.inner_text("body")[:1200]
        print("--- body ---")
        print(body)
        page.screenshot(path=SHOT, full_page=False)
        print("shot:", SHOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
