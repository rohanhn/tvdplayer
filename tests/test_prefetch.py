"""Test tải trước 1.6.2: nguồn giả có thể chạy chậm / ngắt giữa chừng."""
import os, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, sys.argv[1])
from resources.lib.diskcache import DiskCache, BLOCK  # noqa
from resources.lib.proxy import StreamProxy  # noqa
from resources.lib.prefetch import Prefetcher  # noqa
ok = bad = 0
def check(c, m):
    global ok, bad
    if c: ok += 1; print("  OK", m)
    else: bad += 1; print("  FAIL", m)

SIZE = 5 * BLOCK + 4321
DATA = os.urandom(SIZE)
ST = {"opens": 0, "delay": 0.0, "cut_at": None}
class Src(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        ST["opens"] += 1
        a = int(self.headers["Range"].split("=")[1].split("-")[0])
        self.send_response(206)
        self.send_header("Content-Range", "bytes %d-%d/%d" % (a, SIZE - 1, SIZE))
        self.send_header("Content-Type", "video/x-matroska")
        self.send_header("Content-Length", str(SIZE - a)); self.end_headers()
        try:
            for i in range(a, SIZE, 65536):
                if ST["cut_at"] is not None and i >= ST["cut_at"]:
                    ST["cut_at"] = None
                    return  # ngắt giữa chừng
                if ST["delay"]:
                    time.sleep(ST["delay"])
                self.wfile.write(DATA[i:min(SIZE, i + 65536)])
        except OSError:
            pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), Src); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/f" % srv.server_address[1]
opener = lambda url, h, t: urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=t)

def setup(limit=50 * 1024 ** 3):
    cache = DiskCache(tempfile.mkdtemp(), limit_bytes=limit)
    px = StreamProxy(lambda fid, rk, auth, force: (URL, {}), opener, lambda m, w=False: None, cache=cache)
    notes = []
    pf = Prefetcher(cache, px.open_upstream, lambda m, w=False: None, notify=notes.append)
    px.waiter = pf.wait_block
    return cache, px, pf, notes

def wait(pf, fid, states=("done", "error", "cancelled"), t=30):
    end = time.time() + t
    while time.time() < end:
        st = [j for j in pf.status() if j["id"] == fid][0]
        if st["state"] in states:
            return st
        time.sleep(0.05)
    return st

# 1. tải trước cả phim: 1 kết nối, dữ liệu đúng
cache, px, pf, notes = setup()
FID = "filmAAAAAAAAAAAA"
ST["opens"] = 0
pf.start(FID, "Tập 1")
st = wait(pf, FID)
check(st["state"] == "done" and st["percent"] == 100, "tải trước xong 100%")
check(cache.complete(FID) and b"".join(cache.read_block(FID, i, SIZE) for i in range(6)) == DATA, "dữ liệu trên máy đúng từng byte")
check(ST["opens"] == 1, "chỉ 1 kết nối tới nguồn cho cả phim (%d)" % ST["opens"])
check(any("Đã tải xong" in n for n in notes) and any(n.startswith("Đã tải trước") for n in notes), "thông báo tiến độ + xong")
check(cache.progress(FID) == 1.0, "nhãn: đã có trên máy")

# 2. đã có sẵn vài khối → bỏ qua, chỉ tải phần thiếu
cache, px, pf, notes = setup()
FID = "filmBBBBBBBBBBBB"
cache.set_meta(FID, SIZE, "video/x-matroska")
for i in (0, 1, 3):
    cache.write_block(FID, i, DATA[i * BLOCK:(i + 1) * BLOCK])
ST["opens"] = 0
pf.start(FID, "Tập 2")
st = wait(pf, FID)
check(st["state"] == "done" and cache.complete(FID), "phần đã có giữ nguyên, tải nốt phần thiếu")
check(ST["opens"] == 2, "mở lại kết nối đúng chỗ thiếu (2 lần: khối 2, khối 4)")

# 3. vừa tải trước vừa xem: proxy chờ khối đang tải, không mở thêm kết nối
cache, px, pf, notes = setup()
port = px.start(0)
FID = "filmCCCCCCCCCCCC"
ST["opens"] = 0; ST["delay"] = 0.002   # nguồn chậm
pf.start(FID, "Tập 3")
time.sleep(0.3)
r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/stream/%s/v.mkv" % (port, FID),
                                                  headers={"Range": "bytes=0-"}), timeout=60)
got = r.read()
check(got == DATA, "xem trong lúc đang tải trước: dữ liệu đúng")
check(ST["opens"] == 1, "xem trong lúc tải trước: không mở thêm kết nối (%d)" % ST["opens"])
ST["delay"] = 0
wait(pf, FID)
px.stop()

# 4. huỷ
cache, px, pf, notes = setup()
FID = "filmDDDDDDDDDDDD"
ST["delay"] = 0.01
pf.start(FID, "Tập 4"); time.sleep(0.3); pf.cancel(FID)
st = wait(pf, FID)
check(st["state"] == "cancelled" and not cache.complete(FID), "huỷ tải trước")
ST["delay"] = 0

# 5. nguồn ngắt giữa chừng → tự thử lại và xong
cache, px, pf, notes = setup()
FID = "filmEEEEEEEEEEEE"
ST["opens"] = 0; ST["cut_at"] = 2 * BLOCK + 100000
pf.start(FID, "Tập 5")
st = wait(pf, FID, t=60)
check(st["state"] == "done" and cache.complete(FID) and ST["opens"] == 2, "mạng ngắt → thử lại, tải tiếp từ khối thiếu")

# 6. phim lớn hơn giới hạn bộ nhớ đệm
cache, px, pf, notes = setup(limit=2 * BLOCK)
FID = "filmFFFFFFFFFFFF"
pf.start(FID, "Tập 6")
st = wait(pf, FID)
check(st["state"] == "error" and "lớn hơn giới hạn" in st["error"], "phim lớn hơn giới hạn → báo lỗi rõ")

srv.shutdown()
print("\n%d kiểm tra tải trước đạt, %d lỗi." % (ok, bad))
sys.exit(1 if bad else 0)
