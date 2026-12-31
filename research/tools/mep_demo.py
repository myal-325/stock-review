# -*- coding: utf-8 -*-
"""MEP 1.0 端到端试验：自建最小宿主 + 助手，跑一遍「读状态→写请求→回执→渲染核对」。

宿主部分严格按 SPEC.md 的最小要求实现：协作目录、单据口令、心跳、revision 校验、整单原子、回执。
助手部分只按协作目录里的 README/mep.json/docs 行事，不读宿主源码。

用法：
  python tools/mep_demo.py build      # 造素材与协作目录
  python tools/mep_demo.py host       # 起宿主，处理一单请求后退出
  python tools/mep_demo.py ask        # 助手：读状态→提交 cut+move→读回执
  python tools/mep_demo.py render     # 按时间线渲染 mp4
"""
import json, os, sys, time, shutil, subprocess, hashlib, secrets, glob

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FF = os.path.expanduser(r"~\.dsh\tools\ffmpeg\bin\ffmpeg.exe")
FFPROBE = os.path.expanduser(r"~\.dsh\tools\ffmpeg\bin\ffprobe.exe")
ROOT = os.path.join(HERE, "out", "mep_demo")
C = os.path.join(ROOT, "collab")          # 协作目录
MEDIA = os.path.join(ROOT, "media")       # 素材库（宿主维护，不在协作目录内）
KEY = "9f2c4b71a0d8e365"                  # 本单口令：现实中由用户在软件里复制得到，不落盘


