# arjunpogaku.github.io
## Private manuscript tracker (`/private/papers/`)

An encrypted, password-protected view of the "Papers" tab of the papers Google Sheet.
Only the encrypted `private/papers/data.bin` is committed; the plain CSV stays in the
git-ignored `private-data/` folder.

To refresh it:

1. In the sheet, open the **Papers** tab and choose File > Download > Comma-separated values.
2. Save it as `private-data/papers.csv`.
3. Run `python scripts/build_tracker.py` and enter the passphrase (16+ characters). Needs `pip install cryptography`.
4. Commit and push `private/papers/data.bin`.

Dropbox links are left out automatically; PDF links should be read-only OneDrive links.
Changing the passphrase just means rebuilding with a new one; browsers that saved the old
one will ask again.
