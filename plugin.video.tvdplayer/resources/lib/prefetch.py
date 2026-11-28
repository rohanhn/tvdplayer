# -*- coding: utf-8 -*-
"""Tải trước cả phim vào bộ nhớ đệm trên máy (chạy nền trong service).

Khi mạng chậm hơn tốc độ phim (4K cần vài MB/s), phát trực tiếp sẽ giật. Tải trước thì
tải liên tục, không phụ thuộc Kodi đọc nhanh hay chậm; xem được ngay trong lúc đang tải
(proxy chờ khối sắp tải xong thay vì mở thêm kết nối), xong thì xem mượt, tua thoải mái.

Không import xbmc / asyncio để test độc lập.
"""
import threading
import time

from .diskcache import BLOCK

READ = 256 * 1024
WAIT_WINDOW = 8        # proxy chờ khối nằm trong 8 khối (64 MB) phía trước vị trí đang tải
RETRIES = 5


class Job(object):
    def __init__(self, fid, name, rk="", auth=False):
        self.fid, self.name, self.rk, self.auth = fid, name, rk, auth
        self.state = "queued"       # queued / running / done / error / cancelled
        self.error = ""
        self.total = 0
        self.done = 0               # byte đã có trên máy (kể cả có từ trước)
        self.pos = 0                # khối đang tải
        self.started = time.time()
        self.fetched = 0            # byte tải mới trong lần này
        self.cancel = threading.Event()

    def info(self):
        dt = max(time.time() - self.started, 0.001)
        return {"id": self.fid, "name": self.name, "rk": self.rk, "state": self.state, "error": self.error,
                "total": self.total, "done": self.done,
                "percent": int(100 * self.done / self.total) if self.total else 0,
                "speed": self.fetched / dt}


