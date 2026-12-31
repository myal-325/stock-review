"""把 out/pending/ 里没发出去的卡片补发掉。

微信（iLink）要求“先有一条入站消息”才允许 bot 主动发送，否则 sendmessage 返回
ret=-2 prepare failed。所以推送失败时卡片会落到 out/pending/，用户在微信里给 bot
随便发一条消息之后再跑 `python resend.py` 即可补发。

用法：
    python resend.py            # 补发全部
    python resend.py --date 2026-11-16
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PENDING = os.path.join(OUT, "pending")
SENT = os.path.join(PENDING, "sent")


OWNER = "o9cq804flAOZwfcMDJTugWJKz0ys@im.wechat"


def _state_path():
    """动态取当前活跃微信账号的 state.json（每次收到入站消息 mtime 会更新）。"""
    root = os.path.expanduser("~/.dsh/integrations/dsh-weixin/accounts")
    if not os.path.isdir(root):
        return None
    cands = [os.path.join(root, d, "state.json") for d in os.listdir(root) if d.startswith("wx_")]
    cands = [p for p in cands if os.path.exists(p)]
    return max(cands, key=os.path.getmtime) if cands else None


def token_seq():
    """当前入站消息的 token 序号；微信每次收到用户消息就会 +1。"""
    p = _state_path()
    if not p:
        return None
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d["contextTokens"]["users"][OWNER].get("seq")
    except Exception:
        return None


def flush(date=None) -> int:
    files = sorted(f for f in os.listdir(PENDING) if f.endswith(".txt") and not f.startswith("."))
    if date:
        files = [f for f in files if f.startswith(date)]
    failed = 0
    for name in files:
        path = os.path.join(PENDING, name)
        r = subprocess.run([sys.executable, "im_push.py", "--file", path], cwd=HERE)
        print(f"[resend] {name} exit={r.returncode}")
        if r.returncode == 0:
            os.makedirs(SENT, exist_ok=True)
            shutil.move(path, os.path.join(SENT, name))
            if len(name) == 14:  # YYYY-MM-DD.txt 才更新日卡标记
                with open(os.path.join(OUT, ".last_daily"), "w", encoding="utf-8") as f:
                    f.write(name[:-4])
        else:
            failed += 1
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--watch", type=int, default=0, help="最多等多少分钟直到微信收到新消息")
    args = ap.parse_args()

    if not os.path.isdir(PENDING):
        print("[resend] 队列为空")
        return 0
    files = sorted(f for f in os.listdir(PENDING) if f.endswith(".txt") and not f.startswith("."))
    if args.date:
        files = [f for f in files if f.startswith(args.date)]
    if not files:
        print("[resend] 队列为空")
        return 0

    os.makedirs(SENT, exist_ok=True)
    seq0 = token_seq()
    code = flush(args.date)
    if code == 0 or not args.watch:
        return code
    print(f"[resend] 发送被拒（多数是微信要求先有入站消息）；最多等 {args.watch} 分钟")
    deadline = time.time() + args.watch * 60
    while time.time() < deadline:
        time.sleep(20)
        seq = token_seq()
        if seq != seq0 and seq is not None:
            print(f"[resend] 收到新入站消息（seq {seq0} -> {seq}），重试")
            return flush(args.date)
    print("[resend] 等待超时，卡片仍在队列里")
    return 1


if __name__ == "__main__":
    sys.exit(main())
