"""在已登录 Chrome（CDP）里打开 Figma 开发者页并体检登录态。"""
import sys
from playwright.sync_api import sync_playwright

SHOT = r"D:\新建文件夹\wx\out\figma_dev2.png"


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        ctx = b.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.figma.com/files", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        print("files url:", page.url, "| title:", page.title())
        page.goto("https://www.figma.com/developers/apps", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        print("dev url:", page.url, "| title:", page.title())
        print(page.inner_text("body")[:600].replace("\n", " | "))
        page.screenshot(path=SHOT)
        print("shot:", SHOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
