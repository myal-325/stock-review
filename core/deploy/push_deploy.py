"""把 wx-deploy.tar.gz 传到服务器并跑 bootstrap，然后自检。

用法：python deploy/push_deploy.py <host> <password> [user]
不在仓库里放密码：从命令行取，或用环境变量 WX_SSH_PASS。
"""
from __future__ import annotations

import os
import sys
import time

import paramiko

HOST = sys.argv[1] if len(sys.argv) > 1 else "8.138.195.52"
PASS = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("WX_SSH_PASS", "")
USER = sys.argv[3] if len(sys.argv) > 3 else "root"
PKG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wx-deploy.tar.gz")


def run(cli, cmd, timeout=1800, quiet=False):
    chan = cli.get_transport().open_session()
    chan.settimeout(timeout)
    chan.exec_command(cmd)
    buf = []
    while True:
        if chan.recv_ready():
            data = chan.recv(65536).decode("utf-8", "replace")
            buf.append(data)
            if not quiet:
                sys.stdout.write(data)
                sys.stdout.flush()
        if chan.exit_status_ready() and not chan.recv_ready():
            break
        time.sleep(0.2)
    code = chan.recv_exit_status()
    return code, "".join(buf)


def main() -> int:
    if not PASS:
        raise SystemExit("缺少密码：python deploy/push_deploy.py <host> <password>")
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f"[ssh] 连接 {USER}@{HOST} …")
    cli.connect(HOST, port=22, username=USER, password=PASS, timeout=20, banner_timeout=30, auth_timeout=30)

    code, out = run(cli, "uname -a; cat /etc/os-release | head -2; nproc; free -m | head -2; df -h / | tail -1", quiet=True)
    print(out.strip())

    print(f"[sftp] 上传 {os.path.basename(PKG)} ({os.path.getsize(PKG)/1e6:.2f} MB) …")
    sftp = cli.open_sftp()
    sftp.put(PKG, "/root/wx-deploy.tar.gz")
    sftp.close()

    print("[1/2] 解包并执行 bootstrap（装依赖会慢几分钟）")
    code, out = run(cli, "mkdir -p /opt/wx && tar -xzf /root/wx-deploy.tar.gz -C /opt/wx && bash /opt/wx/deploy/bootstrap.sh 2>&1 | tail -40", timeout=2400)
    print(f"[bootstrap exit={code}]")
    if code != 0:
        print("bootstrap 失败，先停在这里。")
        cli.close()
        return code

    print("[2/2] 自检")
    checks = [
        ("python", "/opt/wx/.venv/bin/python -V"),
        ("服务", "systemctl is-active wx-dash"),
        ("本地看板", "curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8899/"),
        ("cron", "cat /etc/cron.d/wx | grep -c '^0\\|^30'"),
        ("依赖", "/opt/wx/.venv/bin/pip list 2>/dev/null | grep -Ei 'pandas|numpy|matplotlib|duckdb|requests' | tr '\\n' ' '"),
        ("日志", "ls -l /var/log/wx/ 2>/dev/null | tail -3"),
    ]
    for name, cmd in checks:
        code, out = run(cli, cmd, timeout=120, quiet=True)
        print(f"  {name}: {out.strip() or '(空)'} [exit={code}]")
    cli.close()
    print("\n完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
