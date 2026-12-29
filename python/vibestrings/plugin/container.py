"""The file itself: named arrays that a C++ program can use where they lie, without parsing anything.

Little-endian. A header of 64 bytes, a table of 128 bytes per entry sorted by name, then the data, each array starting on a
multiple of 64 bytes, in C order. `cpp/adapters/InstrumentFile.h` reads the same layout; docs/PLUGIN_FILE.md describes it.

    header   magic (8 bytes), version u32, entries u32, size of the file u64, CRC-32 of all that follows the header u32, zeros
    entry    name (64 bytes, ends with a zero), type u32, dimensions u32, shape 4 x u64, offset u64, bytes u64, zeros
"""
from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path

import numpy as np

MAGIC = b"VibeStr\x1a"
VERSION = 1              # of the layout and of the meaning of the names: any change that an older reader would get wrong raises it
SUFFIX = ".vsinst"
FOLDER = Path(__file__).resolve().parents[3] / "instruments"      # where the exported instruments go, unless told otherwise
HEADER, ENTRY = struct.Struct("<8sIIQI36x"), struct.Struct("<64sII4QQQ8x")
ALIGN = 64
FLOAT, INTEGER, TEXT = 1, 2, 3
TYPES = {FLOAT: "<f8", INTEGER: "<i8", TEXT: "u1"}


class FileError(ValueError):
    """The file cannot be used; the message is for the person."""


def _packed(name, value):
    """(type, shape, bytes) of a number, a text or an array."""
    if isinstance(value, str):
        data = value.encode("utf-8")
        return TEXT, (len(data),), data
    x = np.asarray(value)
    if x.dtype.kind in "biu":
        kind = INTEGER
    elif x.dtype.kind == "f":
        kind = FLOAT
        if not np.all(np.isfinite(x)):
            raise FileError(f"{name} holds a number that is not finite")
    else:
        raise TypeError(f"{name}: no place in the file for {x.dtype}")
    if x.ndim > 4:
        raise TypeError(f"{name}: more than 4 dimensions")
    return kind, x.shape, x.astype(TYPES[kind]).tobytes()


def pack(entries):
    """Bytes of a file. entries: {name: number, text or array}. Equal arrays are stored once."""
    names = sorted(entries, key=lambda n: n.encode("ascii"))
    table, blocks, places = [], [], {}
    at = HEADER.size + ENTRY.size * len(names)
    for name in names:
        if not 0 < len(name) < 64:
            raise TypeError(f"{name!r}: a name has 1 to 63 characters")
        kind, shape, data = _packed(name, entries[name])
        if data not in places:
            gap = -at % ALIGN
            blocks += [bytes(gap), data]
            places[data] = at + gap
            at += gap + len(data)
        table.append(ENTRY.pack(name.encode("ascii"), kind, len(shape), *shape, *(0,) * (4 - len(shape)), places[data], len(data)))
    body = b"".join(table + blocks)
    return HEADER.pack(MAGIC, VERSION, len(names), HEADER.size + len(body), zlib.crc32(body)) + body


def unpack(data):
    """{name: array, or text}. FileError if anything is wrong. Numbers are arrays without dimensions."""
    if len(data) < HEADER.size or data[:8] != MAGIC:
        raise FileError("this is not an instrument exported by VibeStrings")
    _, version, count, size, crc = HEADER.unpack_from(data)
    if version != VERSION:
        raise FileError(f"version {version} of the file is not supported: export the instrument again")
    if size != len(data) or HEADER.size + count * ENTRY.size > size or zlib.crc32(memoryview(data)[HEADER.size:]) != crc:
        raise FileError("this file is damaged or incomplete")
    out = {}
    for k in range(count):
        name, kind, dims, *shape, offset, length = ENTRY.unpack_from(data, HEADER.size + k * ENTRY.size)
        name = name.rstrip(b"\0").decode("ascii")
        if kind not in TYPES or dims > 4 or offset + length > size:
            raise FileError("this file is damaged or incomplete")
        x = np.frombuffer(data, TYPES[kind], length // np.dtype(TYPES[kind]).itemsize, offset)
        out[name] = x.tobytes().decode("utf-8") if kind == TEXT else x.reshape(shape[:dims])
    return out


def write(path, entries):
    """All or nothing: a crash leaves the file as it was. Returns its size in bytes."""
    path, data = Path(path), pack(entries)
    part = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        part.write_bytes(data)
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return len(data)


def read(path):
    return unpack(Path(path).read_bytes())


__all__ = ["FOLDER", "SUFFIX", "VERSION", "FileError", "pack", "read", "unpack", "write"]
