"""Offline codec for individual RGBCCT 8002 commands."""

import struct

DELTA = 0x9E3779B9
WORD_MASK = 0xFFFFFFFF


def crc8(data: bytes) -> int:
    result = 0
    for value in data:
        result ^= value
        for _ in range(8):
            result = ((result << 1) ^ (0x07 if result & 0x80 else 0)) & 0xFF
    return result


def _xxtea(block: bytes, key: bytes, *, decrypt: bool = False) -> bytes:
    words = list(struct.unpack(">4I", block))
    keys = struct.unpack(">4I", key)

    def mix(old: int, following: int, total: int, index: int) -> int:
        key_word = keys[(index & 3) ^ ((total >> 2) & 3)]
        shifts = ((old >> 5) ^ (following << 2)) + ((following >> 3) ^ (old << 4))
        return shifts ^ ((total ^ following) + (key_word ^ old))

    if decrypt:
        total = 19 * DELTA & WORD_MASK
        following = words[0]
        for _ in range(19):
            for index in range(3, -1, -1):
                old = words[index - 1]
                following = words[index] = (words[index] - mix(old, following, total, index)) & WORD_MASK
            total = (total - DELTA) & WORD_MASK
    else:
        total = 0
        old = words[3]
        for _ in range(19):
            total = (total + DELTA) & WORD_MASK
            for index in range(4):
                following = words[(index + 1) % 4]
                old = words[index] = (words[index] + mix(old, following, total, index)) & WORD_MASK
    return struct.pack(">4I", *words)


def _xor(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right, strict=True))


def _validate_frame(frame: bytes) -> None:
    if len(frame) != 31 or frame[3:5] != b"\x1b\x03" or frame[5] not in (0x0A, 0x0B) or frame[12] != 5:
        raise ValueError("Expected a 31-byte individual RGBCCT 8002 command")


def _outer_crc(header: bytes, encrypted: bytes) -> int:
    return crc8(bytes([header[5] & 0xFC]) + header[6:] + encrypted)


def encode(frame_header: bytes, dps: bytes, local_key: bytes, mesh_mask: bytes) -> bytes:
    """Encode already serialized data points using a 13-byte frame header."""
    if len(frame_header) != 13 or not 1 <= len(dps) <= 16:
        raise ValueError("Expected a 13-byte header and 1–16 bytes of data points")
    _validate_frame(frame_header + bytes(18))
    plain = dps.ljust(16, b"\0")
    encrypted = _xxtea(plain, local_key)
    header = frame_header + bytes([crc8(plain)])
    return header + _xor(encrypted, mesh_mask) + bytes([_outer_crc(header, encrypted)])


def decode(frame: bytes, local_key: bytes, mesh_mask: bytes) -> bytes:
    _validate_frame(frame)
    encrypted = _xor(frame[14:30], mesh_mask)
    if _outer_crc(frame[:14], encrypted) != frame[30]:
        raise ValueError("Outer CRC mismatch")
    plain = _xxtea(encrypted, local_key, decrypt=True)
    if crc8(plain) != frame[13]:
        raise ValueError("Data point CRC mismatch")
    return plain


def verify_power_pair(on_frame: bytes, off_frame: bytes, local_key: bytes) -> bytes:
    """Recover the mesh XOR mask and verify it against the opposite command."""
    _validate_frame(on_frame)
    _validate_frame(off_frame)
    on, off = b"\x01\x11\x01", b"\x01\x11\x00"
    mask = _xor(on_frame[14:30], _xxtea(on.ljust(16, b"\0"), local_key))
    if encode(on_frame[:13], on, local_key, mask) != on_frame:
        raise ValueError("Key does not reproduce captured ON")
    if encode(off_frame[:13], off, local_key, mask) != off_frame:
        raise ValueError("Key does not reproduce captured OFF")
    return mask


def frame_header(source: int, target: int, sequence: int) -> bytes:
    return bytes.fromhex("02011a1b030b") + struct.pack(">HHHB", source, target, sequence, 5)


def power_dp(on: bool) -> bytes:
    return bytes((1, 0x11, on))


def white_dps(brightness: int, kelvin: int, warm: int, cool: int) -> tuple[bytes, bytes]:
    level = max(10, round(brightness * 1000 / 255))
    temperature = round(1000 * (1 / warm - 1 / kelvin) / (1 / warm - 1 / cool))
    return struct.pack(">BBI", 3, 0x24, level), struct.pack(">BBI", 4, 0x24, temperature)


def color_dp(brightness: int, hue: float, saturation: float) -> bytes:
    level = max(1, round(brightness * 100 / 255))
    return struct.pack(">BBHBB", 0x0B, 4, round(hue) % 360, round(saturation), level)


def later_sequence(current: int, candidate: int) -> int:
    return candidate if 0 < (candidate - current) % 65536 < 32768 else current
