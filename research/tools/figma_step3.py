"""切到 Figma 应用的 OAuth credentials 页，读取 Client ID 与重定向地址设置。"""
import json
from playwright.sync_api import sync_playwright

OUT = r"D:\新建文件夹\wx\out\figma_oauth.png"


def dump(page, tag):
    print(f"=== {tag} ===")
    print(page.inner_text("body")[:1800])
    vals = []
    for el in page.query_selector_all("input"):
        try:
            vals.append([el.get_attribute("placeholder"), el.input_value()])
        except Exception:
            pass
    print("inputs:", json.dumps(vals, ensure_ascii=False)[:800])
    btns = [b.inner_text().strip() for b in page.query_selector_all("button") if (b.inner_text() or "").strip()]
    print("buttons:", json.dumps(btns[:25], ensure_ascii=False))


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        ctx = b.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.get_by_text("OAuth credentials", exact=True).first.click()
        page.wait_for_timeout(5000)
        dump(page, "OAuth credentials")
        page.screenshot(path=OUT, full_page=True)
        print("shot:", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
