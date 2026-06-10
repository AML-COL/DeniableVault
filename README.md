# DeniableVault

**Two keys. One vault. Zero evidence.**

A single `.vault` file holds two independent encrypted compartments. Each compartment has its own password and its own files. The vault header contains no magic bytes, no version number, no compartment count — it is indistinguishable from random data without a correct password.

If you are compelled to reveal a password, you hand over the outer compartment password. It opens and shows plausible decoy content. The existence of the hidden compartment cannot be cryptographically proven.

> Download the `.exe` from [Releases](https://github.com/AML-COL/DeniableVault/releases) — no installation required.

---

## How it works

```
┌─────────────────────── vault.vault ──────────────────────────┐
│  Header (64 bytes — uniform random, no magic bytes)          │
│    KDF salt · outer nonce · hidden nonce · random filler     │
├──────────────────────────────────────────────────────────────┤
│  Outer section  (AES-256-GCM ciphertext)                     │
│    decoy files, compressed + random-padded + encrypted       │
├──────────────────────────────────────────────────────────────┤
│  Hidden section  (AES-256-GCM ciphertext)                    │
│    real files, compressed + random-padded + encrypted        │
└──────────────────────────────────────────────────────────────┘
```

Opening: the app derives a key from the provided password via Argon2id, then tries to authenticate-decrypt the outer section. If the GCM tag fails, it tries the hidden section. If both fail, the password is wrong. The app never shows which section was opened — it just says "Compartment A" or "Compartment B."

---

## Security model

| Property | Detail |
|---|---|
| **Key derivation** | Argon2id — time=3, memory=64 MB, parallelism=4 |
| **Encryption** | AES-256-GCM — authenticated encryption, 128-bit tag |
| **Wrong-password detection** | GCM tag verification only — no checksum or reference data stored |
| **Padding** | Random bytes fill unused space — section size reveals nothing about actual data size |
| **Header** | No magic bytes, no compartment count, no version — looks like random data |
| **Nonces** | 12-byte, cryptographically random, unique per vault creation |

Both sections are the same size. An observer cannot determine which is "real" without both passwords.

---

## Features

- Create vaults with separate outer (decoy) and hidden (real) compartments
- Argon2id key derivation — ~1 second per attempt, resists brute force
- AES-256-GCM authenticated encryption — detects tampering
- Files are DEFLATE-compressed before encryption
- Random padding inside each section — size of actual data is hidden
- Cross-platform: Windows (`.exe`) and Linux (Python source)
- Dark UI built with CustomTkinter

---

## Limitations

**DeniableVault does not protect against:**

- **Filesystem timestamps** — the vault file's modification time updates on every write. This is visible on the filesystem.
- **Known-tool coercion** — if an adversary knows you use DeniableVault and has the outer password, they may apply legal pressure for the second password. Plausible deniability is a cryptographic property, not a legal one.
- **Memory forensics** — decrypted plaintext lives in RAM during open/extract operations and is not explicitly zeroed.
- **SSD wear-leveling** — vault file updates are not guaranteed to overwrite previous physical cells. Use full-disk encryption (BitLocker / LUKS) as a baseline.

---

## Installation

### Option A — Windows EXE (no Python required)
1. Download `DeniableVault.exe` from [Releases](https://github.com/AML-COL/DeniableVault/releases)
2. Run it — no installation, no admin required

### Option B — From source (Windows / Linux / macOS)
```bash
git clone https://github.com/AML-COL/DeniableVault
cd DeniableVault
python -m venv .venv

# Windows
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pythonw main.py

# Linux / macOS
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

### Build the EXE
```powershell
# Windows
.\build.bat

# Linux
chmod +x build_linux.sh && ./build_linux.sh
```

---

## Usage

**Creating a vault:**
1. Open the **Create** tab
2. Add decoy files to the **Outer Compartment** — files shown when under duress
3. Add real files to the **Hidden Compartment**
4. Set a different password for each compartment
5. Choose vault size and output path → **CREATE VAULT**

**Opening a vault:**
1. Open the **Open** tab
2. Select the `.vault` file
3. Enter your password → **UNLOCK**
4. The app opens whichever compartment your password belongs to
5. Choose an output folder → **EXTRACT ALL FILES**

---

## Project structure

```
DeniableVault/
├── main.py
├── assets/
│   └── icon.ico
├── src/
│   ├── core/
│   │   ├── crypto.py     # Argon2id KDF + AES-256-GCM encrypt/decrypt
│   │   └── vault.py      # Vault format: create, open, extract
│   └── ui/
│       └── app.py        # CustomTkinter GUI — Create, Open, About tabs
├── requirements.txt
├── build.bat             # Windows PyInstaller build
└── build_linux.sh        # Linux PyInstaller build
```

---

## Requirements

- Python 3.11+
- Windows 10/11 or Linux (tested on Ubuntu 22.04+)
- The `.exe` release requires no Python

---

## License

MIT © [AML-COL](https://github.com/AML-COL)
