"""Test cache đĩa 1.4: Google giả trên localhost, đếm số lần Google bị gọi."""
import os, shutil, sys, tempfile, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, sys.argv[1])
from resources.lib import diskcache  # noqa
from resources.lib.diskcache import DiskCache, BLOCK, GB, plan_evict  # noqa
from resources.lib.proxy import StreamProxy  # noqa

SIZE = 3 * BLOCK + 12345
DATA = os.urandom(SIZE)
HITS = {"n": 0, "quota": False}

class G(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        HITS["n"] += 1
        if HITS["quota"]:
            body = b'{"error":{"code":403,"errors":[{"reason":"downloadQuotaExceeded"}],"message":"The download quota for this file has been exceeded."}}'
            self.send_response(403); self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body); return
        a, b = self.headers["Range"].split("=")[1].split("-")
        s = int(a); e = int(b) if b else SIZE - 1
        self.send_response(206)
        self.send_header("Content-Range", "bytes %d-%d/%d" % (s, e, SIZE))
        self.send_header("Content-Type", "video/x-matroska")
        self.send_header("Content-Length", str(e - s + 1)); self.end_headers()
        try:
            for i in range(s, e + 1, 65536):
                self.wfile.write(DATA[i:min(e + 1, i + 65536)])
        except OSError: pass

g = ThreadingHTTPServer(("127.0.0.1", 0), G); g.daemon_threads = True
threading.Thread(target=g.serve_forever, daemon=True).start()
GURL = "http://127.0.0.1:%d/f" % g.server_address[1]

def opener(url, headers, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)

fails = []
root = tempfile.mkdtemp()
cache = DiskCache(root, limit_bytes=50 * GB, max_days=7, log=lambda m, w=False: None)
from resources.lib import gdrive
px = StreamProxy(lambda fid, rk, auth, force: (GURL, {}), opener, lambda m, w=False: None,
                 error_reason=gdrive.http_error_reason,
                 on_fail=lambda *a: fails.append(a), cache=cache)
port = px.start(0)
FID = "abcdefghijklmnop"
U = "http://127.0.0.1:%d/stream/%s/video.mkv" % (port, FID)
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print("FAIL", name)

def get(rng=None, n=None, method="GET"):
    h = {"Range": rng} if rng else {}
    r = urllib.request.urlopen(urllib.request.Request(U, headers=h, method=method), timeout=20)
    body = r.read() if n is None else r.read(n)
    r.close()
    return r, body

# 1) xem từ đầu hết phim: 1 lần gọi Google
r, b = get("bytes=0-")
check("full content", b == DATA)
check("206", r.status == 206)
check("1 google hit", HITS["n"] == 1)
time.sleep(0.2)
check("complete", cache.complete(FID))
check("used = size", cache.used() == SIZE)

# 2) xem lại / tua / cuối file: 0 lần gọi Google
HITS["n"] = 0
_, b = get("bytes=%d-" % (BLOCK + 100)); check("seek mid", b == DATA[BLOCK + 100:])
_, b = get("bytes=%d-%d" % (SIZE - 50, SIZE - 1)); check("tail", b == DATA[-50:])
_, b = get("bytes=-10"); check("suffix", b == DATA[-10:])
_, b = get(); check("no range", b == DATA)
r, _ = get(method="HEAD"); check("HEAD len", r.headers["Content-Length"] == str(SIZE))
check("0 google hits on replay", HITS["n"] == 0)

# 3) phát được khi Google khoá tải, vì đã đủ trên máy
HITS["quota"] = True
_, b = get("bytes=0-"); check("plays while quota-locked", b == DATA)
check("no on_fail", not fails)

# 4) phim mới, Kodi dừng giữa chừng → khối dở vẫn được đọc nốt và lưu
HITS["quota"] = False; HITS["n"] = 0
FID2 = "zzzzzzzzzzzzzzzz"; U2 = U.replace(FID, FID2)
r = urllib.request.urlopen(urllib.request.Request(U2, headers={"Range": "bytes=0-"}), timeout=20)
r.read(1000); r.close()
for _ in range(50):
    if cache.has_block(FID2, 0, SIZE): break
    time.sleep(0.1)
check("partial block finished after stop", cache.has_block(FID2, 0, SIZE))
check("not complete", not cache.complete(FID2))
HITS["n"] = 0
r = urllib.request.urlopen(urllib.request.Request(U2, headers={"Range": "bytes=0-"}), timeout=20)
b = r.read(); r.close()
check("resume data", b == DATA)
check("resume: 1 google hit (từ khối thiếu)", HITS["n"] == 1)

# 5) phim mới bị khoá → on_fail được gọi, trả 502
HITS["quota"] = True
FID3 = "qqqqqqqqqqqqqqqq"
try:
    urllib.request.urlopen(urllib.request.Request(U.replace(FID, FID3), headers={"Range": "bytes=0-"}), timeout=20)
    check("502", False)
except urllib.error.HTTPError as e:
    check("502", e.code == 502)
check("on_fail called", len(fails) == 1 and fails[0][0] == FID3)
HITS["quota"] = False

# 6) quy tắc dọn
now = 1000 * 86400.0
E = [{"id": "old", "access": now - 8 * 86400, "size": 10 * GB},
     {"id": "a", "access": now - 3 * 86400, "size": 30 * GB},
     {"id": "b", "access": now - 1 * 86400, "size": 25 * GB},
     {"id": "c", "access": now - 100, "size": 5 * GB}]
d, t = plan_evict(E, now, 7, 50 * GB)
check("evict old + oldest over 50GB", d == ["old", "a"] and t == 30 * GB)
d, t = plan_evict(E, now, 7, 50 * GB, keep=["a"])
check("keep playing film", "a" not in d and "b" in d)
d, t = plan_evict(E, now, 0, 0)
check("no limits -> nothing", d == [])

# 7) giới hạn dung lượng thực trên đĩa
small = DiskCache(tempfile.mkdtemp(), limit_bytes=2 * BLOCK, max_days=7)
small.set_meta("filmAAAAAAAA", 2 * BLOCK); small.write_block("filmAAAAAAAA", 0, b"x" * BLOCK); small.write_block("filmAAAAAAAA", 1, b"x" * BLOCK)
small.touch("filmAAAAAAAA", force=True)
time.sleep(0.01)
small.set_meta("filmBBBBBBBB", 2 * BLOCK)
small.begin("filmBBBBBBBB")
small.write_block("filmBBBBBBBB", 0, b"y" * BLOCK)
check("oldest film evicted when over limit", small.meta("filmAAAAAAAA") is None and small.used() == BLOCK)
small.end("filmBBBBBBBB")
try:
    small.meta("../../etc"); check("bad id rejected", False)
except ValueError:
    check("bad id rejected", True)

# 8) file đổi dung lượng → xoá cache cũ
cache.set_meta(FID, SIZE + 1)
check("size change wipes", not cache.has_block(FID, 0, SIZE + 1) and cache.cached_bytes(FID, SIZE + 1) == 0)

px.stop(); g.shutdown(); shutil.rmtree(root, ignore_errors=True)
print("cache tests: %d ok, %d fail" % (ok, bad))
sys.exit(1 if bad else 0)
