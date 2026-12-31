"""打开已有的 Figma 应用（dsh），打印详情页文本与输入框，便于读取 Client ID / Secret。"""
import json
from playwright.sync_api import sync_playwright

OUT = r"D:\新建文件夹\wx\out\figma_app.png"


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        ctx = b.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if "developers/apps" not in page.url:
            page.goto("https://www.figma.com/developers/apps", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
        link = page.query_selector("text=dsh")
        if link:
            link.click()
        else:
            page.get_by_text("dsh", exact=False).first.click()
        page.wait_for_timeout(6000)
        print("url:", page.url)
        print("--- body ---")
        print(page.inner_text("body")[:2000])
        print("--- inputs ---")
        vals = []
        for el in page.query_selector_all("input"):
            try:
                vals.append({"name": el.get_attribute("name"), "ph": el.get_attribute("placeholder"),
                             "value": el.input_value()})
            except Exception:
                pass
        print(json.dumps(vals, ensure_ascii=False, indent=1)[:1500])
        page.screenshot(path=OUT, full_page=True)
        print("shot:", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
