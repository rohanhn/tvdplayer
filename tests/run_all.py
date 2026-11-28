#!/usr/bin/env python3
"""Chạy toàn bộ test (Kodi, Google Drive, Telegram đều là bản giả – không cần mạng, không cần Kodi).

    python3 tests/run_all.py
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.path.join(os.path.dirname(HERE), "plugin.video.gdrivelink")
TESTS = ["run_tests.py", "test_proxy.py", "test_v12.py", "test_drive_http.py", "test_service.py",
         "test_quota_fix.py", "test_cache.py", "test_tg.py", "test_prefetch.py"]


def main():
    failed = []
    t0 = time.time()
    for name in TESTS:
        t = time.time()
        r = subprocess.run([sys.executable, os.path.join(HERE, name), ADDON],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        out = r.stdout.decode("utf-8", "replace")
        last = [l for l in out.strip().splitlines() if l.strip()][-1:] or [""]
        status = "OK  " if r.returncode == 0 else "LỖI"
        print("%s %-22s %5.1fs  %s" % (status, name, time.time() - t, last[0].strip()))
        if r.returncode != 0:
            failed.append(name)
            print(out[-4000:])
    print("\n%d/%d bộ test đạt (%.0fs)" % (len(TESTS) - len(failed), len(TESTS), time.time() - t0))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
