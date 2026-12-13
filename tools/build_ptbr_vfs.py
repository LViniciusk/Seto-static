#!/usr/bin/env python3
"""Build build/lang/pt-br/lbn_*.ehp VFS override files for Seto-static.

Combines:
  - build/gx_data/cardinfo_eng.ehp (3,479 cards Pure GX base)
  - build/gx_data/deck_all_e.ehp   (3,479 thumbnails base)
  - build/gx_data/gx_id_map.h      (g_gx_tf1_to_tf3_kid mapping)
  - lang/pt-br/cards_ptbr.json.gz  (PT-BR TF1 + TF3 card names/descs + DLG tables)
  - lang/pt-br/ehp_text_overrides.zip (PT-BR EHP text subfiles from TF1-BR)
  - TF1.iso                        (for non-GX EHP archives)
"""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory
import unicodedata
import zipfile

import build_gx_carddb as gx
from build_tf3_chars import ALT_COSTUMES, CHARACTERS, cutin_capacity, pad_wordstbl_tf3_to_tf1


def strip_accents_upper(s):
    norm = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).upper()


def parse_tf1_to_tf3_map(gx_id_map_path):
    txt = open(gx_id_map_path, "r", encoding="utf-8").read()
    m = re.search(
        r"g_gx_tf1_to_tf3_kid\s*\[[^\]]+\]\s*=\s*\{([^}]+)\}",
        txt,
        re.DOTALL,
    )
    if not m:
        raise RuntimeError(f"Could not parse g_gx_tf1_to_tf3_kid from {gx_id_map_path}")
    return [int(tok) for tok in re.findall(r"\d+", m.group(1))]


