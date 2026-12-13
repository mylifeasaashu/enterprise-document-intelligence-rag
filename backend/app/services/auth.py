import base64, hashlib, hmac, json, os, time

from app.core.config import Settings


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(calc, bytes.fromhex(digest))
    except ValueError:
        return False


def _sig(payload: str, key: str) -> str:
    return base64.urlsafe_b64encode(hmac.new(key.encode(), payload.encode(), hashlib.sha256).digest()).decode().rstrip("=")


def make_token(user_id: str, s: Settings) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"sub": user_id, "exp": int(time.time()) + s.token_ttl_minutes * 60}).encode()).decode().rstrip("=")
    return f"{body}.{_sig(body, s.secret_key)}"


def verify_token(token: str, s: Settings) -> str | None:
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(sig, _sig(body, s.secret_key)):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return data["sub"] if data["exp"] > time.time() else None
    except (ValueError, KeyError, json.JSONDecodeError):
        return None
