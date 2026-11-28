#!/usr/bin/env python3
"""Đóng gói addon thành file zip cài được trong Kodi (Install from zip file).

    python3 tools/build_zip.py          → dist/plugin.video.gdrivelink-<phiên bản>.zip
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_ID = "plugin.video.gdrivelink"
SRC = os.path.join(ROOT, ADDON_ID)
SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode"}
SKIP_EXT = (".pyc", ".pyo", ".log", ".tmp")


def version():
    with open(os.path.join(SRC, "addon.xml"), encoding="utf-8") as f:
        xml = f.read()
    m = re.search(r'<addon[^>]*\bversion="([^"]+)"', xml, re.S)
    if not m:
        sys.exit("Không đọc được version trong addon.xml")
    return m.group(1)


def main():
    ver = version()
    out_dir = os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "%s-%s.zip" % (ADDON_ID, ver))
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(SRC):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                if name.endswith(SKIP_EXT):
                    continue
                path = os.path.join(base, name)
                # Kodi cần thư mục gốc trong zip đúng bằng id addon
                arc = os.path.join(ADDON_ID, os.path.relpath(path, SRC)).replace(os.sep, "/")
                z.write(path, arc)
                n += 1
    print("Đã tạo %s (%d file, %.1f MB)" % (os.path.relpath(out, ROOT), n, os.path.getsize(out) / 1048576.0))
    return out


if __name__ == "__main__":
    main()
