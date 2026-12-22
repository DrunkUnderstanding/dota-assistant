"""后台更新缓存时，读者只能看到完整的旧文件或新文件。"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_bytes(path: Path, data: bytes) -> None:
    # 同目录保证能原子替换。每个进程用自己的临时文件，避免和手动 update 撞名。
    f = NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False)
    tmp = Path(f.name)
    try:
        with f:
            f.write(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path: Path, data, *, indent: int | None = None) -> None:
    write_bytes(path, json.dumps(data, ensure_ascii=False, indent=indent).encode("utf-8"))
