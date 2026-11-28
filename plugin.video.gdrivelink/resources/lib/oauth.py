# -*- coding: utf-8 -*-
"""Đăng nhập Google (OAuth 2.0 cho ứng dụng desktop: loopback 127.0.0.1 + PKCE).

Dùng OAuth client loại "Desktop app" do người dùng tự tạo trong Google Cloud.
Token lưu ở token.json trong thư mục profile của addon. Không import xbmc.
"""
import base64
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPE = "https://www.googleapis.com/auth/drive"


TESTING_DAYS = 7  # app OAuth ở chế độ Testing: Google cho đăng nhập 7 ngày


class AuthError(Exception):
    pass


class AuthExpired(AuthError):
    """Refresh token hết hạn / bị thu hồi → cần đăng nhập lại."""


def pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def code_from_text(text):
    """Nhận cả URL trang 127.0.0.1 (đã chuyển hướng) lẫn mã code trần."""
    text = (text or "").strip()
    if not text:
        return None
    if "code=" in text:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(text).query or text.split("?", 1)[-1])
        return (qs.get("code") or [None])[0]
    return text


class LoopbackServer(object):
    """Máy chủ tạm ở 127.0.0.1 để nhận ?code=... sau khi người dùng đồng ý."""

    def __init__(self, expected_state):
        result = self.result = {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if (qs.get("state") or [""])[0] != expected_state:
                    body = "Sai state – hãy đăng nhập lại từ Kodi."
                elif qs.get("error"):
                    result["error"] = qs["error"][0]
                    body = "Bạn đã từ chối quyền truy cập. Có thể đóng trang này."
                elif qs.get("code"):
                    result["code"] = qs["code"][0]
                    body = "Đăng nhập xong! Quay lại Kodi, có thể đóng trang này."
                else:
                    body = "Thiếu mã đăng nhập."
                data = ("<html><meta charset='utf-8'><body style='font-family:sans-serif;"
                        "font-size:22px;padding:40px'>%s</body></html>" % body).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class OAuth(object):
    def __init__(self, token_path, client_id, client_secret, opener=None):
        self.token_path = token_path
        self.client_id = (client_id or "").strip()
        self.client_secret = (client_secret or "").strip()
        self.opener = opener or urllib.request.urlopen
        self._lock = threading.Lock()

    # ------------------------------------------------------------ storage
    def _load(self):
        try:
            with open(self.token_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (IOError, OSError, ValueError):
            return {}

    def _save(self, data):
        folder = os.path.dirname(self.token_path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = self.token_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.token_path)

    def configured(self):
        return bool(self.client_id and self.client_secret)

    def logged_in(self):
        return bool(self._load().get("refresh_token"))

    def email(self):
        return self._load().get("email", "")

    def set_email(self, email):
        data = self._load()
        data["email"] = email
        self._save(data)

    # ------------------------------------------------------------ flow
    def auth_url(self, redirect_uri, state, challenge):
        return AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })

    def _post(self, url, fields):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with self.opener(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8"))
            except ValueError:
                err = {}
            code = err.get("error", "")
            if code == "invalid_grant":
                raise AuthExpired("Phiên đăng nhập Google đã hết hạn hoặc bị thu hồi. Hãy đăng nhập lại. "
                                "(Nếu OAuth app đang ở chế độ Testing, Google chỉ giữ đăng nhập 7 ngày.)")
            if code == "invalid_client":
                raise AuthError("Client ID / Client secret không đúng.")
            raise AuthError("Google từ chối: %s %s" % (code, err.get("error_description", "")))
        except urllib.error.URLError as e:
            raise AuthError("Không kết nối được tới Google: %s" % e.reason)

    def exchange(self, code, redirect_uri, verifier):
        tok = self._post(TOKEN_URL, {
            "code": code, "client_id": self.client_id, "client_secret": self.client_secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier,
        })
        if not tok.get("refresh_token"):
            raise AuthError("Google không trả refresh token. Hãy thử đăng nhập lại.")
        tok["expiry"] = time.time() + int(tok.get("expires_in", 3600)) - 60
        tok["login_at"] = time.time()
        old = self._load()
        if old.get("email"):
            tok["email"] = old["email"]
        self._save(tok)
        return tok

    def days_left(self):
        """Số ngày còn lại trước khi Google bắt đăng nhập lại (chế độ Testing).

        None nếu không biết, hoặc token đã sống quá 7 ngày (tức app không ở Testing)."""
        data = self._load()
        if not data.get("login_at") or data.get("long_lived"):
            return None
        return TESTING_DAYS - (time.time() - data["login_at"]) / 86400.0

    def access_token(self, force=False):
        with self._lock:
            data = self._load()
            if not data.get("refresh_token"):
                raise AuthError("Chưa đăng nhập Google.")
            if not force and data.get("access_token") and time.time() < data.get("expiry", 0):
                return data["access_token"]
            tok = self._post(TOKEN_URL, {
                "client_id": self.client_id, "client_secret": self.client_secret,
                "refresh_token": data["refresh_token"], "grant_type": "refresh_token",
            })
            data["access_token"] = tok["access_token"]
            data["expiry"] = time.time() + int(tok.get("expires_in", 3600)) - 60
            if data.get("login_at") and time.time() - data["login_at"] > (TESTING_DAYS + 0.5) * 86400:
                data["long_lived"] = True  # vẫn làm mới được sau 7 ngày → không phải chế độ Testing
            self._save(data)
            return data["access_token"]

    def logout(self):
        data = self._load()
        if data.get("refresh_token"):
            try:
                self._post(REVOKE_URL, {"token": data["refresh_token"]})
            except AuthError:
                pass
        try:
            os.remove(self.token_path)
        except OSError:
            pass
