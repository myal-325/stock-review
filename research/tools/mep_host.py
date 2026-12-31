# -*- coding: utf-8 -*-
"""本地 MEP 宿主：把「文件夹即工程」接上 ffmpeg，让任意会话可以剪片子。

按 MEP 1 规范（github.com/adunext/mep）实现宿主侧最小集：
  协作目录 / 心跳 5s / 单据口令 / revision 校验 / 请求原子 / 回执 / look / 渲染。

用法：
  python tools/mep_host.py new  --src a.mp4 [b.mp4 ...] [--dir out/mep_job] [--name proj]
  python tools/mep_host.py serve --dir out/mep_job            # 常驻：心跳 + 处理请求
  python tools/mep_host.py show  --dir out/mep_job
  python tools/mep_host.py render --dir out/mep_job [--out x.mp4]
  python tools/mep_host.py key   --dir out/mep_job            # 打印本单口令（给助手用）

助手侧只需要：读 status.json/project.json → 往 requests/ 写单据 → 读 results/。
编辑项（见协作目录 docs/timeline.md）：cut / trim / move / remove / render。
"""
import json, os, sys, time, shutil, secrets, argparse, threading, traceback

FF = os.path.expanduser(r"~\.dsh\tools\ffmpeg\bin\ffmpeg.exe")
FFPROBE = os.path.expanduser(r"~\.dsh\tools\ffmpeg\bin\ffprobe.exe")
STALE_MS = 20000          # 助手判宿主离线的阈值（规范默认）
BEAT_MS = 5000            # 宿关心跳周期（规范默认）
IDLE_MS = 24 * 3600 * 1000


def sh(*args):
    r = sh_sub(args)
    if r.returncode:
        raise RuntimeError(f"{args[0]} 失败: {r.stderr.decode('utf-8', 'replace')[-400:]}")
    return r


def sh_sub(args):
    import subprocess
    return subprocess.run(list(args), capture_output=True)


