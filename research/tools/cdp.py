#!/usr/bin/env python3
"""Minimal Chrome DevTools Protocol helper.

Usage:
  python tools/cdp.py list                     # list page targets
  python tools/cdp.py eval "<js>" [--url-sub <s>]   # evaluate JS in matching page, print result
  python tools/cdp.py nav "<url>"              # navigate matching page
  python tools/cdp.py shot out.png             # capture screenshot of page
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
import urllib.request

try:
    import websockets
except ImportError:  # pragma: no cover
    sys.exit("need `pip install websockets`")


def targets(port: int = 9222) -> list[dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as r:
        return json.loads(r.read().decode())


def pick_page(port: int = 9222, url_sub: str | None = None) -> dict:
    pages = [t for t in targets(port) if t.get("type") == "page"]
    if url_sub:
        pages = [p for p in pages if url_sub in p.get("url", "")]
    if not pages:
        sys.exit("no matching page target")
    return pages[0]


class Session:
    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self._id = 0

    async def __aenter__(self):
        self.ws = await websockets.connect(self.ws_url, max_size=64 * 1024 * 1024)
        return self

    async def __aexit__(self, *exc):
        await self.ws.close()

    async def send(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        mid = self._id
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

    async def eval(self, expr: str):
        res = await self.send(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True, "userGesture": True},
        )
        if "exceptionDetails" in res:
            return {"error": res["exceptionDetails"].get("text"), "detail": res["exceptionDetails"]}
        return res.get("result", {}).get("value")


async def _run(args) -> None:
    page = pick_page(args.port, args.url_sub)
    async with Session(page["webSocketDebuggerUrl"]) as s:
        if args.cmd == "eval":
            print(json.dumps(await s.eval(args.js), ensure_ascii=False, indent=2))
        elif args.cmd == "nav":
            await s.send("Page.enable")
            await s.send("Page.navigate", {"url": args.js})
            await asyncio.sleep(2.5)
            print(json.dumps(await s.eval("document.title"), ensure_ascii=False))
        elif args.cmd == "shot":
            await s.send("Page.enable")
            res = await s.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
            with open(args.js, "wb") as f:
                f.write(base64.b64decode(res["data"]))
            print(args.js)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "eval", "nav", "shot"])
    ap.add_argument("js", nargs="?", default="")
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--url-sub", default=None)
    args = ap.parse_args()
    if args.cmd == "list":
        for t in targets(args.port):
            print(f'{t.get("type"):8s} {t.get("url","")[:110]}')
        return
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
