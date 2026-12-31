"""微信直连推送（ilink bot API），用于定时复盘任务。

用法：
  python im_push.py --probe
  python im_push.py --text "hello"
  python im_push.py --file out/weekly_digest.txt

退出码：0 成功 / 1 发送失败 / 2 参数错 / 3 没有 context_token
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = "https://ilinkai.weixin.qq.com"
OWNER = "o9cq804flAOZwfcMDJTugWJKz0ys@im.wechat"


def _account_dir() -> Path:
    """取最近活跃、且存在 state.json 的微信账号目录。"""
    root = Path.home() / ".dsh" / "integrations" / "dsh-weixin" / "accounts"
    cands = [d for d in root.glob("wx_*") if (d / "state.json").exists()] if root.exists() else []
    if not cands:
        raise SystemExit(f"no weixin account with state.json under {root}")
    return max(cands, key=lambda d: (d / "state.json").stat().st_mtime)


def _token(account: Path) -> str:
    """账号 token：优先环境变量，其次 ~/.dsh/.credentials.yaml。"""
    key = "DSH_WEIXIN_BOT_TOKEN_" + account.name.split("_", 1)[1].upper()
    val = os.environ.get(key)
    if val:
        return val.strip()
    cred = Path.home() / ".dsh" / ".credentials.yaml"
    if cred.exists():
        for line in cred.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith(key + ":"):
                return line.split(":", 1)[1].strip().strip("\"'")
    raise SystemExit(f"token for {account.name} not found ({key})")


ACCOUNT = _account_dir()
STATE = ACCOUNT / "state.json"
TOKEN = _token(ACCOUNT)
BI = {"channel_version": "2.4.6", "bot_agent": "DeepSeekHarness/1.1.0"}
SEG = 1700


def headers() -> dict:
    uin = base64.b64encode(str(random.getrandbits(32)).encode()).decode()
    return {
        "iLink-App-Id": "bot",
        "iLink-App-ClientVersion": str(2 << 16 | 1024 | 6),
        "content-type": "application/json",
        "AuthorizationType": "ilink_bot_token",
        "X-WECHAT-UIN": uin,
        "Authorization": f"Bearer {TOKEN}",
    }


def post(endpoint: str, body: dict, timeout: int = 40) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(BASE + "/" + endpoint, data=data, headers=headers(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw, status = resp.read().decode("utf-8", "replace"), resp.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read().decode("utf-8", "replace"), exc.code
    except Exception as exc:                     # 网络层失败
        return {"_http": 0, "_err": f"{type(exc).__name__}: {exc}"}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = {"_raw": raw}
    payload["_http"] = status
    return payload


def token_from_state():
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    users = (data.get("contextTokens") or {}).get("users") or {}
    entry = users.get(OWNER)
    return entry.get("token") if isinstance(entry, dict) else None


def token_from_updates(rounds: int = 2):
    buf = ""
    try:
        buf = json.loads(STATE.read_text(encoding="utf-8")).get("getUpdatesBuf") or ""
    except (OSError, json.JSONDecodeError):
        pass
    for attempt in range(1, rounds + 1):
        payload = post("ilink/bot/getupdates", {"get_updates_buf": buf, "base_info": BI}, timeout=40)
        msgs = payload.get("msgs") or []
        print(f"[getupdates #{attempt}] http={payload['_http']} msgs={len(msgs)}")
        for msg in msgs:
            if isinstance(msg, dict) and msg.get("context_token"):
                return str(msg["context_token"])
        nb = payload.get("get_updates_buf")
        if isinstance(nb, str) and nb:
            buf = nb
    return None


def send_text(text: str, context_token) -> bool:
    msg = {
        "from_user_id": "", "to_user_id": OWNER,
        "client_id": f"dsh-weixin-{uuid.uuid4().hex[:32]}",
        "message_type": 2, "message_state": 2,
        "item_list": [{"type": 1, "text_item": {"text": text}}],
    }
    if context_token:
        msg["context_token"] = context_token
    payload = post("ilink/bot/sendmessage", {"msg": msg, "base_info": BI}, timeout=30)
    rejected = [k for k in ("ret", "errcode") if payload.get(k) not in (None, 0, "0")]
    ok = payload.get("_http") == 200 and not rejected
    mid = payload.get("msg_id") or payload.get("message_id") or (payload.get("msg") or {}).get("msg_id")
    print(f"[sendmessage] http={payload['_http']} rejected={rejected or 'no'} msg_id={mid or '-'} "
          f"resp={json.dumps({k: v for k, v in payload.items() if k != '_http'}, ensure_ascii=False)[:200]}")
    return ok


def split_text(text: str, limit: int):
    chunks, cur, size = [], [], 0
    for line in text.splitlines():
        line = line.rstrip() + "\n"
        if size + len(line) > limit and cur:
            chunks.append("".join(cur).strip("\n"))
            cur, size = [], 0
        while len(line) > limit:
            chunks.append(line[:limit])
            line = line[limit:]
        cur.append(line)
        size += len(line)
    if cur:
        chunks.append("".join(cur).strip("\n"))
    return [c for c in chunks if c.strip()]


def resolve_token():
    return token_from_state() or token_from_updates()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--text")
    ap.add_argument("--file")
    ap.add_argument("--context-token")
    args = ap.parse_args()

    token = args.context_token or resolve_token()
    print(f"context token: {'found' if token else 'MISSING'}")
    if args.probe:
        return 0 if token else 3
    if not args.text and not args.file:
        print("need --probe/--text/--file")
        return 2
    if not token:
        print("no context token: 用户需要先给 bot 发一条消息")
        return 3
    if args.text:
        return 0 if send_text(args.text, token) else 1

    text = Path(args.file).read_text(encoding="utf-8")
    chunks = split_text(text, SEG)
    print(f"{len(text)} chars -> {len(chunks)} segment(s)")
    for i, chunk in enumerate(chunks, 1):
        body = (f"（{i}/{len(chunks)}）\n" if len(chunks) > 1 else "") + chunk
        if not send_text(body, token):
            print(f"segment {i} failed")
            return 1
    print(f"RESULT: sent {len(chunks)} segment(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
