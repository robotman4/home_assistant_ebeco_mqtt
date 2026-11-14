"""Rebuild the card's NVS with a new MQTT hostname in connString.
NVS -> CSV (own parser) -> Espressif's nvs_partition_gen -> parse the result again and check that
everything except connString is identical.
Usage: python nvs_edit.py <dump.bin> <new_hostname> <out_nvs.bin>
Optional: WIFI_SSID / WIFI_PWD env vars also set the card's WiFi (values are never printed).
"""
import os, sys, re, csv, struct, subprocess

NVS_OFF, NVS_SIZE, PAGE, ENT = 0x9000, 0x4000, 4096, 32
PRIM = {0x01: ("u8", "<B"), 0x11: ("i8", "<b"), 0x02: ("u16", "<H"), 0x12: ("i16", "<h"),
        0x04: ("u32", "<I"), 0x14: ("i32", "<i"), 0x08: ("u64", "<Q"), 0x18: ("i64", "<q")}


def parse(nvs: bytes):
    """Return {namespace: {key: (encoding, value)}} from a raw NVS partition (format v2)."""
    pages = []
    for p in range(0, len(nvs), PAGE):
        state, seq = struct.unpack_from("<II", nvs, p)
        if state in (0xFFFFFFFE, 0xFFFFFFFC):            # active / full
            pages.append((seq, p))
    ns_names, items, chunks = {}, {}, {}
    for _, p in sorted(pages):
        bitmap = nvs[p + 32:p + 64]
        i = 0
        while i < 126:
            if (bitmap[i // 4] >> ((i % 4) * 2)) & 3 != 2:  # not "written"
                i += 1; continue
            e = p + 64 + i * ENT
            ns, typ, span, chunk = nvs[e], nvs[e + 1], nvs[e + 2], nvs[e + 3]
            key = nvs[e + 8:e + 24].split(b"\0")[0].decode()
            data = nvs[e + 24:e + 32]
            if ns == 0 and typ == 0x01:
                ns_names[data[0]] = key
            elif typ in PRIM:
                items[(ns, key)] = (PRIM[typ][0], struct.unpack_from(PRIM[typ][1], data)[0])
            elif typ in (0x21, 0x42, 0x41):                # string, blob data chunk, legacy blob
                size = struct.unpack_from("<H", data)[0]
                payload = nvs[e + ENT:e + ENT + size]
                if typ == 0x21:
                    items[(ns, key)] = ("string", payload.rstrip(b"\0").decode())
                elif typ == 0x41:
                    items[(ns, key)] = ("hex2bin", payload.hex())
                else:
                    chunks[(ns, key, chunk)] = payload
            elif typ == 0x48:                              # blob index
                size, count, start = struct.unpack_from("<IBB", data)
                items[(ns, key)] = ("blobidx", (size, count, start))
            i += max(span, 1)
    out = {}
    for (ns, key), (enc, val) in items.items():
        if enc == "blobidx":
            size, count, start = val
            blob = b"".join(chunks[(ns, key, start + c)] for c in range(count))
            assert len(blob) == size, f"blob {key} size mismatch"
            enc, val = "hex2bin", blob.hex()
        out.setdefault(ns_names[ns], {})[key] = (enc, val)
    return out


def main():
    dump, host, out = sys.argv[1:4]
    raw = open(dump, "rb").read()[NVS_OFF:NVS_OFF + NVS_SIZE]
    data = parse(raw)

    hits = [(ns, k) for ns, kv in data.items() for k in kv if k == "connString"]
    assert len(hits) == 1, f"expected one connString, found {hits}"
    ns, k = hits[0]
    old = data[ns][k][1]
    new = re.sub(r"HostName=[^;]+", f"HostName={host}", old)
    assert new != old and new.count("HostName=") == 1
    data[ns][k] = ("string", new)
    print("old host:", re.search(r"HostName=([^;]+)", old).group(1), "-> new host:", host)
    print("DeviceId (MQTT client id / HA serial):", re.search(r"DeviceId=([^;]+)", old).group(1))

    # Optional WiFi from env (never printed): firmware keeps it in namespace "wifi", keys ssid/pwd.
    old_wifi = dict(data["wifi"])
    if os.environ.get("WIFI_SSID"):
        ssid, pwd = os.environ["WIFI_SSID"], os.environ.get("WIFI_PWD", "")
        assert len(ssid) <= 32 and 8 <= len(pwd) <= 63, "SSID max 32 chars, WPA password 8-63 chars"
        data["wifi"]["ssid"], data["wifi"]["pwd"] = ("string", ssid), ("string", pwd)
        print(f"wifi set: ssid {len(ssid)} chars, password {len(pwd)} chars")
    else:
        print("wifi unchanged (set WIFI_SSID/WIFI_PWD to change it)")

    csv_path = out.rsplit(".", 1)[0] + ".csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["key", "type", "encoding", "value"])
        for nsname, kv in data.items():
            w.writerow([nsname, "namespace", "", ""])
            for key, (enc, val) in kv.items():
                w.writerow([key, "data", enc, val])
    try:
        subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate",
                        csv_path, out, hex(NVS_SIZE)], check=True, capture_output=True)
    finally:
        os.remove(csv_path)  # plaintext device key + WiFi password

    # Self-check: regenerated NVS must equal the original except connString.
    again = parse(open(out, "rb").read())
    assert again == data, "regenerated NVS differs from intended content"
    data[ns][k] = ("string", old)
    data["wifi"] = old_wifi
    assert parse(raw) == data
    n = sum(len(kv) for kv in again.values())
    print(f"wrote {out} ({NVS_SIZE:#x} bytes): {len(again)} namespaces, {n} keys, "
          f"only connString{' + wifi' if os.environ.get('WIFI_SSID') else ''} changed")


if __name__ == "__main__":
    main()
