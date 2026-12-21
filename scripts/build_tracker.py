#!/usr/bin/env python3
"""
Builds the private manuscript tracker at /private/papers/.

Input:  private-data/papers.csv  -- the "Papers" tab of the Google Sheet,
        downloaded with File > Download > Comma-separated values.
        This folder is git-ignored: the plain data never leaves this machine.
Output: private/papers/data.bin  -- the same rows, encrypted. Safe to commit.

Encryption matches what the page decrypts in the browser:
  key  = PBKDF2-HMAC-SHA256(password, random 16-byte salt, 600,000 rounds) -> 32 bytes
  file = salt (16) | iv (12) | AES-256-GCM(JSON, additional data "papers-tracker-v1")

The repo is public, so the encrypted file is public too. Use a long passphrase
(four or more random words); a short password can be guessed offline.

Usage:
  python scripts/build_tracker.py                 # asks for the password twice
  TRACKER_PASSWORD=... python scripts/build_tracker.py
  python scripts/build_tracker.py --csv path/to/other.csv

Needs: pip install cryptography
"""
import argparse
import csv
import datetime
import getpass
import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = ROOT / "private-data" / "papers.csv"
OUT = ROOT / "private" / "papers" / "data.bin"
ITERATIONS = 600_000
AAD = b"papers-tracker-v1"
MIN_PASSWORD_LENGTH = 16

# Links to these hosts are dropped from the page (the PDFs are moving to OneDrive).
BLOCKED_LINK_HOSTS = ("dropbox.com",)

# Sheet header -> field name. Matching ignores case and surrounding spaces.
COLUMNS = {
    "paper title": "title",
    "venue": "venue",
    "submission / pub date": "date",
    "last update": "updated",
    "status": "status",
    "review notes": "notes",
    "access link": "link",
    "paper pdf": "pdf",
    "overleaf link": "overleaf",
}
LINK_FIELDS = ("link", "pdf", "overleaf")


def parse_date(text):
    """Sheet dates look like '14 Dec 2026'. Returns ISO 'YYYY-MM-DD' or ''."""
    text = (text or "").strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def clean_link(url):
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return ""
    if any(host in url.lower() for host in BLOCKED_LINK_HOSTS):
        return ""
    return url


def read_rows(csv_path):
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            sys.exit(f"{csv_path} is empty.")
        index = {}
        for i, name in enumerate(header):
            key = COLUMNS.get(name.strip().lower())
            if key:
                index[key] = i
        missing = {"title", "status"} - index.keys()
        if missing:
            sys.exit(f"{csv_path} has no column for: {', '.join(sorted(missing))}. "
                     "Download the 'Papers' tab, not the dashboard.")

        rows, dropped = [], 0
        for raw in reader:
            get = lambda k: raw[index[k]].strip() if k in index and index[k] < len(raw) else ""
            if not get("title"):
                continue
            row = {
                "title": get("title"),
                "venue": get("venue"),
                "date": parse_date(get("date")),
                "updated": parse_date(get("updated")),
                "status": get("status"),
                "notes": get("notes"),
            }
            for k in LINK_FIELDS:
                original = get(k)
                row[k] = clean_link(original)
                if original and not row[k]:
                    dropped += 1
            rows.append(row)
        return rows, dropped


def ask_password():
    pw = os.environ.get("TRACKER_PASSWORD")
    if pw is None:
        pw = getpass.getpass("Tracker password: ")
        if getpass.getpass("Same password again: ") != pw:
            sys.exit("The two passwords do not match. Nothing was written.")
    if len(pw) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Use a password of at least {MIN_PASSWORD_LENGTH} characters "
                 "(a few random words works well). Nothing was written.")
    return pw


def encrypt(payload: bytes, password: str) -> bytes:
    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt,
                     iterations=ITERATIONS).derive(password.encode("utf-8"))
    return salt + iv + AESGCM(key).encrypt(iv, payload, AAD)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = ap.parse_args()
    if not args.csv.exists():
        sys.exit(f"No CSV at {args.csv}. Download the sheet's 'Papers' tab as CSV and save it there.")

    rows, dropped = read_rows(args.csv)
    data = {
        "built": datetime.date.today().isoformat(),
        "iterations": ITERATIONS,
        "papers": rows,
    }
    blob = encrypt(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), ask_password())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(blob)
    print(f"Encrypted {len(rows)} papers into {OUT.relative_to(ROOT)} ({len(blob):,} bytes).")
    if dropped:
        print(f"Left out {dropped} link(s) that were not web links or point to Dropbox.")


if __name__ == "__main__":
    main()
