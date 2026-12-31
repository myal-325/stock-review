"""填写新建应用表单：名称 + 归属团队 + 同意条款，然后创建。"""
import json
from playwright.sync_api import sync_playwright

NAME = "dsh-figma"
OUT = r"D:\新建文件夹\wx\out\figma_created.png"


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9335")
        page = b.contexts[0].pages[0]
        # 名称
        page.get_by_placeholder("e.g. My Figma App").fill(NAME)
        page.wait_for_timeout(500)
        # 归属团队下拉
        sel = page.query_selector("select")
        if sel:
            opts = [(o.get_attribute("value"), o.inner_text()) for o in sel.query_selector_all("option")]
            print("select options:", opts)
            if len(opts) > 1:
                sel.select_option(index=1)
        else:
            # 自定义下拉
            dd = page.get_by_text("Team or organization", exact=False)
            print("dropdown candidates:", len(dd.all()))
            page.get_by_text("Team or organization, required", exact=False).first.click()
            page.wait_for_timeout(1200)
            page.get_by_role("option").first.click()
        page.wait_for_timeout(800)
        # 勾选条款
        cb = page.query_selector("input[type=checkbox]")
        if cb:
            cb.check()
        page.wait_for_timeout(500)
        page.screenshot(path=OUT, full_page=True)
        print("--- before submit ---")
        print(page.inner_text("body")[-700:])
        page.get_by_role("button", name="Create app").first.click()
        page.wait_for_timeout(7000)
        print("--- after submit ---")
        print("url:", page.url)
        print(page.inner_text("body")[-1500:])
        page.screenshot(path=r"D:\新建文件夹\wx\out\figma_after_create.png", full_page=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
