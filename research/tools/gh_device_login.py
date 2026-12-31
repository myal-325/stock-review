import json, os, time, urllib.parse, urllib.request

CLIENT_ID = "178c6fc778ccc68e1d6a"
DEVICE = "b0a896720bcc77d44ac787ec2cef99fbdb2717e1"
OUT = os.path.expanduser("~/.gh_token_dsh")


def post(url, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


deadline = time.time() + 900
while time.time() < deadline:
    try:
        d = post(
            "https://github.com/login/oauth/access_token",
            {
                "client_id": CLIENT_ID,
                "device_code": DEVICE,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            },
        )
    except Exception as e:
        print("net:", e, flush=True)
        time.sleep(8)
        continue
    if d.get("access_token"):
        tok = d["access_token"]
        with open(OUT, "w", encoding="utf-8") as f:
            f.write(tok)
        try:
            os.chmod(OUT, 0o600)
        except Exception:
            pass
        print("TOKEN_OK len=%d" % len(tok), flush=True)
        break
    err = d.get("error")
    print("pending:", err, flush=True)
    if err in ("expired_token", "access_denied"):
        break
    time.sleep(int(d.get("interval", 5)) + 2)
else:
    print("TIMEOUT", flush=True)