def probe_dur(path):
    r = sh_sub([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    try:
        return round(float(r.stdout.decode().strip()), 3)
    except Exception:
        return 0.0


def probe_size(path):
    r = sh_sub([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                "-of", "csv=p=0", path])
    try:
        w, h = r.stdout.decode().strip().split(",")[:2]
        return int(w), int(h)
    except Exception:
        return 1280, 720


def wjson(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def rjson(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def newrev():
    return secrets.token_hex(8)


# ---------------------------------------------------------------- 建工程
def cmd_new(a):
    d = os.path.abspath(a.dir)
    for sub in ["requests", "results", "looks", "inbox", "docs", "project-files", "renders"]:
        os.makedirs(os.path.join(d, sub), exist_ok=True)

    clips, t = [], 0.0
    for i, src in enumerate(a.src):
        src = os.path.abspath(src)
        base = os.path.basename(src)
        mirror = os.path.join(d, "project-files", base)
        if not os.path.exists(mirror):
            shutil.copy2(src, mirror)
        dur = probe_dur(mirror)
        clips.append({"id": f"c{i+1}", "src": f"project-files/{base}", "in": 0.0, "out": dur,
                      "start": round(t, 3), "track": "V1", "locked": False})
        t += dur

    wjson(os.path.join(d, "project.json"), {"revision": newrev(), "duration": round(t, 3), "clips": clips})
    key = secrets.token_hex(8)
    wjson(os.path.join(d, "order.json"), {"order": "o-" + secrets.token_hex(4), "key": key,
                                          "state": "open", "createdAt": int(time.time() * 1000)})
    wjson(os.path.join(d, "mep.json"), {
        "mep": 1, "host": "mep-ffmpeg-host", "version": "1.0", "domain": "video", "order": "single",
        "limits": {"requestMaxBytes": 2097152, "opsMax": 100},
        "ops": ["cut", "trim", "move", "remove", "caption", "loudness", "render"],
        "requests": ["ops", "look"], "paid": {"kinds": []},
        "docs": {"timeline": "docs/timeline.md"},
    })
    with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
        f.write("""# MEP 协作目录（本地 ffmpeg 宿主）

1. 读 `status.json`：`alive` 20 秒内、`state` 为 `open` 才可提交。
2. 读 `project.json` 拿 `revision`（提交时写进 `base`）。
3. 把请求写成 `requests/<id>.json`（先写 `.tmp` 再改名），等 `results/<id>.json`。
4. 编辑项见 `mep.json.ops`，字段说明见 `docs/timeline.md`；`render` 出的片子在 `renders/`。

除 `requests/`、`inbox/` 外不要改这个目录里的任何文件。
""")
    with open(os.path.join(d, "docs", "timeline.md"), "w", encoding="utf-8") as f:
        f.write("""# 编辑项（本宿主）

时间单位：秒。片段 `{id, src, in, out, start, locked}`；`in/out` 是素材内范围，`start` 是成片位置。
同一单里的编辑项**一起校验、一起生效**，任何一项不合格整单拒绝。

- `{"op":"cut","clip":"c1","at":12.4}` 在成片 12.4 秒处切开；回执 `changes.created` 给新片段 id。
- `{"op":"trim","clip":"c1","in":2.0,"out":18.5}` 改素材范围（可用一或两个字段）。
- `{"op":"move","clip":"c1","to":{"index":0}}` 移到第 0 位。
- `{"op":"remove","clip":"c1"}` 删掉片段。
 - `{"op":"caption","srt":"captions.srt","style":{"font":"Microsoft YaHei","size":18}}` 把协作目录里的 srt 烧进成片（只影响下次渲染，不改时间线）。
- `{"op":"loudness","target":-14}` 渲染时做响度归一化（LUFS；只影响下次渲染）。
- `{"op":"render","name":"cut1"}` 按当前时间线出片到 `renders/cut1.mp4`，回执 `result.file`。

看不到画面时用 `{"look":{"times":[3,30],"width":720}}`，宿主在 `looks/` 写图。
锁定片段（`locked:true`）不参与任何编辑。
""")
    _beat(d, "open")
    print(f"[new] 协作目录 {d}\n[new] 口令 {key}（交给助手时只说这一句）\n[new] 片段 {[(c['id'], c['out']) for c in clips]}")
    return 0


# ---------------------------------------------------------------- 心跳
def _beat(d, state="open", working=None):
    p = os.path.join(d, "status.json")
    s = rjson(p, {}) or {}
    proj = rjson(os.path.join(d, "project.json"), {}) or {}
    order = rjson(os.path.join(d, "order.json"), {}) or {}
    s.update({"mep": 1, "alive": int(time.time() * 1000), "state": state,
              "order": order.get("order") if state == "open" else None,
              "revision": proj.get("revision")})
    if state == "open":
        s["expiresAt"] = int(time.time() * 1000) + IDLE_MS
    if working is not None:
        s["working"] = working
    wjson(p, s)


# ---------------------------------------------------------------- 编辑
def apply(proj, ops, d):
    clips = [dict(c) for c in proj["clips"]]
    created, removed, files = [], [], []

    def find(cid):
        for i, c in enumerate(clips):
            if c["id"] == cid:
                if c.get("locked"):
                    raise ValueError(f"片段 {cid} 已锁定")
                return i, c
        raise ValueError(f"片段不存在: {cid}")

    def reflow():
        t = 0.0
        for c in clips:
            c["start"] = round(t, 3)
            t += round(c["out"] - c["in"], 3)
        proj["duration"] = round(t, 3)

    for n, op in enumerate(ops, 1):
        k = op.get("op")
        try:
            if k == "cut":
                i, c = find(op["clip"])
                off = round(float(op["at"]) - c["start"], 3)
                if off <= 0.05 or off >= round(c["out"] - c["in"], 3) - 0.05:
                    raise ValueError(f"切开点 {op['at']}s 落在片段边界")
                left = dict(c)
                left["out"] = round(c["in"] + off, 3)
                right = dict(c)
                right["id"] = "c-" + secrets.token_hex(3)
                right["in"] = left["out"]
                clips[i] = left
                clips.insert(i + 1, right)
                created.append(right["id"])
            elif k == "trim":
                i, c = find(op["clip"])
                ci = float(op.get("in", c["in"]))
                co = float(op.get("out", c["out"]))
                if not (0 <= ci < co):
                    raise ValueError("trim 范围非法")
                c["in"], c["out"] = round(ci, 3), round(co, 3)
            elif k == "move":
                i, c = find(op["clip"])
                tgt = int(op["to"]["index"])
                if not (0 <= tgt < len(clips)):
                    raise ValueError("move 目标下标越界")
                clips.pop(i)
                clips.insert(tgt, c)
            elif k == "remove":
                i, c = find(op["clip"])
                removed.append(c["id"])
                clips.pop(i)
            elif k == "caption":
                # 字幕烧进成片：只改工程文件，不动时间线，revision 不变（规范 §9.1）
                srt = str(op.get("srt") or "captions.srt")
                if not os.path.exists(os.path.join(d, srt)):
                    raise ValueError(f"字幕文件不存在：{srt}（要放在协作目录里）")
                proj["captions"] = {"srt": srt, "style": op.get("style") or {}, "on": True}
            elif k == "loudness":
                lv = op.get("target", -14)
                if not (-40 <= float(lv) <= -5):
                    raise ValueError("响度目标要在 -40 ~ -5 LUFS")
                proj["loudness"] = {"target": float(lv)}
            elif k == "render":
                name = str(op.get("name") or ("cut-" + secrets.token_hex(2)))
                name = "".join(ch for ch in name if ch.isalnum() or ch in "-_")[:40] or "out"
                files.append({"name": name, "clips": [dict(x) for x in clips]})
            else:
                raise ValueError(f"不认识的编辑项 {k}")
        except Exception as e:
            return False, f"第 {n} 项 {k}：{e}", proj, [], [], []
        reflow()
    proj["clips"] = clips
    if created or removed or any(x.get("op") in ("cut", "trim", "move", "remove") for x in ops):
        proj["revision"] = newrev()
    return True, "", proj, created, removed, files


# ---------------------------------------------------------------- 渲染
def render(d, proj, name="out"):
    outdir = os.path.join(d, "renders")
    os.makedirs(outdir, exist_ok=True)
    parts = []
    tag = f"{os.getpid()}-{secrets.token_hex(2)}"   # 每次渲染独立临时名，避免并发抢文件
    for i, c in enumerate(proj["clips"]):
        src = os.path.join(d, c["src"])
        seg = os.path.join(outdir, f".seg-{name}-{tag}-{i}.mp4")
        dur = round(c["out"] - c["in"], 3)
        sh(FF, "-y", "-loglevel", "error", "-ss", str(c["in"]), "-t", str(dur), "-i", src,
           "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "22", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", seg)
        parts.append(seg)
    lst = os.path.join(outdir, f".{name}-{tag}.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '%s'\n" % p.replace("\\", "/"))
    base = os.path.join(outdir, f".{name}-{tag}-base.mp4")
    sh(FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", base)

    cap = proj.get("captions") or {}
    loud = proj.get("loudness") or {}
    final = os.path.join(outdir, f"{name}.mp4")
    if cap.get("on") and cap.get("srt"):
        srt = os.path.join(d, cap["srt"]).replace("\\", "/").replace(":", "\\:")
        st = cap.get("style") or {}
        w, h = probe_size(base)
        sty = ",".join(f"{k}={v}" for k, v in {
            "FontName": st.get("font", "Microsoft YaHei"),
            "FontSize": st.get("size", 12),
            "PrimaryColour": st.get("color", "&H00FFFFFF"),
            "OutlineColour": st.get("outline", "&H00000000"),
            "Outline": st.get("outline_width", 1),
            "MarginV": st.get("margin_v", 90),
        }.items())
        vf = f"subtitles='{srt}':force_style='{sty}'"
        sh(FF, "-y", "-loglevel", "error", "-i", base, "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "22", "-c:a", "copy", final)
        os.remove(base)
    else:
        os.replace(base, final)

    if loud.get("target"):
        tgt = loud["target"]
        norm = os.path.join(outdir, f".{name}-{tag}-norm.mp4")
        sh(FF, "-y", "-loglevel", "error", "-i", final, "-c:v", "copy",
           "-af", f"loudnorm=I={tgt}:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", norm)
        os.replace(norm, final)
    for p in parts:
        os.remove(p)
    os.remove(lst)
    return {"file": f"renders/{name}.mp4", "duration": probe_dur(final),
            "bytes": os.path.getsize(final)}


def do_look(d, proj, look):
    name = "look-" + secrets.token_hex(3)
    ok = 0
    files = []
    if "times" in look:
        tmp = render(d, proj, name)
        for t in look["times"][:12]:
            png = os.path.join(d, "looks", f"{name}-{t}s.png")
            sh(FF, "-y", "-loglevel", "error", "-ss", str(t), "-i", os.path.join(d, tmp["file"]),
               "-frames:v", "1", "-vf", "scale='min(960,iw)':-2", png)
            files.append(f"looks/{os.path.basename(png)}")
            ok += 1
        os.remove(os.path.join(d, tmp["file"]))
    elif "sheet" in look:
        s = look["sheet"]
        tmp = render(d, proj, name)
        png = os.path.join(d, "looks", f"{name}-sheet.png")
        cnt = max(2, min(60, int(s.get("count", 12))))
        span = max(0.1, float(s.get("to", proj["duration"])) - float(s.get("from", 0)))
        sh(FF, "-y", "-loglevel", "error", "-ss", str(s.get("from", 0)), "-t", str(span),
           "-i", os.path.join(d, tmp["file"]), "-vf", f"fps={cnt/span:.4f},scale=320:-2,tile={cnt}x1",
           "-frames:v", "1", png)
        files.append(f"looks/{os.path.basename(png)}")
        ok += 1
        os.remove(os.path.join(d, tmp["file"]))
    return files


# ---------------------------------------------------------------- 处理一单
def handle(d, path, rid):
    res = os.path.join(d, "results", rid + ".json")
    if os.path.exists(res):
        return
    proj = rjson(os.path.join(d, "project.json"))
    order = rjson(os.path.join(d, "order.json"), {}) or {}
    req = rjson(path)
    now = int(time.time() * 1000)

    def reply(ok, **kw):
        wjson(res, {"mep": 1, "id": rid, "ok": ok, "at": now, **kw})

    if req is None:
        return reply(False, error={"code": "bad_request", "message": "请求不是合法 JSON"})
    if order.get("state") != "open":
        return reply(False, error={"code": "order_closed", "message": "本单已结束，请在宿主里重新复制命令"})
    if req.get("key") != order.get("key"):
        return reply(False, error={"code": "unauthorized", "message": "口令不对"})

    _beat(d, "open", {"id": rid, "text": "正在校验", "at": now})
    try:
        if "ops" in req:
            if "base" in req and req["base"] != proj.get("revision"):
                return reply(False, error={"code": "revision_changed", "message": "工程已被改动，请重读 project.json"})
            ok, msg, newp, created, removed, renders = apply(proj, req["ops"], d)
            if not ok:
                return reply(False, error={"code": "conflict", "message": msg})
            wjson(os.path.join(d, "project.json"), newp)
            out = {"revision": newp["revision"], "duration": newp["duration"],
                   "clips": [{"id": c["id"], "start": c["start"], "dur": round(c["out"] - c["in"], 3)}
                             for c in newp["clips"]],
                   "changes": {"created": created, "removed": removed},
                   "captions": newp.get("captions"), "loudness": newp.get("loudness")}
            if renders:
                done = []
                for r in renders:
                    _beat(d, "open", {"id": rid, "text": "正在渲染", "at": int(time.time() * 1000)})
                    done.append({"name": r["name"], **render(d, newp, r["name"])})
                out["renders"] = done
            return reply(True, **out)
        if "look" in req:
            if "base" in req and req["base"] != proj.get("revision"):
                return reply(False, error={"code": "revision_changed", "message": "工程已被改动，请重读 project.json"})
            files = do_look(d, proj, req["look"])
            return reply(True, revision=proj["revision"], looks=files)
        return reply(False, error={"code": "bad_request", "message": "未知请求种类"})
    except Exception as e:
        traceback.print_exc()
        return reply(False, error={"code": "needs_user", "message": f"宿主内部错误：{e}"})


# ---------------------------------------------------------------- 常驻
def cmd_serve(a):
    d = os.path.abspath(a.dir)
    if not os.path.exists(os.path.join(d, "project.json")):
        print("[serve] 不是 MEP 目录:", d)
        return 2
    lock = os.path.join(d, ".serve.lock")
    if os.path.exists(lock):
        try:
            old = int(open(lock).read().strip() or 0)
        except Exception:
            old = 0
        if old:
            r = sh_sub(["tasklist", "/FI", f"PID eq {old}"])
            if str(old).encode() in r.stdout:
                print(f"[serve] 已有宿主在跑（pid {old}），本实例退出")
                return 3
    with open(lock, "w") as f:
        f.write(str(os.getpid()))
    atexit_lock = lock
    stop = threading.Event()

    def beat():
        while not stop.wait(BEAT_MS / 1000):
            try:
                _beat(d, "open")
            except Exception:
                pass

    threading.Thread(target=beat, daemon=True).start()
    _beat(d, "open")
    print(f"[serve] {d} 心跳 {BEAT_MS/1000:.0f}s，监听 requests/ …")
    try:
        while True:
            reqs = sorted(f for f in os.listdir(os.path.join(d, "requests")) if f.endswith(".json"))
            if not reqs:
                time.sleep(0.3)
                continue
            for f in reqs:
                rid = f[:-5]
                handle(d, os.path.join(d, "requests", f), rid)
                print(f"[serve] 处理 {rid}")
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        _beat(d, "offline")
        try:
            if os.path.exists(atexit_lock) and open(atexit_lock).read().strip() == str(os.getpid()):
                os.remove(atexit_lock)
        except Exception:
            pass
        print("[serve] 已下线")
    return 0


def cmd_show(a):
    d = os.path.abspath(a.dir)
    proj = rjson(os.path.join(d, "project.json"), {})
    st = rjson(os.path.join(d, "status.json"), {})
    print(f"revision={proj.get('revision')} duration={proj.get('duration')}s state={st.get('state')}")
    for c in proj.get("clips", []):
        print(f"  {c['id']:>8}  {c['start']:>7.2f}s +{c['out']-c['in']:.2f}s  {c['src']} [{c['in']}-{c['out']}]")
    return 0


def cmd_render(a):
    d = os.path.abspath(a.dir)
    proj = rjson(os.path.join(d, "project.json"), {})
    r = render(d, proj, a.name)
    print("[render]", r)
    return 0


def cmd_key(a):
    print((rjson(os.path.join(os.path.abspath(a.dir), "order.json"), {}) or {}).get("key", ""))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("--src", nargs="+", required=True); p.add_argument("--dir", default="out/mep_job"); p.set_defaults(fn=cmd_new)
    p = sub.add_parser("serve"); p.add_argument("--dir", required=True); p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("show"); p.add_argument("--dir", required=True); p.set_defaults(fn=cmd_show)
    p = sub.add_parser("render"); p.add_argument("--dir", required=True); p.add_argument("--name", default="out"); p.set_defaults(fn=cmd_render)
    p = sub.add_parser("key"); p.add_argument("--dir", required=True); p.set_defaults(fn=cmd_key)
    a = ap.parse_args()
    sys.exit(a.fn(a))


if __name__ == "__main__":
    main()
