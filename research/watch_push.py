"""后台守望：等主人（用户）在微信里说一句话，就把 out/pending/ 里积压的卡补发掉。

背景：iLink 只允许 bot 在“最近收到过用户消息”之后主动发消息，否则 sendmessage 返回
ret=-2 prepare failed。所以 15:30 的日卡在没有入站消息时只能先入队，等用户开口。

用法（推理进程里用 run_in_background 起，不阻塞当前轮）：
    python watch_push.py --hours 6          # 最多守望 6 小时
    python watch_push.py --hours 1 --interval 20

逻辑：每 interval 秒读一次 weixin state.json 的 contextTokens.users.<owner>.seq，
序号一变（= 收到新消息）就调用 resend.flush() 补发；队列空了就退出。
"""

import argparse
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import resend  # noqa: E402  (复用 token_seq / flush)


def pending_count() -> int:
    if not os.path.isdir(resend.PENDING):
        return 0
    return len([
        f for f in os.listdir(resend.PENDING)
        if f.endswith(".txt") and not f.startswith(".")
    ])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=6.0)
    ap.add_argument("--interval", type=int, default=30)
    args = ap.parse_args()

    if pending_count() == 0:
        print("[watch] 队列为空，不用守望")
        return 0

    base = resend.token_seq()
    print(f"[watch] 队列 {pending_count()} 份，基线 seq={base}，最多守望 {args.hours}h")
    deadline = time.time() + args.hours * 3600
    while time.time() < deadline:
        time.sleep(args.interval)
        seq = resend.token_seq()
        if seq is not None and seq != base:
            print(f"[watch] 收到新入站消息 seq {base} -> {seq}，开始补发", flush=True)
            base = seq
            code = resend.flush()
            if pending_count() == 0:
                print("[watch] 队列已清空，退出")
                return 0
            print(f"[watch] 仍失败（exit={code}），继续等")
        if pending_count() == 0:
            print("[watch] 队列已空，退出")
            return 0
    print("[watch] 守望超时，卡片仍在 out/pending/")
    return 1


if __name__ == "__main__":
    sys.exit(main())
