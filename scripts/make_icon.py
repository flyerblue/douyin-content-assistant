"""生成应用图标（纯 Python，不依赖 Pillow）：朱砂圆角方块 + 三条白线，与网页 favicon 一致。

用法：python scripts/make_icon.py packaging/app.ico
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ACCENT = (0xB4, 0x36, 0x1E)
WHITE = (0xFF, 0xFD, 0xF8)


def _render(size: int) -> bytes:
    """返回自下而上的 BGRA 像素。"""
    radius = size * 0.19
    cx = cy = size / 2
    half = size / 2
    bars = [(0.31, 0.50, 0.56), (0.44, 0.62, 0.42), (0.57, 0.78, 0.34)]  # (y 中心, 宽度比例, 右端)
    bar_h = size * 0.085
    rows = []
    for y in range(size - 1, -1, -1):
        row = bytearray()
        for x in range(size):
            px, py = x + 0.5, size - 1 - y + 0.5
            # 圆角矩形：到最近角点的距离
            qx = abs(px - cx) - (half - radius)
            qy = abs(py - cy) - (half - radius)
            outside = (max(qx, 0.0) ** 2 + max(qy, 0.0) ** 2) > radius**2
            if outside:
                row += b"\x00\x00\x00\x00"
                continue
            color = ACCENT
            for (yc, wf, xr) in bars:
                by = size * yc
                if abs(py - by) <= bar_h / 2:
                    left = size * (1 - wf) / 2 + size * 0.04
                    right = size * xr
                    if left <= px <= right:
                        color = WHITE
                        break
            row += bytes((color[2], color[1], color[0], 0xFF))
        rows.append(bytes(row))
    return b"".join(rows)


def _entry(size: int) -> bytes:
    pixels = _render(size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    and_mask = b"\x00" * (((size + 31) // 32) * 4 * size)
    return header + pixels + and_mask


def write_ico(path: Path, sizes: tuple[int, ...] = (256, 48, 32, 16)) -> None:
    entries = [(s, _entry(s)) for s in sizes]
    offset = 6 + 16 * len(entries)
    directory = struct.pack("<HHH", 0, 1, len(entries))
    for size, data in entries:
        directory += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(directory + b"".join(data for _, data in entries))


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("app.ico")
    write_ico(target)
    print(f"wrote {target} ({target.stat().st_size} bytes)")
