"""Replace a named Markdown section without rewriting the rest of the file."""

from __future__ import annotations
import argparse
from contextlib import contextmanager
import difflib
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile


class Conflict(ValueError):
    """The document has changed or cannot be safely merged."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


KEY = r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}"
BEGIN = re.compile(rf"<!-- guard:({KEY}) sha256=([0-9a-f]{{64}}) -->")
END = re.compile(rf"<!-- /guard:({KEY}) -->")
RESERVED = re.compile(r"<!--\s*/?\s*guard\s*:", re.I)


def sections(text):
    """Index whole-line regions. Reject damaged, repeated or nested markers."""
    spans = {}
    pending = None
    offset = 0
    for line in text.splitlines(keepends=True):
        raw = line.rstrip("\r\n")
        if RESERVED.search(raw):
            a, b = BEGIN.fullmatch(raw), END.fullmatch(raw)
            if a and not pending and a[1] not in spans:
                pending = (a[1], a[2], offset, offset + len(line))
            elif b and pending and pending[0] == b[1]:
                name, expected, start, body = pending
                spans[name] = (start, offset + len(raw), expected, text[body:offset])
                pending = None
            else:
                raise Conflict("Malformed, nested or duplicate guard marker")
        offset += len(line)
    if pending:
        raise Conflict("Missing closing marker")
    return spans


def merge(
    document: bytes, name: str, replacement: str, *, create: bool = False
) -> bytes:
    if not re.fullmatch(KEY, name):
        raise ValueError("Invalid section name")
    if RESERVED.search(replacement) or not replacement.strip():
        raise ValueError("Empty text or reserved marker")
    bom = b"\xef\xbb\xbf" if document.startswith(b"\xef\xbb\xbf") else b""
    text = document[len(bom) :].decode("utf-8")
    spans = sections(text)
    newline = "\r\n" if "\r\n" in text else "\n"
    body = (
        replacement.replace("\r\n", "\n")
        .replace("\r", "\n")
        .rstrip("\n")
        .replace("\n", newline)
        + newline
    )
    stamp = digest(body.encode())
    block = f"<!-- guard:{name} sha256={stamp} -->{newline}{body}<!-- /guard:{name} -->"
    if name in spans:
        start, end, expected, prior = spans[name]
        if digest(prior.encode()) != expected:
            raise Conflict(
                "Manual edit inside target. Compare and merge it before updating."
            )
        text = text[:start] + block + text[end:]
    elif create:
        gap = (
            ""
            if not text or text.endswith(newline * 2)
            else (newline if text.endswith(newline) else newline * 2)
        )
        text += gap + block + newline
    else:
        raise Conflict("Section missing. Use --create to append a new section.")
    return bom + text.encode()


def load(path):
    if path.is_symlink() or not path.is_file():
        raise Conflict("Expected a regular file, not a symlink")
    return path.read_bytes()


@contextmanager
def lock(path):
    lockfile = path.with_name(f".{path.name}.guard-lock")
    try:
        fd = os.open(lockfile, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise Conflict("Another update is running or the lock is stale")
    os.close(fd)
    try:
        yield
    finally:
        lockfile.unlink(missing_ok=True)


def commit(path: Path, before: bytes, after: bytes):
    """Serialize cooperating writers. Keep a private, uniquely named backup."""
    with lock(path):
        if load(path) != before:
            raise Conflict("Document changed since preview")
        if before == after:
            return None
        if path.stat().st_nlink != 1:
            raise Conflict("Refusing to replace a hard-linked file")
        prefix = f".{path.name}.guard-"
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=prefix, suffix=".bak", delete=False
        ) as backup:
            backup.write(before)
            backup.flush()
            os.fsync(backup.fileno())
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=prefix, delete=False
        ) as fp:
            staged = Path(fp.name)
        try:
            with staged.open("wb") as fp:
                fp.write(after)
                fp.flush()
                os.fsync(fp.fileno())
            staged.chmod(stat.S_IMODE(path.stat().st_mode) & 0o777)
            if load(path) != before:
                raise Conflict("Another program edited the document")
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)
        return Path(backup.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path)
    parser.add_argument("--section", default="summary")
    parser.add_argument(
        "--create", action="store_true", help="Append if the section is missing"
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--from", type=Path, dest="fragment", help="UTF-8 section body")
    src.add_argument(
        "--restore",
        type=Path,
        help="Restore a whole-file backup, including manual text",
    )
    parser.add_argument("--write", action="store_true", help="Actually modify the file")
    opt = parser.parse_args()
    doc = opt.document
    try:
        old = load(doc)
        if opt.restore:
            b = opt.restore
            if (
                opt.create
                or b.parent.resolve() != doc.parent.resolve()
                or not b.name.startswith(f".{doc.name}.guard-")
                or b.suffix != ".bak"
            ):
                raise Conflict("Use a matching backup from the same directory")
            new = load(b)
            new.decode("utf8")
        else:
            if doc.samefile(opt.fragment):
                raise Conflict("Use a separate fragment")
            new = merge(
                old,
                opt.section,
                load(opt.fragment).decode("utf-8-sig"),
                create=opt.create,
            )
        if new == old:
            print("Unchanged")
        elif opt.write:
            print("Updated. Backup:", commit(doc, old, new))
        else:
            print(
                "\n".join(
                    difflib.unified_diff(
                        old.decode().splitlines(),
                        new.decode().splitlines(),
                        doc.name,
                        "preview",
                        lineterm="",
                    )
                )
            )
            print("Preview only. Use --write to apply.")
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
