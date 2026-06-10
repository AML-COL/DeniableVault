"""
Key derivation and authenticated encryption core.

Argon2id — memory-hard KDF, recommended over bcrypt/PBKDF2 for new projects.
    Memory hardness makes GPU/ASIC brute-force impractical even with weak passwords.

AES-256-GCM — authenticated encryption with associated data (AEAD).
    The 128-bit authentication tag makes decryption failures deterministic:
    a wrong key produces an InvalidTag exception, not garbage plaintext.
    This is how the vault detects "wrong password" without storing any reference.
"""
import os
from argon2.low_level import hash_secret_raw, Type
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# These parameters target ~1–2 seconds on a modern CPU.
# Slowing down brute force: at 2s/attempt, 1M attempts = 23 days single-threaded.
_TIME_COST   = 3
_MEMORY_COST = 65536   # 64 MB RAM per hash
_PARALLELISM = 4
_KEY_LEN     = 32      # 256-bit key

SALT_LEN  = 32
NONCE_LEN = 12
TAG_LEN   = 16         # GCM authentication tag, always appended to ciphertext


def derive_key(password: str, salt: bytes) -> bytes:
    """Argon2id KDF. ~1s on modern hardware, 64 MB RAM."""
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=_TIME_COST,
        memory_cost=_MEMORY_COST,
        parallelism=_PARALLELISM,
        hash_len=_KEY_LEN,
        type=Type.ID,
    )


def encrypt(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    """
    AES-256-GCM encryption.
    Returns ciphertext + 16-byte authentication tag (same length as plaintext + 16).
    """
    return AESGCM(key).encrypt(nonce, plaintext, None)


def decrypt(key: bytes, nonce: bytes, ciphertext_and_tag: bytes) -> bytes | None:
    """
    AES-256-GCM decryption.
    Returns plaintext on success, None if authentication fails (wrong key or tampered data).
    Never raises — authentication failure is expected during compartment probing.
    """
    try:
        return AESGCM(key).decrypt(nonce, ciphertext_and_tag, None)
    except Exception:
        return None


def random_bytes(n: int) -> bytes:
    return os.urandom(n)
