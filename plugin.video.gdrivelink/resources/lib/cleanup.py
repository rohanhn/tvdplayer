# -*- coding: utf-8 -*-
"""Dọn bản sao trong thư mục của addon trên Drive người dùng.

Quy tắc:
  1. Xoá bản sao có tuổi >= max_days ngày (mặc định 7).
  2. Nếu tổng dung lượng (cộng file sắp sao) vượt limit_bytes (mặc định 500 GB),
     xoá tiếp các bản sao CŨ NHẤT cho tới khi vừa.
Chỉ xét file trong thư mục của addon. Xoá vĩnh viễn (Thùng rác vẫn tính dung lượng).
"""
import calendar
import time

GB = 1024 ** 3


def parse_time(rfc3339):
    """'2026-11-18T13:05:01.123Z' -> epoch giây (UTC)."""
    if not rfc3339:
        return 0.0
    base = rfc3339.rstrip("Z").split(".")[0]
    try:
        return float(calendar.timegm(time.strptime(base, "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return 0.0


def plan(files, now, max_days=7, limit_bytes=500 * GB, incoming=0, keep_ids=()):
    """Trả về (danh_sách_xoá, tổng_sau_khi_xoá). Không gọi mạng – dễ test.

    files: [{id, name, size, createdTime}]
    """
    keep_ids = set(keep_ids)
    items = sorted(files, key=lambda f: parse_time(f.get("createdTime")))  # cũ -> mới
    delete, kept = [], []
    for f in items:
        age_days = (now - parse_time(f.get("createdTime"))) / 86400.0
        if max_days and age_days >= max_days and f["id"] not in keep_ids:
            delete.append(dict(f, why="quá %d ngày" % max_days))
        else:
            kept.append(f)
    total = sum(int(f.get("size") or 0) for f in kept)
    if limit_bytes:
        for f in list(kept):  # đã sắp xếp cũ -> mới
            if total + incoming <= limit_bytes:
                break
            if f["id"] in keep_ids:
                continue
            kept.remove(f)
            total -= int(f.get("size") or 0)
            delete.append(dict(f, why="vượt %s" % human_gb(limit_bytes)))
    return delete, total


def human_gb(n):
    return "%.0f GB" % (n / float(GB))


def run(gdrive, token, folder_name, max_days, limit_bytes, incoming=0, keep_ids=(), log=None):
    """Thực hiện dọn dẹp. Trả về (số_file_đã_xoá, byte_giải_phóng, tổng_còn_lại, id_đã_xoá)."""
    folder_id = gdrive.find_folder(token, folder_name)
    if not folder_id:
        return 0, 0, 0, []
    files = gdrive.list_copies(token, folder_id)
    to_delete, total = plan(files, time.time(), max_days, limit_bytes, incoming, keep_ids)
    freed, done = 0, []
    for f in to_delete:
        try:
            gdrive.delete_file(token, f["id"])
            freed += int(f.get("size") or 0)
            done.append(f["id"])
            if log:
                log("đã xoá bản sao %s (%s)" % (f.get("name"), f["why"]))
        except Exception as e:  # noqa: BLE001 – xoá lỗi 1 file thì bỏ qua, xoá tiếp
            if log:
                log("không xoá được %s: %s" % (f.get("name"), e))
    return len(done), freed, total, done