def sh(*args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        print("CMD FAIL:", " ".join(args)[:200], r.stderr.decode("utf-8", "replace")[:300])
    return r


def dur(p):
    r = sh(FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p)
    try:
        return float(r.stdout.decode().strip())
    except Exception:
        return 0.0


def write_json(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def rev():
    return secrets.token_hex(8)


# ---------------------------------------------------------------- build
def build():
    if os.path.isdir(ROOT):
        shutil.rmtree(ROOT)
    for d in ["requests", "results", "docs", "inbox", "looks", "search", "project-files"]:
        os.makedirs(os.path.join(C, d), exist_ok=True)
    os.makedirs(MEDIA, exist_ok=True)

    # 三张测试素材：纯色 + 大字，方便肉眼看切开的位置
    specs = [("a", "0x1e3a8a", "A 蓝色 4s", "4"), ("b", "0xb45309", "B 橙色 3s", "3"), ("c", "0x15803d", "C 绿色 2s", "2")]
    for name, color, text, secs in specs:
        out = os.path.join(MEDIA, f"{name}.mp4")
        sh(FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d={secs}",
           "-vf", f"drawtext=text='{text}':fontcolor=white:fontsize=48:x=(w-tw)/2:y=(h-th)/2",
           "-r", "25", "-pix_fmt", "yuv420p", out)
        print("[media]", os.path.basename(out), round(dur(out), 2), "s")

    clips = []
    t = 0.0
    for name in ("a", "b"):
        d = dur(os.path.join(MEDIA, f"{name}.mp4"))
        clips.append({"id": f"c-{name}", "src": f"media/{name}.mp4", "in": 0.0, "out": round(d, 3),
                      "start": round(t, 3), "track": "V1"})
        t += d

    write_json(os.path.join(C, "mep.json"), {
        "mep": 1, "host": "mep-demo", "version": "1.0",
        "domain": "video", "order": "single",
        "limits": {"requestMaxBytes": 2097152, "opsMax": 100},
        "ops": ["cut", "trim", "move"],
        "requests": ["ops", "look"],
        "paid": {"kinds": []},
        "docs": {"timeline": "docs/timeline.md"},
    })
    with open(os.path.join(C, "README.md"), "w", encoding="utf-8") as f:
        f.write("""# MEP 协作目录（试验用最小宿主）

先读 `status.json` 确认在线（`alive` 20 秒内、`state` 为 `open`），再读 `project.json` 拿 `revision`。
改时间线：写 `requests/<id>.json`，信封 `{mep:1,key,who,base,ops:[...]}`，等 `results/<id>.json`。
支持的编辑项见 `mep.json.ops`，字段说明见 `docs/timeline.md`。不要改除 `requests/`、`inbox/` 之外的任何文件。
""")
    with open(os.path.join(C, "docs", "timeline.md"), "w", encoding="utf-8") as f:
        f.write("""# 时间线编辑项（本宿主）

时间单位一律为秒。片段模型：`{id, src, in, out, start}`，`in/out` 是素材内范围，`start` 是成片位置。

- `cut`：`{op:"cut", clip:"c-a", at:2.0}` 在成片 2.0 秒处切开该片段，返回新片段 id。
- `trim`：`{op:"trim", clip:"c-a", in:0.5, out:3.0}` 改素材范围，自动把后面的片段前移补齐空档。
- `move`：`{op:"move", clip:"c-a", to:{"index":1}}` 把该片段移到第 1 位（0 起），其余顺延。

冲突（同轨重叠、找不到片段、参数越界）整单拒绝，`error.message` 写明是第几项。
""")
    write_json(os.path.join(C, "project.json"), {"revision": rev(), "duration": round(t, 3), "clips": clips})
    write_json(os.path.join(C, "status.json"), {
        "mep": 1, "alive": int(time.time() * 1000), "state": "open", "order": "o-demo0001",
        "expiresAt": int(time.time() * 1000) + 86400000,
        "revision": json.load(open(os.path.join(C, "project.json"), encoding="utf-8"))["revision"],
    })
    print("[build] 协作目录:", C)
    print("[build] clips:", [(c["id"], c["start"], c["out"]) for c in clips])


# ---------------------------------------------------------------- host
def heartbeat(state="open", working=None):
    p = os.path.join(C, "status.json")
    try:
        s = json.load(open(p, encoding="utf-8"))
    except Exception:
        s = {}
    s.update({"mep": 1, "alive": int(time.time() * 1000), "state": state})
    if state == "open":
        s["expiresAt"] = int(time.time() * 1000) + 86400000
    if working is not None:
        s["working"] = working
    write_json(p, s)


def apply_ops(proj, ops):
    clips = [dict(c) for c in proj["clips"]]
    created, removed = [], []

    def find(cid):
        for i, c in enumerate(clips):
            if c["id"] == cid:
                return i, c
        raise ValueError(f"片段不存在: {cid}")

    def reflow():
        t = 0.0
        for c in clips:
            c["start"] = round(t, 3)
            t += (c["out"] - c["in"])

    for n, op in enumerate(ops, 1):
        kind = op.get("op")
        try:
            if kind == "cut":
                i, c = find(op["clip"])
                at = float(op["at"])
                off = at - c["start"]
                if off <= 0.05 or off >= (c["out"] - c["in"]) - 0.05:
                    raise ValueError(f"切开点 {at}s 落在片段边界上")
                left = dict(c); left["out"] = round(c["in"] + off, 3)
                right = dict(c); right["id"] = "c-" + secrets.token_hex(3)
                right["in"] = left["out"]
                clips[i] = left
                clips.insert(i + 1, right)
                created.append(right["id"])
            elif kind == "trim":
                i, c = find(op["clip"])
                ci, co = float(op.get("in", c["in"])), float(op.get("out", c["out"]))
                if not (0 <= ci < co):
                    raise ValueError("trim 范围非法")
                c["in"], c["out"] = round(ci, 3), round(co, 3)
            elif kind == "move":
                i, c = find(op["clip"])
                tgt = int(op["to"]["index"])
                if not (0 <= tgt < len(clips)):
                    raise ValueError("move 目标下标越界")
                clips.pop(i)
                clips.insert(tgt, c)
            else:
                raise ValueError(f"不认识的编辑项: {kind}")
        except Exception as e:
            return False, f"第 {n} 项 {kind}：{e}", proj, [], []
        reflow()
    proj["clips"] = clips
    proj["duration"] = round(sum(c["out"] - c["in"] for c in clips), 3)
    proj["revision"] = rev()
    return True, "", proj, created, removed


def host():
    print("[host] 监听 requests/ …")
    for _ in range(40):  # 最多等 20 秒
        items = sorted(glob.glob(os.path.join(C, "requests", "*.json")))
        if items:
            break
        heartbeat("open")
        time.sleep(0.5)
    else:
        print("[host] 没等到请求")
        return 1

    proj = json.load(open(os.path.join(C, "project.json"), encoding="utf-8"))
    for path in items:
        rid = os.path.splitext(os.path.basename(path))[0]
        res = os.path.join(C, "results", rid + ".json")
        if os.path.exists(res):
            continue
        try:
            req = json.load(open(path, encoding="utf-8"))
        except Exception as e:
            write_json(res, {"mep": 1, "id": rid, "ok": False, "at": int(time.time() * 1000),
                             "error": {"code": "bad_request", "message": f"JSON 解析失败: {e}"}})
            continue

        heartbeat("open", {"id": rid, "text": "正在校验", "at": int(time.time() * 1000)})
        if req.get("key") != KEY:
            write_json(res, {"mep": 1, "id": rid, "ok": False, "at": int(time.time() * 1000),
                             "error": {"code": "unauthorized", "message": "口令不对，请重新复制命令"}})
            continue
        if req.get("base") != proj["revision"]:
            write_json(res, {"mep": 1, "id": rid, "ok": False, "at": int(time.time() * 1000),
                             "error": {"code": "revision_changed", "message": "工程已被改动，请重读 project.json"}})
            continue

        if "ops" in req:
            ok, msg, newp, created, removed = apply_ops(proj, req["ops"])
            if not ok:
                write_json(res, {"mep": 1, "id": rid, "ok": False, "at": int(time.time() * 1000),
                                 "error": {"code": "conflict", "message": msg}})
                continue
            proj = newp
            write_json(os.path.join(C, "project.json"), proj)
            write_json(res, {"mep": 1, "id": rid, "ok": True, "at": int(time.time() * 1000),
                             "revision": proj["revision"], "duration": proj["duration"],
                             "clips": [{"id": c["id"], "start": c["start"], "dur": round(c["out"] - c["in"], 3)} for c in proj["clips"]],
                             "changes": {"created": created, "removed": removed}})
            print("[host] 处理完成:", rid, "新 revision", proj["revision"])
        elif "look" in req:
            t = float(req["look"]["times"][0])
            outp = os.path.join(C, "looks", f"look-{rid}.png")
            sh(FF, "-y", "-loglevel", "error", "-ss", f"{t}", "-i", render_path(), "-frames:v", "1", outp)
            write_json(res, {"mep": 1, "id": rid, "ok": True, "at": int(time.time() * 1000),
                             "revision": proj["revision"], "looks": [os.path.basename(outp)]})
        else:
            write_json(res, {"mep": 1, "id": rid, "ok": False, "at": int(time.time() * 1000),
                             "error": {"code": "bad_request", "message": "未知请求种类"}})
    heartbeat("open")
    return 0


# ---------------------------------------------------------------- assistant
def ask():
    st = json.load(open(os.path.join(C, "status.json"), encoding="utf-8"))
    age = (time.time() * 1000 - st["alive"]) / 1000
    print(f"[助手] status: state={st['state']} 心跳 {age:.1f}s 前")
    assert st["state"] == "open" and age < 20, "宿主不在线"
    proj = json.load(open(os.path.join(C, "project.json"), encoding="utf-8"))
    print(f"[助手] 读到 revision={proj['revision']} 时长={proj['duration']}s 片段={[c['id'] for c in proj['clips']]}")

    rid = "r-" + secrets.token_hex(3)
    req = {"mep": 1, "key": KEY, "who": "DeepSeek", "base": proj["revision"],
           "ops": [{"op": "cut", "clip": proj["clips"][0]["id"], "at": 2.0},
                   {"op": "move", "clip": proj["clips"][0]["id"], "to": {"index": 2}}]}
    tmp = os.path.join(C, "requests", rid + ".tmp")
    write_json(tmp, req)
    os.replace(tmp, os.path.join(C, "requests", rid + ".json"))
    print("[助手] 已提交", rid, "→ 等回执")

    res_path = os.path.join(C, "results", rid + ".json")
    for _ in range(40):
        if os.path.exists(res_path):
            break
        time.sleep(0.5)
    res = json.load(open(res_path, encoding="utf-8"))
    print("[助手] 回执:", json.dumps(res, ensure_ascii=False)[:400])
    return 0 if res.get("ok") else 1


# ---------------------------------------------------------------- render
def render_path():
    return os.path.join(ROOT, "render.mp4")


def render():
    proj = json.load(open(os.path.join(C, "project.json"), encoding="utf-8"))
    parts = []
    for i, c in enumerate(proj["clips"]):
        src = os.path.join(MEDIA, os.path.basename(c["src"]))
        p = os.path.join(ROOT, f"seg{i}.mp4")
        sh(FF, "-y", "-loglevel", "error", "-ss", str(c["in"]), "-to", str(c["out"]), "-i", src,
           "-r", "25", "-pix_fmt", "yuv420p", "-an", p)
        parts.append(p)
    lst = os.path.join(ROOT, "concat.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{p.replace(chr(92), '/')}'\n")
    sh(FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", render_path())
    print("[render]", render_path(), round(dur(render_path()), 2), "s，片段数", len(parts))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    {"build": build, "host": host, "ask": ask, "render": render}[cmd]()