class Prefetcher(object):
    def __init__(self, cache, open_upstream, log, notify=None):
        """open_upstream(fid, rk, range_header, auth) -> (response, url) – giống proxy."""
        self.cache = cache
        self.open_upstream = open_upstream
        self.log = log
        self.notify = notify or (lambda msg: None)
        self.jobs = {}
        self._lock = threading.Lock()
        self._sem = threading.Semaphore(1)  # tải lần lượt từng phim để không chia băng thông

    # ------------------------------------------------------------ điều khiển
    def start(self, fid, name="", rk="", auth=False):
        with self._lock:
            job = self.jobs.get(fid)
            if job and job.state in ("queued", "running"):
                return job.info()
            job = Job(fid, name or fid, rk, auth)
            self.jobs[fid] = job
        t = threading.Thread(target=self._run, args=(job,), name="tvd-prefetch")
        t.daemon = True
        t.start()
        return job.info()

    def cancel(self, fid):
        job = self.jobs.get(fid)
        if job:
            job.cancel.set()
            if job.state == "queued":
                job.state = "cancelled"
        return {"ok": bool(job)}

    def stop_all(self):
        for job in list(self.jobs.values()):
            job.cancel.set()

    def status(self):
        return [j.info() for j in sorted(self.jobs.values(), key=lambda j: j.started, reverse=True)]

    def active(self):
        return [j for j in self.jobs.values() if j.state in ("queued", "running")]

    # ------------------------------------------------------------ cho proxy
    def wait_block(self, fid, bi, total, timeout=90):
        """Khối bi sắp được tải trước → chờ thay vì mở thêm kết nối. None nếu không nên chờ."""
        job = self.jobs.get(fid)
        if not job or job.state != "running" or not (job.pos <= bi <= job.pos + WAIT_WINDOW):
            return None
        end = time.time() + timeout
        while time.time() < end and job.state == "running":
            data = self.cache.read_block(fid, bi, total)
            if data is not None:
                return data
            if bi < job.pos:  # đã qua mà vẫn không có (ghi lỗi) → tự tải
                return None
            time.sleep(0.2)
        return self.cache.read_block(fid, bi, total)

    # ------------------------------------------------------------ chạy nền
    def _open(self, job, start):
        resp, _ = self.open_upstream(job.fid, job.rk, "bytes=%d-" % start, job.auth)
        status = getattr(resp, "status", None) or resp.getcode()
        cr = resp.headers.get("Content-Range") or ""
        if start and (status != 206 or not cr.startswith("bytes %d-" % start)):
            resp.close()
            raise IOError("nguồn không hỗ trợ tải từng đoạn (HTTP %s)" % status)
        return resp, cr

    def _run(self, job):
        with self._sem:
            if job.cancel.is_set():
                job.state = "cancelled"
                return
            job.state = "running"
            job.started = time.time()
            c = self.cache
            c.begin(job.fid)
            resp, rpos = None, None
            last_note = 0
            try:
                meta = c.meta(job.fid)
                if not meta:
                    resp, cr = self._open(job, 0)
                    total = int(cr.rsplit("/", 1)[1]) if "/" in cr else int(resp.headers.get("Content-Length") or 0)
                    if total <= 0:
                        raise IOError("không biết dung lượng file")
                    meta = c.set_meta(job.fid, total, resp.headers.get("Content-Type", ""))
                    rpos = 0
                job.total = total = int(meta["total"])
                if c.limit and total > c.limit:
                    raise IOError("phim (%.1f GB) lớn hơn giới hạn bộ nhớ đệm" % (total / 1024.0 ** 3))
                n = (total + BLOCK - 1) // BLOCK
                job.done = c.cached_bytes(job.fid, total)
                self.log("tải trước %s: %s, đã có %d%%" % (job.fid, job.name, int(100 * job.done / total)))
                i, fails = 0, 0
                while i < n and not job.cancel.is_set():
                    job.pos = i
                    if c.has_block(job.fid, i, total):
                        i += 1
                        continue
                    start = i * BLOCK
                    need = c.block_len(total, i)
                    try:
                        if resp is None or rpos != start:
                            if resp is not None:
                                resp.close()
                            resp, _ = self._open(job, start)
                            rpos = start
                        buf = bytearray()
                        while len(buf) < need:
                            if job.cancel.is_set():
                                break
                            chunk = resp.read(min(READ, need - len(buf)))
                            if not chunk:
                                raise IOError("nguồn ngắt giữa chừng")
                            buf += chunk
                        if job.cancel.is_set():
                            break
                    except Exception as e:  # noqa: BLE001 – mạng chập chờn: thử lại vài lần
                        fails += 1
                        try:
                            resp.close()
                        except Exception:  # noqa: BLE001
                            pass
                        resp, rpos = None, None
                        if fails > RETRIES:
                            raise
                        self.log("tải trước %s: lỗi (%s), thử lại lần %d" % (job.fid, e, fails), True)
                        job.cancel.wait(min(30, 3 * fails))
                        continue
                    fails = 0
                    if not c.write_block(job.fid, i, bytes(buf)):
                        raise IOError("bộ nhớ đệm đầy hoặc ổ đĩa sắp đầy")
                    rpos += need
                    job.done += need
                    job.fetched += need
                    i += 1
                    pct = int(100 * job.done / total)
                    if pct >= last_note + 25 and pct < 100:
                        last_note = pct - pct % 25
                        self.notify("Đã tải trước %d%%: %s" % (pct, job.name))
                if job.cancel.is_set():
                    job.state = "cancelled"
                    self.log("tải trước %s: đã huỷ ở %d%%" % (job.fid, int(100 * job.done / total)))
                else:
                    job.state = "done"
                    job.done = total
                    dt = max(time.time() - job.started, 0.001)
                    self.log("tải trước %s: xong, %.0f MB mới trong %.0fs = %.2f MB/s" % (
                        job.fid, job.fetched / 1048576.0, dt, job.fetched / 1048576.0 / dt))
                    self.notify("Đã tải xong vào máy: %s" % job.name)
            except Exception as e:  # noqa: BLE001
                job.state = "error"
                job.error = str(e)
                self.log("tải trước %s lỗi: %s" % (job.fid, e), True)
                self.notify("Tải trước lỗi: %s" % str(e)[:120])
            finally:
                if resp is not None:
                    try:
                        resp.close()
                    except Exception:  # noqa: BLE001
                        pass
                c.end(job.fid)
