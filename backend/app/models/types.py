import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import JSON, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

from app.core.config import settings

logger = logging.getLogger(__name__)
_ENC_PREFIX = "enc:v1:"


def _get_fernet() -> Fernet:
    raw_key = (settings.app_encryption_key or "threads-core-default-key").encode("utf-8")
    derived = base64.urlsafe_b64encode(hashlib.sha256(raw_key).digest())
    return Fernet(derived)


class JSONBCompat(TypeDecorator):
    """Uses PostgreSQL JSONB in production and falls back to generic JSON on SQLite."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())


class EncryptedText(TypeDecorator):
    """Transparent Fernet (AES-128-CBC + HMAC-SHA256) encryption for sensitive DB columns.
    Backwards-compatible with legacy plaintext rows (decrypted only when prefixed with 'enc:v1:')."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return value
        text = str(value)
        if text.startswith(_ENC_PREFIX):
            return text
        token = _get_fernet().encrypt(text.encode("utf-8")).decode("ascii")
        return f"{_ENC_PREFIX}{token}"

    def process_result_value(self, value, dialect):
        if value is None or value == "":
            return value
        text = str(value)
        if not text.startswith(_ENC_PREFIX):
            return text
        cipher = text[len(_ENC_PREFIX) :]
        try:
            return _get_fernet().decrypt(cipher.encode("ascii")).decode("utf-8")
        except InvalidToken:
            logger.warning(
                "EncryptedText decryption failed (InvalidToken) — check APP_ENCRYPTION_KEY consistency or data integrity."
            )
            return ""
