"""Parollarni xavfsiz saqlash (PBKDF2-SHA256, faqat standart kutubxona)."""
import hashlib
import hmac
import secrets

_ITERATIONS = 260_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def password_signature(stored_hash: str) -> str:
    """Sessiyaga yoziladi: parol o'zgarsa, eski sessiyalar avtomatik bekor bo'ladi."""
    return hashlib.sha256(stored_hash.encode("utf-8")).hexdigest()[:20]


DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
