# -*- coding: utf-8 -*-
"""本地预览：以 frontend/ 为站点根，额外把 /data 映射到 <repo>/data。"""
import http.server, socketserver, os, sys, posixpath, urllib.parse
ROOT = r"D:\code\stock-review"
FE = os.path.join(ROOT, "frontend")
DATA = os.path.join(ROOT, "data")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8920

class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = urllib.parse.unquote(path.split("?", 1)[0].split("#", 1)[0])
        if path.startswith("/data/"):
            return os.path.join(DATA, path[len("/data/"):].replace("/", os.sep))
        return os.path.join(FE, path.lstrip("/").replace("/", os.sep))
    def log_message(self, fmt, *a):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % a))

socketserver.TCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), H) as httpd:
    print("serving on http://127.0.0.1:%d/" % PORT, flush=True)
    httpd.serve_forever()
