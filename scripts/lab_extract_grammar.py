"""解压 parsers tar.zst 到 language-pack 缓存目录。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CACHE = Path(r"C:\Users\admin\AppData\Local\tree-sitter-language-pack\v1.29.0\libs")
archive = Path(r"C:\Users\admin\AppData\Local\Temp\parsers-windows-x86_64.tar.zst")
CACHE.mkdir(parents=True, exist_ok=True)

try:
    import zstandard as zstd

    print("zstandard available")
    with open(archive, "rb") as fh:
        dctx = zstd.ZstdDecompressor()
        with dctx.stream_reader(fh) as reader:
            import tarfile

            with tarfile.open(fileobj=reader, mode="r|") as tf:
                tf.extractall(CACHE)
    print("extracted via zstandard")
except ImportError:
    print("zstandard missing; trying tarfile with external")
    import tarfile

    try:
        with tarfile.open(archive, "r:*") as tf:
            tf.extractall(CACHE)
        print("extracted via tarfile r:*")
    except Exception as exc:
        print("tarfile failed:", exc)