def build_ptbr_cardinfo(gx_data_dir, cards_data, out_dir):
    gx_ci_path = os.path.join(gx_data_dir, "cardinfo_eng.ehp")
    gx_id_map_path = os.path.join(gx_data_dir, "gx_id_map.h")

    gx_ordered = gx.parse_ehp(open(gx_ci_path, "rb").read())
    gx_files = dict(gx_ordered)
    tf1_to_tf3 = parse_tf1_to_tf3_map(gx_id_map_path)

    gx_indx = gx_files["CARD_Indx_E.bin"]
    gx_name_buf = gx_files["CARD_Name_E.bin"]
    gx_desc_buf = gx_files["CARD_Desc_E.bin"]
    gx_prop_buf = gx_files["CARD_Prop.bin"]

    total_n = len(gx_indx) // 8 - 1  # 3480 (0..3479)
    slot0_no, slot0_do = struct.unpack_from("<II", gx_indx, 0)
    card1_no, card1_do = struct.unpack_from("<II", gx_indx, 8)

    name_blob = bytearray(gx_name_buf[:card1_no] if card1_no > 0 else b"\x00\x00")
    desc_blob = bytearray(gx_desc_buf[:card1_do] if card1_do > 0 else b"\x00\x00")
    indx_pairs = [(slot0_no, slot0_do)]

    tf1_cards = cards_data["tf1_cards"]
    tf3_cards = cards_data["tf3_cards"]

    all_names = [""]
    all_kids = [0]
    ptbr_tf1_hits = 0
    ptbr_tf3_hits = 0
    fallbacks = 0

    for cid in range(1, total_n):
        q1, = struct.unpack_from("<Q", gx_prop_buf, cid * 8)
        tf1_kid = q1 & 0x1FFF
        all_kids.append(tf1_kid)

        en_no, en_do = struct.unpack_from("<II", gx_indx, cid * 8)
        en_nm = gx.read_utf16_at(gx_name_buf, en_no)
        en_ds = gx.read_utf16_at(gx_desc_buf, en_do)

        tf3_kid = tf1_to_tf3[tf1_kid] if tf1_kid < len(tf1_to_tf3) else 0
        p3 = tf3_cards.get(str(tf3_kid)) if tf3_kid else None

        pair = None
        if cid < 2480:
            p1 = tf1_cards.get(str(cid))
            if p1 is not None and p1[0].strip():
                pair = p1
                ptbr_tf1_hits += 1
        if pair is None and p3 is not None and p3[0].strip():
            pair = p3
            ptbr_tf3_hits += 1

        if pair is None:
            nm, ds = en_nm, en_ds
            fallbacks += 1
        else:
            nm, ds = pair[0], pair[1]
            if not ds.strip() and en_ds.strip():
                ds = p3[1] if (p3 is not None and p3[1].strip()) else en_ds

        noff = len(name_blob)
        doff = len(desc_blob)
        name_blob.extend(nm.encode("utf-16-le") + b"\x00\x00")
        desc_blob.extend(ds.encode("utf-16-le") + b"\x00\x00")
        indx_pairs.append((noff, doff))
        all_names.append(nm)

    indx_pairs.append((len(name_blob), len(desc_blob)))
    indx_blob = b"".join(struct.pack("<II", a, b) for a, b in indx_pairs)

    def sort_key(idx):
        key = strip_accents_upper(all_names[idx])
        return (key.lower(), all_names[idx])

    ordered_ids = sorted(range(1, total_n), key=sort_key)
    sort_arr = [0] * total_n
    for rank, cid in enumerate(ordered_ids, start=1):
        sort_arr[cid] = rank
    sort_blob = struct.pack(f"<{total_n}H", *sort_arr)

    groups = {}
    for cid in ordered_ids:
        stripped = strip_accents_upper(all_names[cid])
        ch = stripped[0] if stripped else "*"
        grp = ord(ch) if "A" <= ch <= "Z" else 42
        if grp not in groups:
            groups[grp] = all_kids[cid]
    top_u16 = [27]
    for grp in [42] + list(range(65, 91)):
        top_u16.extend([groups.get(grp, 0), grp])
    top_blob = struct.pack(f"<{len(top_u16)}H", *top_u16)

    new_ci = dict(gx_files)
    new_ci["CARD_Name_E.bin"] = bytes(name_blob)
    new_ci["CARD_Desc_E.bin"] = bytes(desc_blob)
    new_ci["CARD_Indx_E.bin"] = indx_blob
    new_ci["CARD_Sort_E.bin"] = sort_blob
    new_ci["CARD_Top_E.bin"] = top_blob
    if "dlg_indx_b64" in cards_data and "dlg_text_b64" in cards_data:
        new_ci["DLG_Indx_E.bin"] = base64.b64decode(cards_data["dlg_indx_b64"])
        new_ci["DLG_Text_E.bin"] = base64.b64decode(cards_data["dlg_text_b64"])

    ehp_out = gx.build_ehp([(name, new_ci[name]) for name, _ in gx_ordered])
    if len(ehp_out) > 0x200000:
        raise RuntimeError(
            f"PT-BR cardinfo_eng.ehp ({len(ehp_out)} bytes) exceeds 2 MB GX buffer limit!"
        )

    out_path = os.path.join(out_dir, "lbn_0004b1e0.ehp")
    with open(out_path, "wb") as f:
        f.write(ehp_out)
    return len(ehp_out), total_n - 1, ptbr_tf1_hits, ptbr_tf3_hits, fallbacks


def _extract_wordstbl_entry(buf, count, offsets, strings, idx):
    if idx >= count or offsets != 12 or strings != offsets + count * 4 or len(buf) < strings:
        return None
    pos = strings + struct.unpack_from("<I", buf, offsets + idx * 4)[0]
    end = pos
    while end + 2 <= len(buf):
        if struct.unpack_from("<H", buf, end)[0] == 0:
            return buf[pos : end + 2]
        end += 2
    return None


def sanitize_wordstbl(words, fallback):
    count, offsets, strings = struct.unpack_from("<3I", words)
    fb_hdr = struct.unpack_from("<3I", fallback) if len(fallback) >= 12 else (0, 0, 0)
    fb_count, fb_offsets, fb_strings = fb_hdr
    new_offsets = []
    blob = bytearray()
    for i in range(count):
        s = _extract_wordstbl_entry(words, count, offsets, strings, i)
        if s is None:
            s = _extract_wordstbl_entry(fallback, fb_count, fb_offsets, fb_strings, i)
        if s is None:
            s = b"\x00\x00"
        new_offsets.append(len(blob))
        blob.extend(s)
    new_strings = 12 + count * 4
    return (
        struct.pack("<3I", count, 12, new_strings)
        + struct.pack(f"<{count}I", *new_offsets)
        + bytes(blob)
    )


