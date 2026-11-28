# -*- coding: utf-8 -*-
"""Bộ nhớ đệm phim trên ổ đĩa (giống cache của RaiDrive).

Mỗi phim là 1 thư mục <gốc>/<file_id>/ gồm:
  meta.json   – tổng dung lượng, loại file, lần xem gần nhất
  000000.blk  – từng khối 8 MB, chỉ ghi khi đã tải ĐỦ khối (ghi file tạm rồi đổi tên)

Đoạn nào đã có trên máy thì proxy đọc từ đĩa, không gửi yêu cầu nào tới Google.

Quy tắc dọn (giống bản sao trên Drive):
  1. Phim không được xem lại trong max_days ngày (mặc định 7) → xoá.
  2. Tổng vượt limit (mặc định 50 GB) → xoá phim xem lâu nhất trước cho tới khi vừa.
Phim đang phát không bao giờ bị xoá.
Module này không import xbmc để có thể test độc lập.
"""
import json
import os
import re
import shutil
import threading
import time

BLOCK = 8 * 1024 * 1024
GB = 1024 ** 3
FREE_MARGIN = 2 * GB          # luôn chừa trống ổ đĩa ít nhất 2 GB
TOUCH_EVERY = 60              # giây – cập nhật "lần xem gần nhất" không quá 1 lần/phút
_ID_RE = re.compile(r"^[-\w]{8,}$")


def plan_evict(entries, now, max_days, limit, extra=0, keep=()):
    """entries: [{id, access, size}] → danh sách id cần xoá. Không đụng đĩa – dễ test."""
    keep = set(keep)
    items = sorted(entries, key=lambda e: e["access"])  # xem lâu nhất trước
    delete, kept = [], []
    for e in items:
        if max_days and (now - e["access"]) >= max_days * 86400 and e["id"] not in keep:
            delete.append(e["id"])
        else:
            kept.append(e)
    total = sum(e["size"] for e in kept)
    if limit:
        for e in list(kept):
            if total + extra <= limit:
                break
            if e["id"] in keep:
                continue
            kept.remove(e)
            total -= e["size"]
            delete.append(e["id"])
    return delete, total


