"""用 combobox 选团队、勾条款、提交创建 Figma 应用。"""
from playwright.sync_api import sync_playwright


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        page = b.contexts[0].pages[0]
        # 选团队
        combo = page.get_by_role("combobox").first
        combo.click()
        page.wait_for_timeout(1500)
        print("--- options ---")
        opts = page.get_by_role("option")
        print("count:", opts.count())
        for i in range(min(opts.count(), 6)):
            print(i, opts.nth(i).inner_text())
        opts.first.click()
        page.wait_for_timeout(1200)
        print("combo now:", combo.inner_text())
        # 勾条款
        cb = page.locator("input[type=checkbox]").first
        if not cb.is_checked():
            cb.check()
        page.wait_for_timeout(500)
        # 提交
        page.get_by_role("button", name="Create app").first.click()
        page.wait_for_timeout(8000)
        print("url:", page.url)
        body = page.inner_text("body")
        print("--- body tail ---")
        print(body[-1600:])
        page.screenshot(path=r"D:\新建文件夹\wx\out\figma_created2.png", full_page=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
