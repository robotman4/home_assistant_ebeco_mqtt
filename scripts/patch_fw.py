"""Patch the EB-Connect app image: swap the embedded CA PEM block, then fix checksum + SHA-256.
Same idea as the reference repo's patch_cert_bundle.py + esptool-fork image_repair, in one file.
Usage: python3 patch_fw.py <dump.bin> <our_ca.pem> <out_app.bin>
Self-check: python3 patch_fw.py --selftest <dump.bin>   (repairing the untouched image must be a no-op)
"""
import sys, re, struct, hashlib

APP_OFF, APP_MAX = 0x10000, 0x180000          # ota_0 in the dump
PEM = re.compile(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.S)


def image_len_and_fix(img: bytearray) -> int:
    """Recompute checksum byte and appended SHA-256 in place; return image length."""
    assert img[0] == 0xE9, "not an ESP image"
    nseg, hash_appended = img[1], img[23]
    pos, csum = 24, 0xEF
    for _ in range(nseg):
        _addr, ln = struct.unpack_from("<II", img, pos)
        pos += 8
        for b in img[pos:pos + ln]:
            csum ^= b
        pos += ln
    pos += 15 - (pos % 16)                     # checksum sits in the last byte of a 16-byte block
    img[pos] = csum
    pos += 1
    if hash_appended:
        img[pos:pos + 32] = hashlib.sha256(img[:pos]).digest()
        pos += 32
    return pos


def main():
    if sys.argv[1] == "--selftest":
        app = bytearray(open(sys.argv[2], "rb").read()[APP_OFF:APP_OFF + APP_MAX])
        orig = bytes(app)
        n = image_len_and_fix(app)
        assert bytes(app) == orig, "repair changed an untouched image: checksum/hash logic is wrong"
        print(f"selftest OK, image length {n:#x}")
        return

    dump, ca, out = sys.argv[1:4]
    app = bytearray(open(dump, "rb").read()[APP_OFF:APP_OFF + APP_MAX])
    certs = [m for m in PEM.finditer(app) if m.end() - m.start() > 100]
    start, end = certs[0].start(), certs[-1].end()
    assert app[start:end].count(b"-----BEGIN") == len(certs), "certs are not one contiguous block"
    assert app[end] == 0, "block not NUL-terminated"

    keep, seen = [], set()                     # unique originals, original order
    for m in certs:
        if m.group() not in seen:
            seen.add(m.group()); keep.append(m.group())
    ours = PEM.search(open(ca, "rb").read()).group()
    new = b"\r\n".join([ours] + keep)
    room = end - start
    assert len(new) <= room, f"new block {len(new)} > room {room}"
    app[start:end] = new + b"\0" * (room - len(new))
    print(f"cert block @{start:#x}-{end:#x}: {len(certs)} certs -> {len(keep)} originals + ours, "
          f"{len(new)}/{room} bytes")

    n = image_len_and_fix(app)
    open(out, "wb").write(app[:n])
    print(f"wrote {out}: {n:#x} bytes")


if __name__ == "__main__":
    main()
