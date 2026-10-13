"""Create PNG PWA icons from the existing book mark without extra packages."""

import struct
import zlib
from pathlib import Path


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def icon(size: int) -> bytes:
    rows = []
    for y in range(size):
        row = bytearray(b"\x00")
        for x in range(size):
            u, v = x / size, y / size
            color = (69, 91, 209)
            border = (
                (0.285 <= u <= 0.715 and (0.285 <= v <= 0.305 or 0.695 <= v <= 0.715))
                or (
                    0.285 <= v <= 0.715 and (0.285 <= u <= 0.305 or 0.695 <= u <= 0.715)
                )
                or (0.49 <= u <= 0.51 and 0.285 <= v <= 0.715)
            )
            if border:
                color = (255, 255, 255)
            row.extend(color)
        rows.append(bytes(row))
    data = zlib.compress(b"".join(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", struct.pack(">2I5B", size, size, 8, 2, 0, 0, 0))
        + png_chunk(b"IDAT", data)
        + png_chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    output = Path(__file__).resolve().parents[1] / "app" / "static" / "icons"
    for size in (192, 512):
        (output / f"icon-{size}.png").write_bytes(icon(size))
