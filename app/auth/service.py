from __future__ import annotations

import hmac

from werkzeug.security import check_password_hash


class AuthService:
    def __init__(self, username: str, password_hash: str) -> None:
        self.username = username
        self.password_hash = password_hash

    def authenticate(self, username: str, password: str) -> bool:
        username_ok = hmac.compare_digest(username, self.username)
        try:
            password_ok = check_password_hash(self.password_hash, password)
        except (TypeError, ValueError):
            password_ok = False
        return username_ok and password_ok
