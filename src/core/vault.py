"""
DeniableVault file format and operations.

VAULT FILE LAYOUT
─────────────────
  [  0 :  32 ]  kdf_salt       — shared Argon2id salt for both compartments
  [ 32 :  44 ]  outer_nonce    — AES-GCM nonce for outer section
  [ 44 :  56 ]  hidden_nonce   — AES-GCM nonce for hidden section
  [ 56 :  64 ]  random bytes   — filler, keeps header uniformly opaque

  [ 64 : 64+S ]          outer section  (S bytes)
  [ 64+S : 64+2S ]       hidden section (S bytes)

  where S = (vault_file_size - 64) // 2

SECTION CONTENTS (after AES-256-GCM decryption)
────────────────────────────────────────────────
  [ 0 : 4 ]        zip_data_length  (uint32, big-endian)
  [ 4 : 4+L ]      zip_data         (DEFLATE-compressed archive of files)
  [ 4+L : S-16 ]   random padding   (indistinguishable from ciphertext without the key)

  The GCM tag (16 bytes) is appended to the ciphertext by the library
  and consumed during decryption — it never appears in the plaintext.

HOW PLAUSIBLE DENIABILITY WORKS
────────────────────────────────
  Both sections are AES-256-GCM ciphertext — indistinguishable from random bytes
  without the correct key. The vault header contains no magic number, version
  field, or compartment count. An observer cannot determine whether the file has
  one compartment or two, or even that it is a vault at all.

  Opening: derive key from provided password → try outer section → if GCM tag
  fails, try hidden section → if both fail, wrong password. The app never reveals
  which section was opened.
"""
import io
import os
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .crypto import derive_key, encrypt, decrypt, SALT_LEN, NONCE_LEN, TAG_LEN, random_bytes

HEADER_SIZE = 64

_SALT_SLICE  = slice(0,  32)
_ONONCE_SLICE = slice(32, 44)
_HNONCE_SLICE = slice(44, 56)

VAULT_SIZES: dict[str, int] = {
    "5 MB":   5   * 1024 * 1024,
    "10 MB":  10  * 1024 * 1024,
    "50 MB":  50  * 1024 * 1024,
    "100 MB": 100 * 1024 * 1024,
    "500 MB": 500 * 1024 * 1024,
    "1 GB":   1   * 1024 * 1024 * 1024,
}


def max_bytes_for_size(vault_size: int) -> int:
    """Maximum raw file bytes storable per compartment for a given vault size."""
    section = (vault_size - HEADER_SIZE) // 2
    # section = ciphertext + TAG, payload = ciphertext = zip_len_prefix(4) + zip + padding
    return section - TAG_LEN - 4


@dataclass
class OpenResult:
    success: bool
    compartment: str        # "outer" or "hidden"
    files: list[str]        # filenames inside the vault
    error: Optional[str]    = None
    _plaintext: bytes       = field(default=b"", repr=False)


