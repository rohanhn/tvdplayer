"""Tình huống thật trong log 28/11: Google cho đọc bytes=0-0 nhưng chặn bytes=0- (403 quota)."""
import json, os, sys, tempfile, threading, time, types, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, sys.argv[1])
from resources.lib import gdrive
from resources.lib.proxy import StreamProxy
ok = 0
def check(c, m):
    global ok; assert c, m; ok += 1; print("  OK", m)

class G(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        if self.headers.get("Range") == "bytes=0-0":
            self.send_response(206); self.send_header("Content-Range", "bytes 0-0/999999")
            self.send_header("Content-Length", "1"); self.end_headers(); self.wfile.write(b"x"); return
        body = b'{"error":{"code":403,"message":"The download quota for this file has been exceeded.","errors":[{"reason":"downloadQuotaExceeded"}]}}'
        self.send_response(403); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
g = ThreadingHTTPServer(("127.0.0.1", 0), G); threading.Thread(target=g.serve_forever, daemon=True).start()
gdrive.API = "http://127.0.0.1:%d/drive/v3" % g.server_address[1]

try:
    gdrive.probe("FILE1", "", "Bearer T"); check(False, "x")
except gdrive.QuotaError:
    check(True, "probe mới phát hiện khoá tải dù Google cho đọc 1 byte")

CALLS = []
px = StreamProxy(lambda fid, rk, auth=False, force=False: gdrive.stream_url(fid, rk, "Bearer T", True),
                 lambda u, h, t: urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=t),
                 lambda m, warn=False: None,
                 fallback_resolver=lambda fid, rk: gdrive.stream_url(fid, rk, "Bearer T", True),
                 error_reason=gdrive.http_error_reason,
                 on_fail=lambda fid, rk, auth, qs, msg: CALLS.append((fid, auth, qs.get("n"), msg)))
pp = px.start(0)
try:
    urllib.request.urlopen("http://127.0.0.1:%d/stream/FILE1/video.mkv?n=%s" % (pp, urllib.parse.quote("Tập 169.mkv")), timeout=10)
except urllib.error.HTTPError as e:
    check(e.code == 502, "proxy trả lỗi cho Kodi")
check(CALLS and CALLS[0][0] == "FILE1" and CALLS[0][2] == "Tập 169.mkv" and "quota" in CALLS[0][3].lower(),
      "proxy báo service: file bị khoá + tên phim")
px.stop()

# service.on_fail → RunPlugin copy_play (chỉ khi đã đăng nhập, mỗi phim 1 lần)
TMP = tempfile.mkdtemp(); BUILTIN = []
def mod(n):
    m = types.ModuleType(n); sys.modules[n] = m; return m
x = mod("xbmc"); x.LOGWARNING, x.LOGINFO = 2, 1; x.log = lambda m, l=0: None; x.executebuiltin = BUILTIN.append
class A:
    def getAddonInfo(self, k): return {"profile": TMP}[k]
    def getSetting(self, k): return {"client_id": "c", "client_secret": "s"}.get(k, "")
NOTES = []
class D:
    def notification(self, *a): NOTES.append(a)
xg = mod("xbmcgui"); xg.Dialog = D; xg.NOTIFICATION_WARNING = "w"
mod("xbmcaddon").Addon = A; mod("xbmcvfs").translatePath = lambda p: p
import service
import asyncio.futures as _af
check(_af.Future is _af._PyFuture and sys.modules.get("_asyncio") is None, "service dùng asyncio thuần Python (chặn _asyncio)")
service.on_fail("FILE1", "", False, {"n": "Tập 169.mkv"}, "HTTP 403 – quota")
check(not BUILTIN, "chưa đăng nhập → không tự tạo bản sao")
check(len(NOTES) == 1 and "24 giờ" in NOTES[0][1], "chưa đăng nhập → thông báo phim bị khoá")
service.on_fail("FILE1", "", False, {"n": "Tập 169.mkv"}, "HTTP 403 – quota")
check(len(NOTES) == 1, "không thông báo lặp")
check(json.load(open(os.path.join(TMP, "quota.json")))[0]["id"] == "FILE1", "ghi nhớ phim bị khoá (quota.json)")
json.dump({"refresh_token": "RT"}, open(os.path.join(TMP, "token.json"), "w"))
service.on_fail("FILE1", "", False, {"n": "Tập 169.mkv"}, "HTTP 403 – File đang bị Google khoá tải (quota)")
check(len(BUILTIN) == 1 and "action=copy_play" in BUILTIN[0] and "id=FILE1" in BUILTIN[0], "đã đăng nhập → tự gọi tạo bản sao + phát lại")
service.on_fail("FILE1", "", False, {}, "quota")
service.on_fail("COPY", "", True, {}, "quota")
service.on_fail("F2", "", False, {}, "HTTP 404 – Không tìm thấy")
check(len(BUILTIN) == 1, "không lặp: cùng phim, bản sao lỗi, hay lỗi khác quota")
print("\n%d kiểm tra sửa lỗi khoá tải đều đạt." % ok)
