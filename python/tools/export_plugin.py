"""Export instruments for the VibeStrings plug-in: one file each, with everything already computed.

    python python/tools/export_plugin.py violin grand_piano
    python python/tools/export_plugin.py --all

The files go to the folder "instruments" at the root of the repository, or to another one with -o.
An instrument is the id of a preset of the library, or a file made with "Export…" in the editors.
"""
import argparse
import multiprocessing
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from vibestrings.plugin.container import FOLDER, SUFFIX  # noqa: E402
from vibestrings.plugin.export import export  # noqa: E402
from vibestrings.presets.library import Library, PresetError  # noqa: E402


def presets(library, name):
    """(instrument, strings, body) of an id or of a file. Nothing is saved in the library."""
    if not name.endswith(".json"):
        doc = library.load("instrument", name)
        return doc, *library.parts(doc)
    doc = library.read(name, "instrument")
    inside = doc.pop("embedded", [])
    return doc, *library.parts(doc, inside)


def main():
    library = Library()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("instruments", nargs="*")
    parser.add_argument("--all", action="store_true", help="every instrument of the library")
    parser.add_argument("-o", "--output", type=Path, default=FOLDER, help="folder of the files; default: %(default)s")
    a = parser.parse_args()
    names = [e.id for e in library.list("instrument")] if a.all else a.instruments
    if not names:
        parser.error("name an instrument, or use --all")
    a.output.mkdir(parents=True, exist_ok=True)
    failed = 0
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 1)), multiprocessing.get_context("spawn")) as pool:
        for name in names:
            start = time.perf_counter()
            try:
                doc, strings, body = presets(library, name)
                path = a.output / (doc["id"] + SUFFIX)
                size = export(path, doc, strings, body, pool.map)
            except (PresetError, OSError, ValueError) as error:
                print(f"{name}: {error}", file=sys.stderr)
                failed += 1
                continue
            print(f"{path}  {size / 1e6:.1f} MB, ready in {time.perf_counter() - start:.1f} s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