def build_other_ehps(tf1_iso, gx_data_dir, zip_path, out_dir):
    deck_all_gx = os.path.join(gx_data_dir, "deck_all_e.ehp")
    built = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        for lbn_hex, info in sorted(manifest.items()):
            lbn = int(info["lbn"])
            en_size = int(info["en_size"])
            if lbn == 0x39F30 and os.path.isfile(deck_all_gx):
                base_raw = open(deck_all_gx, "rb").read()
            else:
                base_raw = gx.read_iso_slice(tf1_iso, lbn, en_size)

            ordered = gx.parse_ehp(base_raw)
            cur_map = dict(ordered)
            for sub in info["subfiles"]:
                cur_map[sub] = zf.read(f"{lbn_hex}/{sub}")

            rebuilt = gx.build_ehp([(name, cur_map[name]) for name, _ in ordered])
            out_path = os.path.join(out_dir, f"lbn_{lbn:08x}.ehp")
            with open(out_path, "wb") as f:
                f.write(rebuilt)
            built += 1

        alt_cutin_names = {alt.archive for alt in ALT_COSTUMES}
        for name in [char.cutin for char in CHARACTERS] + sorted(alt_cutin_names):
            word_file = "chr_wordstbl_e.bin"
            member = f"tf3/{name}/{word_file}"
            base_path = os.path.join(gx_data_dir, f"{name}.ehp")
            if member not in zf.namelist() or not os.path.isfile(base_path):
                continue
            with open(base_path, "rb") as f:
                raw = f.read()
            words = zf.read(member)
            count, offsets, strings = struct.unpack_from("<3I", words)
            if not 0 < count or offsets != 12 or strings != offsets + count * 4 or strings >= len(words):
                raise ValueError(f"Invalid cut-in subtitle table for {name}")

            # Keep the original offsets for the model, animation and their pointer tables.
            size, _, files = struct.unpack_from("<I4sI", raw, 4)
            data_offset = (size + 15) & ~15
            localized = bytearray(raw[:size].ljust(data_offset, b"\x00"))
            for slot in range(16, 16 + files * 8, 8):
                name_offset, english_offset = struct.unpack_from("<II", raw, slot)
                name_end = raw.index(b"\x00", name_offset)
                if raw[name_offset:name_end] == word_file.encode("ascii"):
                    english_count, = struct.unpack_from("<I", raw, english_offset)
                    if max(count, 146) != english_count:
                        raise ValueError(f"Subtitle indices do not match for {name}")
                    english_len, = struct.unpack_from("<I", raw, name_end + 1)
                    english = raw[english_offset : english_offset + english_len]
                    words = sanitize_wordstbl(words, english)
                    words = pad_wordstbl_tf3_to_tf1(words)
                    struct.pack_into("<I", localized, slot + 4, data_offset)
                    struct.pack_into("<I", localized, name_end + 1, len(words))
                    break
            else:
                raise ValueError(f"No English subtitle slot in {base_path}")
            localized.extend(words)
            localized.extend(b"\x00" * (-len(localized) % 16))
            struct.pack_into("<I", localized, 4, len(localized))
            capacity = 0x190000 if name in alt_cutin_names else cutin_capacity(
                next(c for c in CHARACTERS if c.cutin == name)
            )
            if len(localized) > capacity:
                raise ValueError(f"Localized {name} exceeds the {capacity} byte cut-in buffer")
            if name == "cutin_yuberu01":
                localized = localized.ljust(capacity, b"\x00")
            with open(os.path.join(out_dir, f"{name}.ehp"), "wb") as f:
                f.write(localized)
            built += 1

    return built


