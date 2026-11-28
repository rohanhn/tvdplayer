"""Test proxy nội bộ với một 'Google giả' chạy trên localhost."""
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, sys.argv[1])
from resources.lib import gdrive  # noqa: E402
from resources.lib.proxy import StreamProxy  # noqa: E402

SIZE = 64 * 1024 * 1024
DATA = bytes(range(256)) * (SIZE // 256)
STATE = {"open": 0, "closed_at": None, "html_once": False}


class FakeGoogle(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/forbidden"):
            body = b'{"error":{"code":403,"message":"Google Drive API has not been used in project 1 before or it is disabled.","errors":[{"reason":"accessNotConfigured"}]}}'
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/confirm") and not STATE["html_once"]:
            STATE["html_once"] = True
            page = ('<html><form id="download-form" action="http://127.0.0.1:%d/ranged" method="get">'
                    '<input type="hidden" name="id" value="X"><input type="hidden" name="uuid" value="u1">'
                    '</form></html>' % self.server.server_address[1]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return
        ranged = not self.path.startswith("/norange")
        rng = self.headers.get("Range")
        start, end = 0, SIZE - 1
        if ranged and rng:
            a, b = rng.split("=")[1].split("-")
            start = int(a)
            end = int(b) if b else SIZE - 1
            self.send_response(206)
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, SIZE))
            self.send_header("Accept-Ranges", "bytes")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "video/x-matroska")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        STATE["open"] += 1
        try:
            pos = start
            slow = "slow" in self.path
            while pos <= end:
                n = min(65536, end - pos + 1)
                self.wfile.write(DATA[pos:pos + n])
                pos += n
                if slow:
                    time.sleep(0.01)
        except OSError:
            STATE["closed_at"] = time.time()
        finally:
            STATE["open"] -= 1


g = ThreadingHTTPServer(("127.0.0.1", 0), FakeGoogle)
g.daemon_threads = True
threading.Thread(target=g.serve_forever, daemon=True).start()
GP = g.server_address[1]
ROUTES = {"api403": "/forbidden", "ranged": "/ranged", "slow": "/ranged-slow", "norange": "/norange", "confirm": "/confirm"}
LOGS = []


def resolver(fid, rk, auth=False, force=False):
    return "http://127.0.0.1:%d%s?id=%s" % (GP, ROUTES[fid], fid), {"X-Test": "1"}


def opener(url, headers, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def fallback(fid, rk):
    return "http://127.0.0.1:%d/ranged?id=%s" % (GP, fid), {}


p = StreamProxy(resolver, opener, lambda m, warn=False: LOGS.append((warn, m)), gdrive._url_from_confirm_page,
                fallback_resolver=fallback, error_reason=gdrive.http_error_reason)
PP = p.start(0)
base = "http://127.0.0.1:%d/stream/%%s/video.mkv" % PP
ok = 0


def check(c, m):
    global ok
    assert c, m
    ok += 1
    print("  OK", m)


def get(fid, rng=None, method="GET"):
    req = urllib.request.Request(base % fid, method=method, headers={"Range": rng} if rng else {})
    return urllib.request.urlopen(req, timeout=10)


r = get("ranged", "bytes=1000-1999")
body = r.read()
check(r.status == 206 and body == DATA[1000:2000], "Range 1000-1999 -> 206, đúng dữ liệu")
check(r.headers["Content-Range"] == "bytes 1000-1999/%d" % SIZE, "chuyển tiếp Content-Range")

r = get("ranged", "bytes=%d-" % (SIZE - 10))
check(r.read() == DATA[-10:], "tua tới cuối file (mkv đọc cues)")

r = get("ranged", method="HEAD")
check(r.status == 200 and r.headers["Content-Length"] == str(SIZE) and r.headers["Accept-Ranges"] == "bytes",
      "HEAD trả tổng dung lượng + Accept-Ranges")

# Stop giữa chừng: client đọc 1 MB rồi đóng
STATE["closed_at"] = None
r = get("slow", "bytes=0-")
r.read(1024 * 1024)
t_close = time.time()
r.close()
deadline = time.time() + 5
while STATE["open"] and time.time() < deadline:
    time.sleep(0.05)
check(STATE["open"] == 0 and p.active == 0, "Stop: proxy đóng kết nối Google sau %.2fs" % (time.time() - t_close))
check(time.time() - t_close < 3, "đóng nhanh (< 3s)")

r = get("confirm", "bytes=0-99")
check(r.read() == DATA[:100] and STATE["html_once"], "tự vượt trang xác nhận HTML của Google")

LOGS.clear()
r = get("norange", "bytes=5000-")
r.read(10)
r.close()
check(any(w and "KHÔNG hỗ trợ" in m for w, m in LOGS), "cảnh báo khi Google không hỗ trợ Range")
check(any("-> 200" in m for _, m in LOGS), "log mã phản hồi upstream")

r = urllib.request.urlopen("http://127.0.0.1:%d/stream/ranged/video.mkv" % PP, timeout=10)
check(r.status == 200 and r.headers["Content-Length"] == str(SIZE), "GET không Range -> 200 toàn file")
r.close()

LOGS.clear()
r = get("api403", "bytes=10-19")
check(r.status == 206 and r.read() == DATA[10:20], "API 403 → tự chuyển đường không key, vẫn phát")
check(any(w and "403" in m and "Chưa bật Google Drive API" in m for w, m in LOGS), "log ghi rõ lý do 403")
r = get("api403", "bytes=20-29")
check(r.read() == DATA[20:30], "lần đọc sau dùng luôn đường dự phòng (đã nhớ)")

p.stop()
print("\n%d kiểm tra proxy đều đạt." % ok)