class DiskCache(object):
    def __init__(self, root, limit_bytes=50 * GB, max_days=7, log=None):
        self.root = root
        self.limit = limit_bytes
        self.max_days = max_days
        self.log = log or (lambda m, warn=False: None)
        self._lock = threading.RLock()
        self._size = None            # tính lười khi cần
        self._active = {}            # file_id -> số kết nối đang phát
        self._touched = {}
        self._full_warned = set()

    # ------------------------------------------------------------ đường dẫn
    def _dir(self, fid):
        if not _ID_RE.match(fid or ""):
            raise ValueError("file id không hợp lệ: %r" % fid)
        return os.path.join(self.root, fid)

    def _blk(self, fid, i):
        return os.path.join(self._dir(fid), "%06d.blk" % i)

    # ------------------------------------------------------------ meta
    def meta(self, fid):
        path = os.path.join(self._dir(fid), "meta.json")  # ValueError nếu id lạ
        try:
            with open(path, "r") as f:
                m = json.load(f)
            return m if int(m.get("total") or 0) > 0 else None
        except (OSError, ValueError):
            return None

    def _write_meta(self, fid, m):
        d = self._dir(fid)
        if not os.path.isdir(d):
            os.makedirs(d)
        tmp = os.path.join(d, "meta.json.tmp")
        with open(tmp, "w") as f:
            json.dump(m, f)
        os.replace(tmp, os.path.join(d, "meta.json"))

    def set_meta(self, fid, total, ctype=""):
        """Ghi thông tin phim. Nếu dung lượng khác lần trước (file đã đổi) → xoá cache cũ."""
        with self._lock:
            old = self.meta(fid)
            if old and int(old["total"]) == int(total):
                return old
            if old or os.path.isdir(self._dir(fid)):
                self.remove(fid)
            now = time.time()
            m = {"total": int(total), "ctype": ctype or "", "created": now, "access": now}
            self._write_meta(fid, m)
            return m

    def touch(self, fid, force=False):
        now = time.time()
        if not force and now - self._touched.get(fid, 0) < TOUCH_EVERY:
            return
        self._touched[fid] = now
        with self._lock:
            m = self.meta(fid)
            if m:
                m["access"] = now
                try:
                    self._write_meta(fid, m)
                except OSError:
                    pass

    # ------------------------------------------------------------ khối
    @staticmethod
    def block_len(total, i):
        return max(0, min(BLOCK, total - i * BLOCK))

    def read_block(self, fid, i, total):
        want = self.block_len(total, i)
        path = self._blk(fid, i)
        try:
            if os.path.getsize(path) != want:
                return None
            with open(path, "rb") as f:
                return f.read()
        except OSError:
            return None

    def has_block(self, fid, i, total):
        try:
            return os.path.getsize(self._blk(fid, i)) == self.block_len(total, i)
        except OSError:
            return False

    def write_block(self, fid, i, data):
        """Ghi 1 khối đầy đủ. Trả về False nếu bỏ qua (hết chỗ / giới hạn)."""
        path = self._blk(fid, i)
        if os.path.exists(path):
            return True
        if fid in self._full_warned:
            return False  # đã hết chỗ cho phim này trong lần chạy này: khỏi quét lại đĩa mỗi khối
        with self._lock:
            used = self.used()
            if self.limit and used + len(data) > self.limit:
                self.evict(extra=len(data))
                if self.used() + len(data) > self.limit:
                    self._warn_full(fid, "vượt giới hạn %.0f GB" % (self.limit / float(GB)))
                    return False
            try:
                free = shutil.disk_usage(self.root).free
            except OSError:
                free = None
            if free is not None and free < len(data) + FREE_MARGIN:
                self._warn_full(fid, "ổ đĩa sắp đầy")
                return False
            d = self._dir(fid)
            if not os.path.isdir(d):
                os.makedirs(d)
            tmp = path + ".tmp%d" % threading.get_ident()
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, path)
            except OSError as e:
                self.log("cache: không ghi được khối %s/%d: %s" % (fid, i, e), True)
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return False
            self._size = (self._size or 0) + len(data)
            return True

    def _warn_full(self, fid, why):
        if fid not in self._full_warned:
            self._full_warned.add(fid)
            self.log("cache: ngừng lưu đệm %s (%s)" % (fid, why), True)

    def cached_bytes(self, fid, total):
        n = (total + BLOCK - 1) // BLOCK
        return sum(self.block_len(total, i) for i in range(n) if self.has_block(fid, i, total))

    def progress(self, fid):
        """Tỉ lệ đã có trên máy (0..1), nhanh: chỉ đếm số khối trong thư mục."""
        try:
            m = self.meta(fid)
        except ValueError:
            return 0.0
        if not m:
            return 0.0
        total = int(m["total"])
        n = (total + BLOCK - 1) // BLOCK
        try:
            have = sum(1 for f in os.listdir(self._dir(fid)) if f.endswith(".blk"))
        except OSError:
            return 0.0
        return min(1.0, have / float(n or 1))

    def complete(self, fid):
        """True nếu cả phim đã nằm trên máy (phát được kể cả khi Google khoá tải)."""
        try:
            m = self.meta(fid)
        except ValueError:
            return False
        if not m:
            return False
        total = int(m["total"])
        n = (total + BLOCK - 1) // BLOCK
        return all(self.has_block(fid, i, total) for i in range(n))

    # ------------------------------------------------------------ đang phát
    def begin(self, fid):
        with self._lock:
            self._active[fid] = self._active.get(fid, 0) + 1
        self.touch(fid, force=True)

    def end(self, fid):
        with self._lock:
            n = self._active.get(fid, 0) - 1
            if n <= 0:
                self._active.pop(fid, None)
            else:
                self._active[fid] = n
        self.touch(fid, force=True)

    # ------------------------------------------------------------ dung lượng
    def _entries(self):
        out = []
        try:
            names = os.listdir(self.root)
        except OSError:
            return out
        for name in names:
            d = os.path.join(self.root, name)
            if not os.path.isdir(d) or not _ID_RE.match(name):
                continue
            size, newest = 0, 0.0
            for f in os.listdir(d):
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if f.endswith(".blk"):
                    size += st.st_size
                newest = max(newest, st.st_mtime)
            m = self.meta(name) or {}
            out.append({"id": name, "size": size,
                        "access": float(m.get("access") or newest or 0), "name": m.get("name", "")})
        return out

    def rescan(self):
        with self._lock:
            self._full_warned.clear()
            self._size = sum(e["size"] for e in self._entries())
            return self._size

    def used(self):
        if self._size is None:
            return self.rescan()
        return self._size

    def remove(self, fid):
        with self._lock:
            d = self._dir(fid)
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
            self._size = None

    def evict(self, extra=0, now=None):
        """Dọn theo quy tắc. Trả về (số phim đã xoá, byte giải phóng)."""
        with self._lock:
            entries = self._entries()
            ids, _ = plan_evict(entries, now or time.time(), self.max_days, self.limit,
                                extra, keep=list(self._active))
            sizes = {e["id"]: e["size"] for e in entries}
            freed = 0
            for fid in ids:
                self.remove(fid)
                freed += sizes.get(fid, 0)
                self.log("cache: đã xoá %s (%s)" % (fid, gb(sizes.get(fid, 0))))
            self.rescan()
            return len(ids), freed

    def clear(self):
        with self._lock:
            n = 0
            for e in self._entries():
                if e["id"] in self._active:
                    continue
                self.remove(e["id"])
                n += 1
            self.rescan()
            return n


def gb(n):
    return "%.2f GB" % (n / float(GB))


def parse_range(value, total=None):
    """'bytes=S-E' / 'bytes=S-' / 'bytes=-N' → (start, end|None, suffix|None) hoặc None."""
    if not value or not value.startswith("bytes="):
        return None
    spec = value[6:].split(",")[0].strip()
    if "-" not in spec:
        return None
    a, b = spec.split("-", 1)
    try:
        if a == "":
            return (None, None, int(b))
        return (int(a), int(b) if b else None, None)
    except ValueError:
        return None
