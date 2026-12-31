import json, sys, re

path = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "users"
pat = re.compile(sys.argv[3]) if len(sys.argv) > 3 else None

def texts(o, out):
    if isinstance(o, dict):
        if o.get("type") == "text" and isinstance(o.get("text"), str):
            out.append(o["text"])
        for v in o.values():
            texts(v, out)
    elif isinstance(o, list):
        for v in o:
            texts(v, out)

rows = []
with open(path, encoding="utf-8", errors="replace") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        role = rec.get("role") or rec.get("type") or ""
        out = []
        texts(rec, out)
        if out:
            rows.append((role, "\n".join(out)))

if mode == "users":
    for i, (role, t) in enumerate(rows):
        if role.startswith("user"):
            print(f"--- user[{i}] ---")
            print(t[:600])
elif mode == "greet":
    for i, (role, t) in enumerate(rows):
        if pat and pat.search(t):
            print(f"--- {role}[{i}] ---")
            print(t[:2500])
            print()
elif mode == "count":
    print("text rows", len(rows))
    from collections import Counter
    print(Counter(r for r, _ in rows).most_common(10))
