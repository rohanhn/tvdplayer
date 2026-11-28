"""Kiểm tra các lời gọi Drive API (method, path, body) với máy chủ giả."""
import json, sys, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, sys.argv[1])
from resources.lib import gdrive

REQ = []
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _do(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode() if n else ""
        u = urllib.parse.urlparse(self.path)
        REQ.append((self.command, u.path, dict(urllib.parse.parse_qsl(u.query)), body, dict(self.headers)))
        if self.command == "GET" and u.path.endswith("/files") and "q" in u.query and "mimeType" in urllib.parse.unquote(u.query):
            out = {"files": []}
        elif self.command == "POST" and u.path.endswith("/files"):
            out = {"id": "NEWFOLDER"}
        elif self.command == "POST" and u.path.endswith("/copy"):
            out = {"id": "CP1", "name": json.loads(body)["name"], "size": "123"}
        elif self.command == "GET" and u.path.endswith("/files"):
            out = {"files": [{"id": "x", "name": "X", "size": "5", "createdTime": "2026-11-01T00:00:00.000Z"}]}
        elif self.command == "DELETE":
            self.send_response(204); self.end_headers(); return
        else:
            out = {}
        b = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    do_GET = do_POST = do_DELETE = do_PATCH = _do

s = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=s.serve_forever, daemon=True).start()
gdrive.API = "http://127.0.0.1:%d/drive/v3" % s.server_address[1]
ok = 0
def check(c, m):
    global ok; assert c, m; ok += 1; print("  OK", m)

fid = gdrive.ensure_folder("TOK", "GDrive Link Player")
q = urllib.parse.unquote(REQ[0][2]["q"])
check(fid == "NEWFOLDER" and "name = 'GDrive Link Player'" in q and "'root' in parents" in q, "tìm thư mục ở gốc My Drive")
check(REQ[1][0] == "POST" and json.loads(REQ[1][3])["mimeType"] == gdrive.FOLDER_MIME, "chưa có → tạo thư mục")
check(REQ[0][4].get("Authorization") == "Bearer TOK", "gửi Bearer token")
info = gdrive.copy_file("TOK", "SRC", "0-rk", "Tập 1.mkv", "NEWFOLDER")
m, path, qs, body, hdr = REQ[-1]
check(m == "POST" and path.endswith("/files/SRC/copy") and qs.get("supportsAllDrives") == "true", "files.copy đúng endpoint")
check(json.loads(body) == {"name": "Tập 1.mkv", "parents": ["NEWFOLDER"]} and hdr.get("X-Goog-Drive-Resource-Keys") == "SRC/0-rk",
      "copy vào đúng thư mục + resource key")
check(info["id"] == "CP1", "trả về id bản sao")
files = gdrive.list_copies("TOK", "NEWFOLDER")
check(files[0]["createdTime"] and "'NEWFOLDER' in parents" in urllib.parse.unquote(REQ[-1][2]["q"]), "liệt kê bản sao kèm createdTime")
gdrive.delete_file("TOK", "CP1")
check(REQ[-1][0] == "DELETE" and REQ[-1][1].endswith("/files/CP1"), "xoá vĩnh viễn = DELETE files/{id}")
q2 = urllib.parse.unquote(gdrive.find_folder.__code__.co_consts[1] if False else "")
gdrive.ensure_folder("TOK", "Phim của Tùng's")
check("name = 'Phim của Tùng\\'s'" in urllib.parse.unquote(REQ[-2][2]["q"]), "thoát dấu ' trong tên thư mục")
print("\n%d kiểm tra Drive API đều đạt." % ok)
