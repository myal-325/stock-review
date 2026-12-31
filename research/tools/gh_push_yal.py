"""用 GitHub Git Data API 直接推提交（本机 github.com:443 被墙，只有 api.github.com 通）。

用法：在目标仓库根目录运行 python tools/gh_push_yal.py [owner/repo]
会读取当前 git HEAD 的文件树之外的所有改动文件？——不，它推送白名单：
  index.html + assets/**（字体分片）
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

TOKEN = open(r"C:\Users\EDY\.gh_token_dsh").read().strip()
REPO_SLUG = sys.argv[1] if len(sys.argv) > 1 else "myal-325/dsh-yal"
MESSAGE = sys.argv[2] if len(sys.argv) > 2 else MESSAGE
OWNER, REPO = REPO_SLUG.split("/")
API = "https://api.github.com"
BRANCH = "main"
MESSAGE = (
    "feat: 全站字体换成 JetBrains Maple Mono（自托管 woff2 分片）\n\n"
    "- assets/fonts/jbmm/：cn-font-split 切片的 183 个 woff2（按 unicode-range 按需加载）\n"
    "- jbmm.css 自带 font-display:swap，OFL.txt 随字体附上\n"
    "- index.html：引入字体样式，body 字体栈首选 JetBrains Maple Mono，其余系统字体兜底"
)


def req(method, path, data=None, tries=4):
    body = json.dumps(data).encode() if data is not None else None
    for i in range(tries):
        r = urllib.request.Request(API + path, data=body, method=method)
        r.add_header("Authorization", "Bearer " + TOKEN)
        r.add_header("Accept", "application/vnd.github+json")
        r.add_header("User-Agent", "dsh-agent")
        if body:
            r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r, timeout=120) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:300]
            if e.code in (502, 503, 504) and i < tries - 1:
                time.sleep(2 * (i + 1))
                continue
            raise SystemExit(f"HTTP {e.code} {method} {path}: {msg}")
        except Exception as e:  # noqa: BLE001
            if i < tries - 1:
                time.sleep(2 * (i + 1))
                continue
            raise SystemExit(f"ERR {method} {path}: {e}")


def main():
    ref = req("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/{BRANCH}")
    parent = ref["object"]["sha"]
    print("remote head", parent, flush=True)

    files = [f for f in ("index.html", "README.md") if os.path.exists(f)]
    for top in ("assets", "data"):
        for root, _, names in os.walk(top):
            for n in names:
                files.append(os.path.join(root, n).replace("\\", "/"))
    print("files", len(files), flush=True)

    entries = []
    for i, f in enumerate(files, 1):
        raw = open(f, "rb").read()
        blob = req(
            "POST",
            f"/repos/{OWNER}/{REPO}/git/blobs",
            {"content": base64.b64encode(raw).decode(), "encoding": "base64"},
        )
        entries.append({"path": f, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        if i % 25 == 0:
            print("  blobs", i, flush=True)

    base_tree = req("GET", f"/repos/{OWNER}/{REPO}/git/commits/{parent}")["tree"]["sha"]
    tree = req(
        "POST",
        f"/repos/{OWNER}/{REPO}/git/trees",
        {"base_tree": base_tree, "tree": entries},
    )
    commit = req(
        "POST",
        f"/repos/{OWNER}/{REPO}/git/commits",
        {"message": MESSAGE, "tree": tree["sha"], "parents": [parent]},
    )
    req("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/{BRANCH}", {"sha": commit["sha"]})
    print("PUSHED", commit["sha"], commit["html_url"], flush=True)


if __name__ == "__main__":
    main()