def create_vault(
    path: str,
    vault_size: int,
    outer_files: list[str],
    hidden_files: list[str],
    pw_outer: str,
    pw_hidden: str,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> None:
    """
    Creates a new vault at `path`. Overwrites if the file already exists.

    Raises ValueError if files exceed vault capacity.
    Raises OSError on disk write failures.
    """
    def _p(pct: float, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    # Ensure section_size is a whole number (vault_size - 64 must be even)
    if (vault_size - HEADER_SIZE) % 2 != 0:
        vault_size -= 1
    section_size = (vault_size - HEADER_SIZE) // 2
    max_data = section_size - TAG_LEN - 4   # available bytes for actual zip data

    if max_data <= 0:
        raise ValueError("Vault size is too small.")

    # ── Header components ──────────────────────────────────────────────────
    salt         = random_bytes(SALT_LEN)
    outer_nonce  = random_bytes(NONCE_LEN)
    hidden_nonce = random_bytes(NONCE_LEN)
    hdr_pad      = random_bytes(8)

    # ── Key derivation ─────────────────────────────────────────────────────
    _p(0.04, "Deriving outer key  (Argon2id, ~1 s)…")
    outer_key = derive_key(pw_outer, salt)

    _p(0.20, "Deriving hidden key  (Argon2id, ~1 s)…")
    hidden_key = derive_key(pw_hidden, salt)

    # ── Pack files ─────────────────────────────────────────────────────────
    _p(0.34, "Packing outer compartment…")
    outer_zip = _pack_zip(outer_files)

    _p(0.46, "Packing hidden compartment…")
    hidden_zip = _pack_zip(hidden_files)

    # ── Size checks ────────────────────────────────────────────────────────
    if len(outer_zip) > max_data:
        raise ValueError(
            f"Outer files are too large after compression "
            f"({_fmt(len(outer_zip))} > {_fmt(max_data)} available). "
            "Choose a larger vault size or remove some files."
        )
    if len(hidden_zip) > max_data:
        raise ValueError(
            f"Hidden files are too large after compression "
            f"({_fmt(len(hidden_zip))} > {_fmt(max_data)} available). "
            "Choose a larger vault size or remove some files."
        )

    # ── Build plaintext payloads ───────────────────────────────────────────
    # Format: zip_len(4 BE) + zip_data + random_padding → total = max_data + 4
    def _payload(zip_bytes: bytes) -> bytes:
        prefix  = len(zip_bytes).to_bytes(4, "big")
        padding = random_bytes(max_data - len(zip_bytes))
        return prefix + zip_bytes + padding

    outer_payload  = _payload(outer_zip)
    hidden_payload = _payload(hidden_zip)
    # Each payload is exactly (section_size - TAG_LEN) bytes

    # ── Encrypt ────────────────────────────────────────────────────────────
    _p(0.58, "Encrypting outer compartment…")
    outer_ct = encrypt(outer_key, outer_nonce, outer_payload)

    _p(0.74, "Encrypting hidden compartment…")
    hidden_ct = encrypt(hidden_key, hidden_nonce, hidden_payload)

    assert len(outer_ct) == section_size
    assert len(hidden_ct) == section_size

    # ── Write to disk ──────────────────────────────────────────────────────
    _p(0.88, "Writing vault…")
    with open(path, "wb") as f:
        f.write(salt)          # [0:32]
        f.write(outer_nonce)   # [32:44]
        f.write(hidden_nonce)  # [44:56]
        f.write(hdr_pad)       # [56:64]
        f.write(outer_ct)      # outer section
        f.write(hidden_ct)     # hidden section

    _p(1.0, "Vault created successfully.")


def open_vault(path: str, password: str) -> OpenResult:
    """
    Attempts to open the vault with `password`.
    Tries outer compartment first, then hidden. Returns an OpenResult in both cases.
    Raises nothing — all errors are captured in OpenResult.error.
    """
    try:
        data = Path(path).read_bytes()
    except Exception as exc:
        return OpenResult(False, "", [], error=str(exc))

    if len(data) < HEADER_SIZE + 2 * (TAG_LEN + 4):
        return OpenResult(False, "", [], error="File is too small to be a valid vault.")

    section_size = (len(data) - HEADER_SIZE) // 2

    salt         = data[_SALT_SLICE]
    outer_nonce  = data[_ONONCE_SLICE]
    hidden_nonce = data[_HNONCE_SLICE]

    outer_ct  = data[HEADER_SIZE             : HEADER_SIZE + section_size]
    hidden_ct = data[HEADER_SIZE + section_size : HEADER_SIZE + 2 * section_size]

    key = derive_key(password, salt)

    # Try outer first — if authentication succeeds, that's our compartment.
    outer_pt = decrypt(key, outer_nonce, outer_ct)
    if outer_pt is not None:
        return OpenResult(True, "outer", _list_payload(outer_pt), _plaintext=outer_pt)

    # Outer failed — try hidden.
    hidden_pt = decrypt(key, hidden_nonce, hidden_ct)
    if hidden_pt is not None:
        return OpenResult(True, "hidden", _list_payload(hidden_pt), _plaintext=hidden_pt)

    return OpenResult(False, "", [], error="Incorrect password or corrupted vault.")


def extract_files(result: OpenResult, output_dir: str) -> list[str]:
    """
    Extracts all files from a successfully opened vault to `output_dir`.
    Returns a list of extracted file paths.
    """
    if not result.success or not result._plaintext:
        raise ValueError("Cannot extract from a failed open result.")

    zip_len  = int.from_bytes(result._plaintext[:4], "big")
    zip_data = result._plaintext[4 : 4 + zip_len]

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    buf       = io.BytesIO(zip_data)
    extracted = []

    with zipfile.ZipFile(buf, "r") as zf:
        zf.extractall(output_dir)
        extracted = [str(Path(output_dir) / name) for name in zf.namelist()]

    return extracted


# ── Internal helpers ───────────────────────────────────────────────────────

def _pack_zip(file_paths: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fp in file_paths:
            p = Path(fp)
            if p.is_file():
                zf.write(str(p), p.name)
    return buf.getvalue()


def _list_payload(plaintext: bytes) -> list[str]:
    try:
        zip_len  = int.from_bytes(plaintext[:4], "big")
        zip_data = plaintext[4 : 4 + zip_len]
        buf = io.BytesIO(zip_data)
        with zipfile.ZipFile(buf, "r") as zf:
            return zf.namelist()
    except Exception:
        return []


def _fmt(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 ** 2:
        return f"{n/1024:.1f} KB"
    return f"{n/1024**2:.1f} MB"
