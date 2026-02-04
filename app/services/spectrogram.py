from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Tuple


def _png_pack(tag: bytes, data: bytes) -> bytes:
    return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def encode_png_rgba(width: int, height: int, rgba: bytes) -> bytes:
    """
    Minimal PNG encoder (RGBA, 8-bit).
    rgba length must be width*height*4.
    """
    if len(rgba) != width * height * 4:
        raise ValueError("invalid rgba size")

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # no filter
        raw.extend(rgba[y * stride : (y + 1) * stride])

    compressed = zlib.compress(bytes(raw), level=6)
    header = struct.pack("!2I5B", width, height, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            _png_pack(b"IHDR", header),
            _png_pack(b"IDAT", compressed),
            _png_pack(b"IEND", b""),
        ]
    )


def synthetic_spectrogram_rgba(width: int, height: int, seed: int) -> bytes:
    """
    Deterministic "spectrogram-looking" image generator (no DSP deps).
    """
    rgba = bytearray(width * height * 4)
    for y in range(height):
        for x in range(width):
            # Simple hash-based noise + gradients.
            v = (x * 2654435761 + y * 2246822519 + seed * 3266489917) & 0xFFFFFFFF
            v ^= (v >> 13) & 0xFFFFFFFF
            v = (v * 1274126177) & 0xFFFFFFFF
            noise = (v >> 24) & 0xFF

            gx = int(255 * x / max(1, width - 1))
            gy = int(255 * (height - 1 - y) / max(1, height - 1))
            val = int(0.25 * noise + 0.35 * gx + 0.4 * gy)
            val = max(0, min(255, val))

            i = (y * width + x) * 4
            rgba[i + 0] = val
            rgba[i + 1] = val
            rgba[i + 2] = val
            rgba[i + 3] = 255
    return bytes(rgba)


def get_spectrogram_tile_bytes(cache_path: Path, width: int, height: int, seed: int) -> bytes:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.exists():
        return cache_path.read_bytes()
    rgba = synthetic_spectrogram_rgba(width=width, height=height, seed=seed)
    png = encode_png_rgba(width=width, height=height, rgba=rgba)
    cache_path.write_bytes(png)
    return png

