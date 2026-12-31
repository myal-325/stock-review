# -*- coding: utf-8 -*-
"""把 gnc.py / daily.py / weekly.py 同步到 ECS 并回读校验（一次性）。"""
import hashlib
import os

import paramiko

HOST, USER = "8.138.195.52", "root"
PWD = os.environ.get("WX_SSH_PASS", "")
FILES = ["gnc.py", "ascend.py", "judge_log.py", "daily.py", "weekly.py"]
LOCAL = os.path.dirname(os.path.abspath(__file__))


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main():
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cli.connect(HOST, username=USER, password=PWD, timeout=20)
    sftp = cli.open_sftp()
    for f in FILES:
        src = os.path.join(LOCAL, f)
        sftp.put(src, "/opt/wx/" + f)
        print("[put] %-10s %s  local=%s" % (f, os.path.getsize(src), sha(src)[:12]))
    sftp.close()
    cmd = ("cd /opt/wx && sha256sum gnc.py ascend.py judge_log.py daily.py weekly.py && "
           "python3 -c \"import gnc;print(gnc.line('2026-12-04'))\" && "
           "python3 -c \"import ascend;print(ascend.line('2026-12-04'))\" && "
           "python3 -c \"import daily,weekly,ascend;print('import-ok')\" && "
           "systemctl is-active wx-web")
    _, out, err = cli.exec_command(cmd, timeout=60)
    print(out.read().decode("utf-8", "replace"))
    e = err.read().decode("utf-8", "replace").strip()
    if e:
        print("[stderr]", e)
    cli.close()


if __name__ == "__main__":
    main()
