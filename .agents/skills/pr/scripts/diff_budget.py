#!/usr/bin/env python3
"""Fit a unified PR diff into the reviewer's prompt budget.

review_with_opus.sh pipes the whole prompt into `claude` over stdin, and the
CLI refuses anything over 10 MB ("piped stdin input exceeds 10MB"). Generated
single-file builds blow past that: realRoc/dsh-screensaver#29 changed 5.5 KB of
source and ~12 MB of `themes/*/index.html` with inline base64 assets, so every
attempt failed the same way and the SHA was never reviewed. A prompt that size
would not fit the model's context either, so passing it some other way would
not help.

Each per-file section of the diff (from one `diff --git` header to the next) is
handled in this order:

1. --exclude GLOB: generated files the caller asked to leave out entirely. They
   are dropped from the diff and from the changed-file list.
2. --omit-list FILE: paths to leave out of the diff (a list written by an
   earlier run, so the whole-function diff omits the same files as gh's diff).
3. --max-file-bytes: only when the diff is over --max-total-bytes (or no total
   is given), every file whose diff section is bigger than this is left out
   first. Generated bundles are usually those, and dropping them all keeps the
   hand-written files whole.
4. --max-total-bytes: while the diff is still bigger than this, the largest
   remaining section is left out.

Files left out by 2-4 stay in the changed-file list: they are still part of the
review, and the reviewer can read them in its checkout. --omitted-out lists
them as "<bytes>\\t<path>" so the prompt and the posted comment can name them.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import sys
from pathlib import Path

_HEADER = b"diff --git "
_PLAIN = re.compile(rb"^diff --git a/(.*) b/(.*)$")
_QUOTED = re.compile(rb'^diff --git "?a/(.*?)"? "?b/(.*?)"?$')


def _decode(raw: bytes) -> str:
    return raw.decode("utf-8", errors="surrogateescape")


def split_sections(data: bytes) -> tuple[bytes, list[tuple[str, str, bytes]]]:
    """Split a unified diff into (preamble, [(old_path, new_path, section_bytes)]).

    Every `diff --git ` line starts a section, even one whose paths cannot be
    parsed, so one file's size is never charged to the file before it.
    """
    preamble = b""
    sections: list[tuple[str, str, bytes]] = []
    current: list[bytes] | None = None
    paths = ("", "")
    for line in data.splitlines(keepends=True):
        if line.startswith(_HEADER):
            if current is not None:
                sections.append((paths[0], paths[1], b"".join(current)))
            header = line.rstrip(b"\r\n")
            match = _PLAIN.match(header) or _QUOTED.match(header)
            if match:
                paths = (_decode(match.group(1)), _decode(match.group(2)))
            else:
                rest = _decode(header[len(_HEADER):])
                paths = (rest, rest)
            current = [line]
        elif current is None:
            preamble += line
        else:
            current.append(line)
    if current is not None:
        sections.append((paths[0], paths[1], b"".join(current)))
    return preamble, sections


def _read_omit_list(path: Path) -> set[str]:
    out: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
        if not line.strip():
            continue
        _, sep, name = line.partition("\t")
        out.add(name if sep else line)
    return out


def apply_budget(
    data: bytes,
    *,
    exclude_globs: list[str],
    omit_paths: set[str],
    max_file_bytes: int | None,
    max_total_bytes: int | None,
) -> tuple[bytes, list[str], list[tuple[int, str]]]:
    """Return (trimmed diff, excluded paths, [(bytes, path)] left out of the diff)."""
    preamble, sections = split_sections(data)

    def excluded(path: str) -> bool:
        return any(fnmatch.fnmatchcase(path, glob) for glob in exclude_globs)

    kept: list[tuple[str, bytes]] = []
    excluded_paths: list[str] = []
    omitted: list[tuple[int, str]] = []
    for old, new, section in sections:
        if excluded(old) or excluded(new):
            excluded_paths.append(new)
        elif old in omit_paths or new in omit_paths:
            omitted.append((len(section), new))
        else:
            kept.append((new, section))

    total = len(preamble) + sum(len(section) for _, section in kept)
    # The per-file cap only applies once the diff is over budget: a PR that fits
    # keeps every line in view, however big one of its files is.
    if max_file_bytes is not None and (max_total_bytes is None or total > max_total_bytes):
        for index, (name, section) in enumerate(kept):
            if len(section) > max_file_bytes:
                omitted.append((len(section), name))
                total -= len(section)
                kept[index] = (name, b"")
        kept = [(name, section) for name, section in kept if section]

    if max_total_bytes is not None:
        # Largest first: one generated bundle usually accounts for the excess, and
        # leaving it out keeps every hand-written file in view.
        for index in sorted(range(len(kept)), key=lambda i: len(kept[i][1]), reverse=True):
            if total <= max_total_bytes:
                break
            name, section = kept[index]
            omitted.append((len(section), name))
            total -= len(section)
            kept[index] = (name, b"")
        kept = [(name, section) for name, section in kept if section]

    trimmed = preamble + b"".join(section for _, section in kept)
    return trimmed, excluded_paths, omitted


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--diff", required=True, type=Path, help="unified diff, rewritten in place")
    parser.add_argument("--changed-files", type=Path, help="changed-file list; --exclude matches are removed")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    parser.add_argument("--omit-list", type=Path, help="paths to leave out of the diff (<bytes>\\t<path> lines)")
    parser.add_argument("--max-file-bytes", type=_positive)
    parser.add_argument("--max-total-bytes", type=_positive)
    parser.add_argument("--excluded-out", type=Path)
    parser.add_argument("--omitted-out", type=Path)
    args = parser.parse_args()

    try:
        omit_paths = _read_omit_list(args.omit_list) if args.omit_list else set()
        trimmed, excluded_paths, omitted = apply_budget(
            args.diff.read_bytes(),
            exclude_globs=args.exclude,
            omit_paths=omit_paths,
            max_file_bytes=args.max_file_bytes,
            max_total_bytes=args.max_total_bytes,
        )
        args.diff.write_bytes(trimmed)
        if args.changed_files and args.exclude:
            files = [
                p for p in args.changed_files.read_text(encoding="utf-8").splitlines()
                if p and not any(fnmatch.fnmatchcase(p, g) for g in args.exclude)
            ]
            args.changed_files.write_text("\n".join(files) + ("\n" if files else ""), encoding="utf-8")
        if args.excluded_out:
            args.excluded_out.write_text(
                "".join(f"{p}\n" for p in excluded_paths), encoding="utf-8", errors="surrogateescape"
            )
        if args.omitted_out:
            args.omitted_out.write_text(
                "".join(f"{size}\t{p}\n" for size, p in omitted), encoding="utf-8", errors="surrogateescape"
            )
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
