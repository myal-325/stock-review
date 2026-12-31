#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""GitHub 动态监听：把未读通知（issue / PR / 评论 / 安全告警等）连同正文内容推到微信。

用法：
  python gh_watch.py            # 有新消息就推送（含正文摘录），没有就静默退出
  python gh_watch.py --dry      # 只打印不推送
  python gh_watch.py --force    # 忽略去重，把当前未读全部重推一次（调格式用）
  python gh_watch.py --init     # 把当前所有通知记为已读基线，不推送
  python gh_watch.py --quiet    # 给定时任务用，不打印

去重规则：通知 id + updated_at，同一 id 只有 updated_at 变化（新评论）才重推。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "data", "gh_watch_state.json")
LOG = os.path.join(HERE, "out", "gh_watch.log")
TMP = os.path.join(HERE, "out", "gh_watch_msg.txt")
TOKEN_FILE = os.path.join(os.path.expanduser("~"), ".gh_token_dsh")
API = "https://api.github.com"
CST = timezone(timedelta(hours=8))
KEEP_MAX = 800
BODY_LIMIT = 500
COMMENT_LIMIT = 400


def log(msg: str) -> None:
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now(CST):%Y-%m-%d %H:%M:%S}] {msg}\n")


def read_token() -> str:
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not tok and os.path.exists(TOKEN_FILE):
        tok = open(TOKEN_FILE, encoding="utf-8").read().strip()
    return tok or ""


def api_get(path: str, tok: str) -> tuple[int, object]:
    if path.startswith("http"):
        url = path
    else:
        url = API + path
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "dsh-gh-watch",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return 0, None


def html_url(u: str) -> str:
    if not u:
        return ""
    return u.replace("https://api.github.com/repos/", "https://github.com/").replace("/pulls/", "/pull/")


def clean_md(text: str, limit: int) -> str:
    """把 Markdown 压成适合微信阅读的纯文本。"""
    if not text:
        return ""
    s = text.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[图片]", s)          # 图片
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)            # 链接留文字
    s = re.sub(r"<[^>]{1,80}>", "", s)                        # 简单 HTML
    s = re.sub(r"^```.*$", "", s, flags=re.M)                 # 代码围栏
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.M)              # 标题符号
    s = re.sub(r"^\s*[-*+]\s+", "· ", s, flags=re.M)          # 列表
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)                  # 粗体
    s = re.sub(r"`([^`]+)`", r"\1", s)                        # 行内代码
    s = re.sub(r"\n{3,}", "\n\n", s)
    s = "\n".join(line for line in s.split("\n") if line.strip() or True).strip()
    if len(s) > limit:
        s = s[:limit].rstrip() + "…（截断）"
    return s


def split_url(u: str) -> tuple[str, str, str]:
    """把 subject.url 拆成 (repo, kind, id)。"""
    m = re.search(r"https://api\.github\.com/repos/([^/]+/[^/]+)/(\w+)/(.+)$", u or "")
    if not m:
        return "", "", ""
    return m.group(1), m.group(2), m.group(3)


def enrich(note: dict, tok: str) -> dict:
    """补正文：谁、状态、正文示例、最新一条评论。"""
    subj = note.get("subject") or {}
    repo, kind, ident = split_url(subj.get("url", ""))
    out = {"repo": repo or (note.get("repository") or {}).get("full_name", ""), "author": "", "state": "", "body": "", "comment": "", "comment_by": ""}
    if not repo:
        return out

    payload = None
    if kind == "issues":
        st, payload = api_get(f"/repos/{repo}/issues/{ident}", tok)
    elif kind in ("pulls", "pull"):
        st, payload = api_get(f"/repos/{repo}/pulls/{ident}", tok)
        if not (st == 200 and payload):
            st, payload = api_get(f"/repos/{repo}/issues/{ident}", tok)  # PR 也是 issue
    elif kind == "releases":
        st, payload = api_get(f"/repos/{repo}/releases/{ident}", tok)

    if payload:
        out["author"] = (payload.get("user") or {}).get("login", "")
        out["state"] = payload.get("state", "") or ("已发布" if payload.get("published_at") else "")
        out["body"] = clean_md(payload.get("body") or "", BODY_LIMIT)
        out["title"] = payload.get("title") or payload.get("name") or ""
        # 最新一条评论（PR 走 issues 评论接口）
        ncomments = payload.get("comments") or 0
        if ncomments and kind in ("issues", "pulls", "pull"):
            st, last = api_get(f"/repos/{repo}/issues/{ident}/comments?per_page=1&page={ncomments}", tok)
            if isinstance(last, list) and last:
                c = last[-1]
                out["comment_by"] = (c.get("user") or {}).get("login", "")
                out["comment"] = clean_md(c.get("body") or "", COMMENT_LIMIT)
    return out


