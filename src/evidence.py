"""Independent file checks for the reviewer. Only inspect nominated outputs."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat


LIST_PREFIX = re.compile(r"^(?:[-*+•]\s+|\d+[.)]\s+)")
FILE_LINE = re.compile(r"^(?:\*\*|`)?DUO_FILE(?:\*\*|`)?\s*[:：](?:\*\*|`(?=\s))?\s*(.+)$")


def nominated(delivery):
    for line in delivery.splitlines():
        line = LIST_PREFIX.sub("", line.strip())
        if line.startswith("`DUO_FILE:") and line.endswith("`"):
            line = line[1:-1]
        match = FILE_LINE.fullmatch(line)
        if match:
            name = match[1].strip()
            if len(name) >= 2 and name[0] == name[-1] == "`":
                name = name[1:-1]
            yield name


@contextmanager
def open_output(base, rel):
    # Let the volume resolve spelling/case, but never follow a symlink at any
    # component, even if a file is swapped between lookup and open.
    flags = os.O_RDONLY | os.O_NOFOLLOW
    parent = os.open(base, flags | os.O_DIRECTORY)
    try:
        for part in rel.parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(rel.name, flags | os.O_NONBLOCK, dir_fd=parent)
    finally:
        os.close(parent)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("不是普通文件")
        yield f


def checks(folder, delivery, request, extras=()):
    roots = [Path(folder).resolve(), *map(Path, extras)]
    names = set(nominated(delivery))
    entries = list(roots[0].iterdir())
    names.update(p.name for p in entries if p.name in request and p.name in delivery)
    records = []
    for name in sorted(names):
        rel = Path(name)
        if not rel.parts or ".." in rel.parts:
            continue
        base = roots[0]
        if rel.is_absolute():
            base = next((root for root in roots if rel.is_relative_to(root)), None)
            if base is None:
                continue
            rel = rel.relative_to(base)
        try:
            h = hashlib.sha256()
            size = 0
            last = b""
            with open_output(base, rel) as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    size += len(block)
                    h.update(block)
                    last = block
            info = {"file": name, "bytes": size, "sha256": h.hexdigest(),
                    "endsWithLF": last.endswith(b"\n")}
            if size <= 128 and name in request:
                info["hex"] = last.hex()
            records.append(info)
        except (OSError, RuntimeError, ValueError):
            continue
    return json.dumps({"topLevelEntriesIncludingHidden": len(entries), "verifiedFiles": records},
                      ensure_ascii=False)
