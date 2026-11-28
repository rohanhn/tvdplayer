"""
AES-IGE qua OpenSSL (libcrypto) bằng ctypes – bản thay thế cho telethon/crypto/libssl.py.

Khác bản gốc:
  * Tìm libcrypto cạnh module _ssl/_hashlib của Python (Kodi trên Windows/Android tự mang
    OpenSSL theo Python của nó), rồi mới tới thư viện hệ thống.
  * Chép dữ liệu bằng from_buffer_copy (bản gốc tạo mảng từng byte → rất chậm với 1 MB).
"""
import ctypes
import ctypes.util
import glob
import logging
import os
import sys

__log__ = logging.getLogger(__name__)
LOADED_FROM = None


def _candidates():
    dirs = []
    for modname in ("_ssl", "_hashlib"):
        try:
            mod = __import__(modname)
            f = getattr(mod, "__file__", None)
            if f:
                dirs.append(os.path.dirname(f))
        except Exception:  # noqa: BLE001
            pass
    for d in (getattr(sys, "_MEIPASS", None), sys.prefix, os.path.join(sys.prefix, "DLLs"),
              os.path.dirname(sys.executable or ""), os.getcwd()):
        if d:
            dirs.append(d)
    # Kodi Windows: <thư mục cài Kodi>\system\python\DLLs ; exe ở <thư mục cài Kodi>
    exe_dir = os.path.dirname(sys.executable or "")
    dirs += [os.path.join(exe_dir, "system", "python", "DLLs"), os.path.join(exe_dir, "system", "python")]
    names = []
    seen = set()
    for d in dirs:
        if not d or d in seen or not os.path.isdir(d):
            continue
        seen.add(d)
        for pat in ("libcrypto*.dll", "libcrypto*.so*", "libcrypto*.dylib"):
            names += sorted(glob.glob(os.path.join(d, pat)), reverse=True)
    for n in ("crypto", "libcrypto", "libcrypto-3-x64", "libcrypto-1_1-x64", "libcrypto-3", "libcrypto-1_1"):
        try:
            found = ctypes.util.find_library(n)
        except Exception:  # noqa: BLE001 – Python 3.8 trên Linux có thể ném FileNotFoundError
            found = None
        if found:
            names.append(found)
    names += ["libcrypto.so.3", "libcrypto.so.1.1", "libcrypto.so"]
    return names


def _load():
    global LOADED_FROM
    for name in _candidates():
        try:
            lib = ctypes.CDLL(name)
            lib.AES_ige_encrypt  # noqa: B018 – phải có hàm này
            lib.AES_set_decrypt_key  # noqa: B018
            LOADED_FROM = name
            return lib
        except (OSError, AttributeError):
            continue
    return None


_lib = _load()

if not _lib:
    __log__.info("libcrypto not found, falling back to slow Python AES")
    decrypt_ige = None
    encrypt_ige = None
else:
    AES_ENCRYPT = 1
    AES_DECRYPT = 0

    class AES_KEY(ctypes.Structure):
        _fields_ = [("rd_key", ctypes.c_uint32 * 60), ("rounds", ctypes.c_uint)]

    _lib.AES_set_encrypt_key.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(AES_KEY)]
    _lib.AES_set_decrypt_key.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(AES_KEY)]
    _lib.AES_ige_encrypt.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t,
                                     ctypes.POINTER(AES_KEY), ctypes.c_void_p, ctypes.c_int]
    _lib.AES_ige_encrypt.restype = None

    def _ige(data, key, iv, enc):
        data = bytes(data)
        k = AES_KEY()
        if enc:
            _lib.AES_set_encrypt_key(bytes(key), 8 * len(key), ctypes.byref(k))
        else:
            _lib.AES_set_decrypt_key(bytes(key), 8 * len(key), ctypes.byref(k))
        out = ctypes.create_string_buffer(len(data))
        ivbuf = ctypes.create_string_buffer(bytes(iv), len(iv))  # OpenSSL sửa iv tại chỗ
        _lib.AES_ige_encrypt(data, out, len(data), ctypes.byref(k), ivbuf,
                             AES_ENCRYPT if enc else AES_DECRYPT)
        return out.raw

    def decrypt_ige(cipher_text, key, iv):
        return _ige(cipher_text, key, iv, False)

    def encrypt_ige(plain_text, key, iv):
        return _ige(plain_text, key, iv, True)
