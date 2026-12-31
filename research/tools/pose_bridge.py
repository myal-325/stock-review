#!/usr/bin/env python3
"""pose-studio <-> 火山方舟(Ark) 图片接口桥。

背景：
  pose-studio 插件走的是 OpenAI 图像协议，图生图时 POST 到 `<base>/images/edits`
  且用 multipart/form-data 上传 image[] 文件；而方舟只有
  `/api/v3/images/generations`，参数是 JSON 里的 `image: [dataURL, ...]`。
  于是带参考图的项目必然 404。

做法：
  本地起一个极小的 OpenAI 兼容壳（默认 127.0.0.1:8765）：
    GET  /v1/models            -> 返回一个模型列表（含接入点 ID）
    POST /v1/images/generations-> JSON 直转方舟
    POST /v1/images/edits      -> multipart 里的 image[] 转 dataURL，再按方舟 JSON 提交
  上游地址和 key 从 pose-studio 的配置文件读，也可用环境变量覆盖。

用法：
  python tools/pose_bridge.py            # 前台
  pythonw tools/pose_bridge.py           # 无窗口（开机自启用这个）
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sys
import traceback
import urllib.error
import urllib.request
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# pythonw 下 sys.stdout/stderr 为 None，任何 print 都会崩；统一兜到 devnull
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")


HOST = os.environ.get("POSE_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("POSE_BRIDGE_PORT", "8765"))
CONFIG = Path(os.environ.get("POSE_STUDIO_CONFIG",
                            str(Path.home() / ".dsh" / "pose-studio" / "openai.json")))
LOG = Path(os.environ.get("POSE_BRIDGE_LOG",
                          str(Path(os.environ.get("DSH_HOME", Path.home() / ".dsh")) / "pose-studio" / "bridge.log")))
MAX_BODY = 64 * 1024 * 1024


def log(msg: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(msg.rstrip() + "\n")
    except Exception:
        pass


def settings() -> tuple[str, str, str]:
    """返回 (ark_base, key, model)。配置文件坏了就用环境变量兜底。"""
    base = os.environ.get("ARK_BASE", "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
    key = os.environ.get("ARK_API_KEY", "")
    model = os.environ.get("ARK_MODEL", "ep-20261121183753-ppzvh")
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        key = key or str(cfg.get("key") or "")
        model = str(cfg.get("model") or model)
        upstream = str(cfg.get("upstreamBaseUrl") or "")
        if upstream:
            base = upstream.rstrip("/")
    except Exception:
        pass
    return base, key, model


def ark_post(payload: dict, timeout: int = 300) -> tuple[int, bytes, str]:
    base, key, _ = settings()
    url = base + "/images/generations"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(), ""
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), url
    except Exception as exc:  # 网络层
        return 502, json.dumps({"error": {"message": f"{type(exc).__name__}: {exc}"}}).encode(), url


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], list[tuple[str, bytes, str]]]:
    """返回 (普通字段, [(文件名, 字节, mime)])"""
    raw = b"Content-Type: " + content_type.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    msg = BytesParser(policy=email_policy).parsebytes(raw)
    fields: dict[str, str] = {}
    files: list[tuple[str, bytes, str]] = []
    if not msg.is_multipart():
        return fields, files
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if filename:
            files.append((filename, data, part.get_content_type()))
        elif name:
            fields[name] = data.decode("utf-8", "replace")
    return fields, files


def build_body(fields: dict[str, str], files: list[tuple[str, bytes, str]], model: str) -> dict:
    _, _, default_model = settings()
    body: dict = {"model": fields.get("model") or model or default_model}
    prompt = (fields.get("prompt") or "").strip()
    if prompt:
        body["prompt"] = prompt
    size = (fields.get("size") or "").strip()
    if re.fullmatch(r"\d{3,4}x\d{3,4}", size):
        body["size"] = size
    body["response_format"] = "b64_json"
    body["watermark"] = False
    # n 只支持 1；质量/风格等 OpenAI 专有字段不转发
    if files:
        urls = []
        for filename, data, mime in files:
            mime = mime or mimetypes.guess_type(filename)[0] or "image/png"
            import base64
            urls.append(f"data:{mime};base64," + base64.b64encode(data).decode())
        body["image"] = urls if len(urls) > 1 else urls[0]
    return body


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "pose-bridge/1.0"

    def _send(self, code: int, payload: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            _, _, model = settings()
            body = {"object": "list", "data": [{"id": model, "object": "model", "type": "image"}]}
            self._send(200, json.dumps(body).encode())
            return
        if self.path in ("/", "/healthz"):
            self._send(200, json.dumps({"ok": True, "settings": settings()[0]}).encode())
            return
        self._send(404, b'{"error":{"message":"not found"}}')

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = int(self.headers.get("content-length") or 0)
            if length <= 0 or length > MAX_BODY:
                self._send(400, b'{"error":{"message":"bad length"}}')
                return
            body = self.rfile.read(length)
            ctype = self.headers.get("content-type") or ""
            _, _, model = settings()
            if "multipart/form-data" in ctype:
                fields, files = parse_multipart(ctype, body)
                payload = build_body(fields, files, model)
                tag = f"edits(multipart) images={len(files)}"
            else:
                payload = json.loads(body or b"{}")
                payload.pop("quality", None)
                payload.pop("n", None)
                payload.pop("style", None)
                payload.setdefault("response_format", "b64_json")
                tag = "generations(json)"
            status, data, url = ark_post(payload)
            log(f"{status} {tag} model={payload.get('model')} size={payload.get('size')} url={url}")
            self._send(status, data)
        except Exception as exc:  # noqa: BLE001
            log("EXC " + "".join(traceback.format_exception_only(type(exc), exc)).strip())
            self._send(500, json.dumps({"error": {"message": f"{type(exc).__name__}: {exc}"}}).encode())

    def log_message(self, fmt: str, *args) -> None:  # 静音默认日志
        return


def main() -> int:
    _, key, model = settings()
    if not key:
        print("缺少方舟 API key：请在 pose-studio 设置里保存，或设 ARK_API_KEY", file=sys.stderr)
        return 2
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"pose-bridge listening on http://{HOST}:{PORT}/v1  model={model}  log={LOG}")
    log(f"start {HOST}:{PORT} model={model}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