def write_tf3_dlg_files(cards_data, out_dir):
    if "tf3_dlg_indx_b64" not in cards_data or "tf3_dlg_text_b64" not in cards_data:
        return 0, 0
    indx_bytes = base64.b64decode(cards_data["tf3_dlg_indx_b64"])
    text_bytes = base64.b64decode(cards_data["tf3_dlg_text_b64"])
    if len(text_bytes) > 0x10000:
        raise RuntimeError(f"tf3_dlg_text.bin ({len(text_bytes)} B) exceeds 64 KB window!")
    with open(os.path.join(out_dir, "tf3_dlg_indx.bin"), "wb") as f:
        f.write(indx_bytes)
    with open(os.path.join(out_dir, "tf3_dlg_text.bin"), "wb") as f:
        f.write(text_bytes)
    return len(indx_bytes) // 4, len(text_bytes)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf1-iso", required=True)
    ap.add_argument("--gx-data-dir", default=os.path.join(root, "build", "gx_data"))
    ap.add_argument("--lang-dir", default=os.path.join(root, "lang", "pt-br"))
    ap.add_argument("--out-dir", default=os.path.join(root, "build", "lang", "pt-br"))
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ready = out_dir / ".complete.json"
    try:
        previous_files = json.loads(ready.read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        previous_files = {}
    ready.unlink(missing_ok=True)

    cards_gz = Path(args.lang_dir) / "cards_ptbr.json.gz"
    zip_path = Path(args.lang_dir) / "ehp_text_overrides.zip"
    gx_inputs = ["cardinfo_eng.ehp", "deck_all_e.ehp", "gx_id_map.h"]
    gx_inputs += [f"{char.cutin}.ehp" for char in CHARACTERS]
    gx_inputs += [f"{alt.archive}.ehp" for alt in ALT_COSTUMES]
    inputs = [Path(__file__), Path(gx.__file__), Path(__file__).with_name("build_tf3_chars.py"),
              Path(args.tf1_iso), cards_gz, zip_path]
    inputs += [Path(args.gx_data_dir) / name for name in gx_inputs]
    # Use Windows file-time units so the launcher can validate the same files.
    def ticks(info):
        return info.st_mtime_ns // 100 + 621355968000000000

    mtimes = {str(path.resolve()): ticks(path.stat()) if path.is_file() else 0 for path in inputs}
    with gzip.open(cards_gz, "rt", encoding="utf-8") as gz:
        cards_data = json.load(gz)

    with TemporaryDirectory(prefix=".vfs-", dir=out_dir) as temp:
        ci_sz, total_cards, tf1_hits, tf3_hits, fallbacks = build_ptbr_cardinfo(
            args.gx_data_dir, cards_data, temp
        )
        dlg_cnt, dlg_sz = write_tf3_dlg_files(cards_data, temp)
        n_ehps = build_other_ehps(args.tf1_iso, args.gx_data_dir, zip_path, temp)
        files = {}
        for path in Path(temp).iterdir():
            info = path.stat()
            files[path.name] = [info.st_size, ticks(info)]
        assert len(files) == n_ehps + 3 and all(size for size, _ in files.values())
        for name in files:
            os.replace(Path(temp) / name, out_dir / name)
        for name in set(previous_files) - files.keys():
            if re.fullmatch(r"(?:lbn_[0-9a-f]{8}|cutin_[a-z0-9_]+)\.ehp", name):
                (out_dir / name).unlink(missing_ok=True)
        manifest = Path(temp) / ready.name
        manifest.write_text(json.dumps({"iso": str(Path(args.tf1_iso).resolve()), "inputs": mtimes, "files": files}),
                            encoding="utf-8")
        os.replace(manifest, ready)

    print(
        f"Built PT-BR VFS in {args.out_dir}: "
        f"cardinfo={ci_sz:,}B/{0x200000:,}B "
        f"(total={total_cards}, tf1_ptbr={tf1_hits}, tf3_ptbr={tf3_hits}, fallback={fallbacks}), "
        f"tf3_dlg={dlg_cnt} ({dlg_sz:,}B), +{n_ehps} EHP files"
    )


if __name__ == "__main__":
    main()