def type_label(t: str, reason: str) -> str:
    m = {"Issue": "Issue", "PullRequest": "PR", "Release": "Release", "Discussion": "Discussion",
         "Commit": "Commit", "RepositoryVulnerabilityAlert": "安全告警", "CheckSuite": "CI"}
    r = {"author": "你提交的", "comment": "有人评论", "mention": "@ 了你", "team_mention": "@ 了团队",
         "review_requested": "请求你 review", "assign": "指派给你", "state_change": "状态变化",
         "subscribed": "你关注", "ci_activity": "CI 结果", "security_alert": "安全告警", "manual": "手动订阅"}
    return f"{m.get(t, t)} · {r.get(reason, reason)}"


def fetch_notifications(tok: str) -> list[dict] | None:
    st, data = api_get("/notifications?all=false&per_page=50", tok)
    if st == 200 and isinstance(data, list):
        return data
    log(f"拉取通知失败 status={st}")
    return None


def load_state() -> dict:
    if os.path.exists(STATE):
        try:
            return json.load(open(STATE, encoding="utf-8"))
        except Exception:
            pass
    return {"seen": {}, "last_poll": None}


def save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    seen = state.get("seen", {})
    if len(seen) > KEEP_MAX:
        state["seen"] = dict(sorted(seen.items(), key=lambda kv: kv[1])[-KEEP_MAX:])
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def fmt_time(iso: str) -> str:
    try:
        dt = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return dt.astimezone(CST).strftime("%m-%d %H:%M")
    except Exception:
        return (iso or "")[:16]


def build_text(items: list[dict], enriched: list[dict]) -> str:
    lines = [f"GitHub 新消息 {len(items)} 条", ""]
    for n, ex in zip(items, enriched):
        subj = n.get("subject") or {}
        title = ex.get("title") or subj.get("title") or "(无标题)"
        lines.append("────────")
        lines.append(f"{ex['repo']}")
        lines.append(title)
        meta = [type_label(subj.get("type", ""), n.get("reason", ""))]
        if ex.get("author"):
            meta.append("@" + ex["author"])
        if ex.get("state"):
            meta.append(ex["state"])
        meta.append(fmt_time(n.get("updated_at", "")))
        lines.append(" · ".join(m for m in meta if m))
        if ex.get("body"):
            lines.append("")
            lines.append(ex["body"])
        if ex.get("comment"):
            lines.append("")
            who = ("@" + ex["comment_by"] + "：") if ex.get("comment_by") else "最新评论："
            lines.append(who)
            lines.append(ex["comment"])
        url = html_url(subj.get("url", ""))
        if url:
            lines.append("")
            lines.append(url)
        lines.append("")
    lines.append("（在 GitHub 上读过后不再重复推送）")
    return "\n".join(lines).rstrip() + "\n"


def push(text: str) -> bool:
    os.makedirs(os.path.dirname(TMP), exist_ok=True)
    with open(TMP, "w", encoding="utf-8") as f:
        f.write(text)
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, "im_push.py"), "--file", TMP],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
    )
    ok = r.returncode == 0
    tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1:] or [""]
    log(f"推送 {'成功' if ok else '失败 rc=%s' % r.returncode} {tail[0][:160]}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true", help="忽略去重，重推当前全部未读")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    tok = read_token()
    if not tok:
        log("缺少 GitHub token")
        print("缺少 GitHub token", file=sys.stderr)
        return 2

    state = load_state()
    notes = fetch_notifications(tok)
    if notes is None:
        last_fail = state.get("last_fail", "")
        if not last_fail or (datetime.now(CST) - datetime.fromisoformat(last_fail)).total_seconds() > 3600:
            log("拉取通知持续失败（token 失效或网络问题）")
            state["last_fail"] = datetime.now(CST).isoformat(timespec="seconds")
            save_state(state)
        return 1
    state.pop("last_fail", None)

    seen: dict[str, str] = state.get("seen", {})
    if args.force:
        new = list(notes)
    else:
        new = [n for n in notes if seen.get(n.get("id")) != n.get("updated_at")]

    if args.init:
        for n in notes:
            seen[n["id"]] = n["updated_at"]
        state["seen"] = seen
        state["last_poll"] = datetime.now(CST).isoformat(timespec="seconds")
        save_state(state)
        print(f"已记录 {len(notes)} 条为基线")
        return 0

    state["last_poll"] = datetime.now(CST).isoformat(timespec="seconds")
    if not new:
        save_state(state)
        if not args.quiet:
            print("没有新消息")
        return 0

    enriched = [enrich(n, tok) for n in new]
    text = build_text(new, enriched)
    if args.dry:
        print(text)
        return 0
    if push(text):
        for n in new:
            seen[n["id"]] = n["updated_at"]
        state["seen"] = seen
    save_state(state)
    if not args.quiet:
        print(f"已推送 {len(new)} 条（{len(text)} 字）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
