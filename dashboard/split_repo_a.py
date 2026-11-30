"""把 myal-325/stock-dashboard 拆成两个项目：

  A. myal-325/stock-review   复盘（内核 + 复盘网页 + 旧静态站 site/）
  B. myal-325/stock-dashboard 只留个人网页（首页/文章/项目/设置/头像），描述改为「个人网页」

只走 GitHub API（本机到 github.com 的 git 端口被墙，api.github.com 可通）。
服务器不动。
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

TOK = pathlib.Path(os.path.expanduser("~/.gh_token_dsh")).read_text().strip()
OWNER = "myal-325"
SRC = "stock-dashboard"
NEW = "stock-review"
LOCAL = pathlib.Path(r"D:\code\dashboard")

PERSONAL = [
    "index.html", "index-a.html", "home.html", "home.css", "home-a.css",
    "home.js", "welcome.css", "about.html", "settings.html",
]
PERSONAL_DIRS = ["icons/", "assets/home/", "fonts/"]


def api(method: str, path: str, body=None, raw: bool = False):
    url = "https://api.github.com" + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + TOK,
        "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
        "User-Agent": "dsh-split",
        "Content-Type": "application/json",
    })
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                b = r.read()
                return b if raw else (json.loads(b.decode()) if b else {})
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt < 3:
                time.sleep(4 * (attempt + 1))
                continue
            raise
        except Exception:
            if attempt < 3:
                time.sleep(3)
                continue
            raise


def blob(content: bytes) -> str:
    return api("POST", f"/repos/{OWNER}/{NEW}/git/blobs",
               {"content": base64.b64encode(content).decode(), "encoding": "base64"})["sha"]


def local_bytes(rel: str) -> bytes:
    return (LOCAL / rel).read_bytes()


def is_personal_fe(rel_in_frontend: str) -> bool:
    if rel_in_frontend in PERSONAL:
        return True
    return any(rel_in_frontend.startswith(d) for d in PERSONAL_DIRS)


def build_review_files() -> dict[str, bytes]:
    """复盘项目：本地 dashboard 的非个人页文件 + 仓库里的 site/ 与根文件。"""
    files: dict[str, bytes] = {}
    # 本地 dashboard/*
    for p in LOCAL.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(LOCAL).as_posix()
        if rel.startswith("out/") or rel.startswith("explore/") or rel.startswith(".git/"):
            continue
        if rel.startswith("frontend/"):
            sub = rel[len("frontend/"):]
            if is_personal_fe(sub):
                continue
            files["dashboard/" + rel] = p.read_bytes()
        else:
            files["dashboard/" + rel] = p.read_bytes()
    print(f"[本地] dashboard 复盘文件 {len(files)} 个", flush=True)

    # 仓库里的 site/ + 根 README/.gitignore
    tree = api("GET", f"/repos/{OWNER}/{SRC}/git/trees/main?recursive=1")
    extra = [t for t in tree["tree"] if t["type"] == "blob"
             and (t["path"].startswith("site/") or t["path"] in (".gitignore",))]
    print(f"[远端] site/ 与根文件 {len(extra)} 个", flush=True)

    def fetch(t):
        return t["path"], api("GET", f"/repos/{OWNER}/{SRC}/contents/{t['path']}?ref=main", raw=True)

    with ThreadPoolExecutor(4) as ex:
        for path, data in ex.map(fetch, extra):
            files[path] = data
    print(f"[合并] 复盘项目共 {len(files)} 个文件", flush=True)
    return files


def create_review_repo():
    try:
        api("GET", f"/repos/{OWNER}/{NEW}")
        print(f"[repo] {NEW} 已存在", flush=True)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        api("POST", "/user/repos", {
            "name": NEW,
            "description": "A 股复盘看板（内核 + 复盘网页）：Java 后端 + Python 取数 + 前端，每日自动更新",
            "private": False,
            "has_issues": False,
            "has_wiki": False,
        })
        print(f"[repo] 已创建 {OWNER}/{NEW}", flush=True)


def ensure_init():
    """空仓库不能建 blob（409 Git Repository is empty），先放一个 README 建立首个提交。"""
    try:
        api("GET", f"/repos/{OWNER}/{NEW}/contents/README.md")
        print("[init] README 已存在", flush=True)
        return
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    api("PUT", f"/repos/{OWNER}/{NEW}/contents/README.md", {
        "message": "init",
        "content": base64.b64encode("初始化".encode()).decode(),
    })
    print("[init] 已建立首个提交", flush=True)


def upload(files: dict[str, bytes]):
    def one(item):
        path, data = item
        return path, blob(data)

    entries = []
    with ThreadPoolExecutor(4) as ex:
        for i, (path, sha) in enumerate(ex.map(one, files.items()), 1):
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": sha})
            if i % 50 == 0:
                print(f"  blob {i}/{len(files)}", flush=True)
    head = api("GET", f"/repos/{OWNER}/{NEW}/git/refs/heads/main")["object"]["sha"]
    base_tree = api("GET", f"/repos/{OWNER}/{NEW}/git/commits/{head}")["tree"]["sha"]
    tree = api("POST", f"/repos/{OWNER}/{NEW}/git/trees",
               {"base_tree": base_tree, "tree": entries})
    msg = "拆分：复盘网页与内核独立成库（来自 stock-dashboard）"
    commit = api("POST", f"/repos/{OWNER}/{NEW}/git/commits",
                 {"message": msg, "tree": tree["sha"], "parents": [head]})
    try:
        api("POST", f"/repos/{OWNER}/{NEW}/git/refs",
            {"ref": "refs/heads/main", "sha": commit["sha"]})
    except urllib.error.HTTPError:
        api("PATCH", f"/repos/{OWNER}/{NEW}/git/refs/heads/main", {"sha": commit["sha"], "force": True})
    print(f"[上传] {NEW} 提交 {commit['sha'][:10]}，文件 {len(entries)} 个", flush=True)


if __name__ == "__main__":
    print("== 构建复盘项目 ==", flush=True)
    files = build_review_files()
    create_review_repo()
    ensure_init()
    upload(files)
    print("== 复盘项目完成 ==", flush=True)
