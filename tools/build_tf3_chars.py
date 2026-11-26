#!/usr/bin/env python3
"""Stage 1 TF3 character converter & PoC builder (Yubel -> Free Duel).

Reads:
  - TF1.iso (donor template CUTIN_JYUDAI01.EHP)
  - TF3.iso (CUTIN_YUBERU01.EHP)
  - build/gx_data/tf3_BOOT.BIN (official TF3 deck RCP205.ydc 'Yubel 01')
  - build/gx_data/gx_id_map.h (g_gx_tf3_to_tf1_kid Pure GX mapping)

Outputs to build/gx_data/:
  - cutin_yuberu01.ehp (TF1-compatible EHP <= 1,471,328 B donor limit)
  - gx_yubel_deck.h    (C byte array of converted RCP205.ydc)
  - yubel_voice.bin    (YVB2 table of TF3 Japanese voice RIFFs & triggers by cut-in action)
"""
import argparse
import os
import re
import struct

import build_gx_carddb as gx


def find_iso_entry(iso_path, target_rel):
    target_u = target_rel.strip("/").upper()
    with open(iso_path, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        rlbn = struct.unpack_from("<I", pvd[156:190], 2)[0]
        rsz = struct.unpack_from("<I", pvd[156:190], 10)[0]

        def walk(lbn, sz, prefix):
            f.seek(lbn * 2048)
            d = f.read(sz)
            p = 0
            while p < len(d):
                rl = d[p]
                if rl == 0:
                    p = ((p // 2048) + 1) * 2048
                    continue
                el, = struct.unpack_from("<I", d, p + 2)
                es, = struct.unpack_from("<I", d, p + 10)
                fl, nl = d[p + 25], d[p + 32]
                nm = d[p + 33 : p + 33 + nl].decode("ascii", "replace").split(";")[0]
                if nm not in ("\x00", "\x01"):
                    full = f"{prefix}/{nm}" if prefix else nm
                    if fl & 2:
                        hit = walk(el, es, full)
                        if hit:
                            return hit
                    elif full.upper() == target_u:
                        return (el, es)
                p += rl
            return None

        res = walk(rlbn, rsz, "")
    if not res:
        raise RuntimeError(f"Missing {target_rel} in {iso_path}")
    return res


def parse_ehp_offsets(raw):
    cnt, = struct.unpack_from("<I", raw, 12)
    by_off = {}
    ordered = []
    for i in range(cnt):
        noff, doff = struct.unpack_from("<II", raw, 16 + i * 8)
        end = raw.find(b"\x00", noff)
        nm = raw[noff:end].decode("ascii")
        sz, = struct.unpack_from("<I", raw, end + 1)
        by_off[doff] = nm
        ordered.append((nm, raw[doff : doff + sz]))
    return ordered, by_off


def action_family(fname):
    stem = fname[:-7] if fname.endswith(".tmt.gz") else fname
    fam = re.sub(r"\d+$", "", stem)
    if fam.startswith("D_"):
        fam = fam[2:]
    return fam


def pad_wordstbl_tf3_to_tf1(data, target_cnt=146):
    cnt, toff, sbase = struct.unpack_from("<3I", data, 0)
    if cnt >= target_cnt:
        return data
    old_offs = list(struct.unpack_from(f"<{cnt}I", data, toff))
    # First entry (index 0) in TF3 wordstbl is "" (offset 0) -> reuse offset 0 for padding
    pad_off = old_offs[0] if old_offs else 0
    new_offs = old_offs + [pad_off] * (target_cnt - cnt)
    extra_bytes = (target_cnt - cnt) * 4
    new_sbase = sbase + extra_bytes
    hdr = struct.pack("<4I", target_cnt, toff, new_sbase, 0)[:sbase - toff if toff == 12 else 12]
    # Header is 12 or 16 bytes (usually toff == 12, pad to sbase if sbase > toff + cnt*4)
    out = bytearray()
    out.extend(struct.pack("<3I", target_cnt, toff, new_sbase))
    if toff > 12:
        out.extend(data[12:toff])
    out.extend(struct.pack(f"<{target_cnt}I", *new_offs))
    pre_str_pad = sbase - (toff + cnt * 4)
    if pre_str_pad > 0:
        out.extend(b"\x00" * pre_str_pad)
    out.extend(data[sbase:])
    return bytes(out)


def find_gim_chunk(gim, target_cid):
    p = 16
    while p + 16 <= len(gim):
        cid, _, csz, nxt = struct.unpack_from("<HHII", gim, p)
        if cid == target_cid:
            data_rel = struct.unpack_from("<I", gim, p + 16 + 28)[0]
            data_off = p + 16 + data_rel
            return data_off, p + csz
        if csz == 0:
            break
        p += nxt if cid in (2, 3) else csz
    raise RuntimeError(f"GIM missing chunk 0x{target_cid:04x}")


def build_mini_bu_from_tf3(tf3_face_gim, tf1_mini_template):
    """Copy the first 40x40 portrait from the TF3 atlas into TF1's HUD sprite."""
    src_px_off, src_px_end = find_gim_chunk(tf3_face_gim, 4)
    src_pal_off, src_pal_end = find_gim_chunk(tf3_face_gim, 5)
    dst_px_off, dst_px_end = find_gim_chunk(tf1_mini_template, 4)
    dst_pal_off, dst_pal_end = find_gim_chunk(tf1_mini_template, 5)

    assert src_px_end - src_px_off == 128 * 128
    assert dst_px_end - dst_px_off == 64 * 64
    assert src_pal_end - src_pal_off == 1024
    assert dst_pal_end - dst_pal_off == 1024

    palette = tf3_face_gim[src_pal_off:src_pal_end]
    transparent = next(i for i in range(256) if palette[i * 4 + 3] == 0)
    src_px = gx._unswizzle_8bpp(tf3_face_gim[src_px_off:src_px_end], 128, 128)
    dst_px = bytearray([transparent]) * (64 * 64)
    for y in range(40):
        dst_px[y * 64:y * 64 + 40] = src_px[y * 128:y * 128 + 40]

    out = bytearray(tf1_mini_template)
    out[dst_pal_off:dst_pal_end] = palette
    out[dst_px_off:dst_px_end] = gx._swizzle_8bpp(dst_px, 64, 64)
    return bytes(out)


def convert_cutin_yuberu(tf1_iso, tf3_iso, out_path):
    l1, s1 = find_iso_entry(tf1_iso, "PSP_GAME/USRDIR/DUEL/CUTIN_JYUDAI01.EHP")
    l3, s3 = find_iso_entry(tf3_iso, "PSP_GAME/USRDIR/DUEL/CUTIN_YUBERU01.EHP")
    lf, sf = find_iso_entry(tf3_iso, "PSP_GAME/USRDIR/FIELD/FACEICON/MINI_BUP_YUBEL_0.GIM")

    raw1 = gx.read_iso_slice(tf1_iso, l1, s1)
    raw3 = gx.read_iso_slice(tf3_iso, l3, s3)
    raw_face = gx.read_iso_slice(tf3_iso, lf, sf)

    ord1, by_off1 = parse_ehp_offsets(raw1)
    m1 = dict(ord1)
    m3 = dict(gx.parse_ehp(raw3))

    # Build family -> sorted list of Yubel .tmt.gz files (non-etc)
    yub_tmts = sorted(k for k in m3 if k.endswith(".tmt.gz") and not k.endswith("-etc.tmt.gz"))
    by_fam = {}
    for fn in yub_tmts:
        by_fam.setdefault(action_family(fn), []).append(fn)

    fam_cursor = {}

    def map_tmt_name(tf1_name):
        if tf1_name == "draw02.tmt.gz":
            return "draw204.tmt.gz"
        if tf1_name in m3:
            return tf1_name
        fam = action_family(tf1_name)
        if fam not in by_fam:
            alias = {
                "fieldMagic": "fieldInvoke",
                "mainFieldInvoke": "fieldInvoke",
            }.get(fam, "posture")
            fam = alias if alias in by_fam else next(iter(by_fam))
        pool = by_fam[fam]
        idx = fam_cursor.get(fam, 0)
        fam_cursor[fam] = idx + 1
        return pool[idx % len(pool)]

    def build_slot_map(ptrs_bytes):
        slots = struct.unpack_from(f"<{len(ptrs_bytes)//4}I", ptrs_bytes, 0)
        mapping = {}
        for i, off in enumerate(slots):
            if off == 0 or off == 0xFFFFFFFF:
                mapping[i] = off
            else:
                mapping[i] = map_tmt_name(by_off1[off])
        return mapping

    all_slots = build_slot_map(m1["all-ptrs.txt"])
    char_slots = build_slot_map(m1["cutin_jyudai01-ptrs.txt"])

    # Subfiles for Yubel TF1 EHP (include 0000.gim & 4006.gim referenced by cutin-chara-base.tms!)
    entries = {}
    for k, v in m3.items():
        if k.endswith(".tmt.gz"):
            entries[k] = v

    entries["cutin-chara-yuberu01-base.tms"] = m3["cutin-chara-base.tms"]
    entries["0000.gim"] = m3["0000.gim"]
    entries["4006.gim"] = m3["4006.gim"]
    entries["yubel01.gim"] = m3["yubel01.gim"]
    entries["card_side.gim"] = m3["card_side.gim"]
    entries["duel_disc.gim"] = m3["duel_disc.gim"]
    entries["duel_disc_drk.gim"] = m3["duel_disc_drk.gim"]
    entries["duel_disc_02.gim"] = m3["duel_disc.gim"]
    entries["mini_bu_002.gim"] = build_mini_bu_from_tf3(raw_face, m1["mini_bu_002.gim"])
    entries["ryusen01.ehf"] = m3["ryusen01.ehf"]
    entries["ryusen01.tmf"] = m3["ryusen01.tmf"]
    entries["ryusen010001.gim"] = m3["ryusen010001.gim"]
    entries["ryusen010003.gim"] = m3["ryusen010003.gim"]
    entries["voice01.vtmt.gz"] = m3["voice01.vtmt.gz"]
    # Keep TF1's 864-byte voice ID remap table so modduel_draw indexes validly
    entries["chr_voiceidchgtbl.bin"] = m1["chr_voiceidchgtbl.bin"]

    for lang_suf in ("e", "f", "g", "i", "j", "s"):
        wk = f"chr_wordstbl_{lang_suf}.bin"
        if wk in m3:
            entries[wk] = pad_wordstbl_tf3_to_tf1(m3[wk], 146)

    # Zero-initialized ptr placeholders with exact TF1 sizes
    entries["_info-ptrs.txt"] = b"\x00" * 16
    entries["_kao-ptrs.txt"] = b"\x00" * 8
    entries["all-ptrs.txt"] = b"\x00" * len(m1["all-ptrs.txt"])
    entries["alletc-ptrs.txt"] = b"\x00" * len(m1["alletc-ptrs.txt"])
    entries["cutin_yuberu01-ptrs.txt"] = b"\x00" * len(m1["cutin_jyudai01-ptrs.txt"])
    entries["cutin_yuberu01etc-ptrs.txt"] = b"\x00" * len(m1["cutin_jyudai01etc-ptrs.txt"])

    ordered_names = sorted(entries.keys(), key=str.lower)
    pass1 = gx.build_ehp([(nm, entries[nm]) for nm in ordered_names])
    _, by_off_p1 = parse_ehp_offsets(pass1)
    off_of = {nm: off for off, nm in by_off_p1.items()}

    def pack_ptrs(slots_dict, count, etc=False):
        out = []
        for i in range(count):
            val = slots_dict[i]
            if isinstance(val, int):
                out.append(val)
            else:
                target = val.replace(".tmt.gz", "-etc.tmt.gz") if etc else val
                out.append(off_of[target] if target in off_of else 0)
        return struct.pack(f"<{count}I", *out)

    entries["_info-ptrs.txt"] = struct.pack(
        "<4I",
        off_of["cutin-chara-yuberu01-base.tms"],
        off_of["cutin_yuberu01-ptrs.txt"],
        off_of["cutin_yuberu01etc-ptrs.txt"],
        0xFFFFFFFF,
    )
    entries["_kao-ptrs.txt"] = struct.pack("<2I", off_of["mini_bu_002.gim"], 0xFFFFFFFF)
    entries["all-ptrs.txt"] = pack_ptrs(all_slots, len(m1["all-ptrs.txt"]) // 4, etc=False)
    entries["alletc-ptrs.txt"] = pack_ptrs(all_slots, len(m1["alletc-ptrs.txt"]) // 4, etc=True)
    entries["cutin_yuberu01-ptrs.txt"] = pack_ptrs(
        char_slots, len(m1["cutin_jyudai01-ptrs.txt"]) // 4, etc=False
    )
    entries["cutin_yuberu01etc-ptrs.txt"] = pack_ptrs(
        char_slots, len(m1["cutin_jyudai01etc-ptrs.txt"]) // 4, etc=True
    )

    final_ehp = gx.build_ehp([(nm, entries[nm]) for nm in ordered_names])
    _, by_off_p2 = parse_ehp_offsets(final_ehp)
    off_of2 = {nm: off for off, nm in by_off_p2.items()}
    assert off_of2 == off_of, "Repacked EHP subfile offsets shifted unexpectedly"

    # Donor cutin_abdos01.ehp in TF1.iso is 1,471,328 bytes; stay <= donor & zero-pad to exact size
    if len(final_ehp) > 1471328:
        raise RuntimeError(
            f"cutin_yuberu01.ehp ({len(final_ehp)} B) exceeds cutin_abdos01.ehp donor size (1,471,328 B)"
        )
    if len(final_ehp) < 1471328:
        final_ehp = final_ehp + b"\x00" * (1471328 - len(final_ehp))
    with open(out_path, "wb") as f:
        f.write(final_ehp)
    return len(final_ehp)


def build_yubel_deck_header(gx_data_dir, out_header_path):
    boot_path = os.path.join(gx_data_dir, "tf3_BOOT.BIN")
    id_map_path = os.path.join(gx_data_dir, "gx_id_map.h")

    txt = open(id_map_path, "r", encoding="utf-8").read()
    m = re.search(
        r"g_gx_tf3_to_tf1_kid\s*\[[^\]]+\]\s*=\s*\{([^}]+)\}", txt, re.DOTALL
    )
    tf3_to_tf1 = [int(x) for x in re.findall(r"\d+", m.group(1))]

    boot = open(boot_path, "rb").read()
    ehp_pos = boot.find(b"EHP\x03")
    rcp_raw = None
    while ehp_pos != -1:
        sz, _, cnt = struct.unpack_from("<3I", boot, ehp_pos + 4)
        if cnt > 100:
            ents = dict(gx.parse_ehp(boot[ehp_pos : ehp_pos + sz]))
            if "RCP205.ydc" in ents:
                rcp_raw = ents["RCP205.ydc"]
                break
        ehp_pos = boot.find(b"EHP\x03", ehp_pos + 4)
    if rcp_raw is None:
        raise RuntimeError("Could not locate RCP205.ydc in tf3_BOOT.BIN")

    # YDC layout: 8-byte header + main_cnt(u16) + main[main_cnt] + extra_cnt(u16) + extra + side_cnt(u16) + side
    u16s = list(struct.unpack_from(f"<{len(rcp_raw)//2}H", rcp_raw, 0))
    out_u16 = list(u16s[:4])
    p = 4
    for section in range(3):
        if p >= len(u16s):
            out_u16.append(0)
            continue
        cnt = u16s[p]
        p += 1
        out_u16.append(cnt)
        for _ in range(cnt):
            k3 = u16s[p]
            p += 1
            k1 = tf3_to_tf1[k3] if k3 < len(tf3_to_tf1) else 0
            if k1 == 0:
                raise RuntimeError(f"Unmapped TF3 card KID {k3} in RCP205.ydc")
            out_u16.append(k1)

    conv = struct.pack(f"<{len(out_u16)}H", *out_u16)
    hex_rows = []
    for i in range(0, len(conv), 12):
        hex_rows.append("    " + ", ".join(f"0x{b:02x}u" for b in conv[i : i + 12]))

    hdr = (
        "/* Auto-generated by tools/build_tf3_chars.py -- do not edit. */\n"
        "#ifndef SETO_GX_YUBEL_DECK_H\n"
        "#define SETO_GX_YUBEL_DECK_H\n\n"
        "#include <stdint.h>\n\n"
        f"#define GX_YUBEL_YDC_SIZE {len(conv)}u\n"
        "static const uint8_t g_gx_yubel_ydc[GX_YUBEL_YDC_SIZE] = {\n"
        + ",\n".join(hex_rows)
        + "\n};\n\n"
        "#endif /* SETO_GX_YUBEL_DECK_H */\n"
    )
    with open(out_header_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(hdr)
    return len(conv), out_u16[4]


YUBEL_VOICE_ACTION_MAP = {
    1: (390, 0),    # duel start
    2: (387, 1),    # turn start
    3: (387, 24),   # draw
    4: (387, 122),  # set spell or trap
    5: (387, 37),   # activate from hand
    6: (387, 31),   # activate on the field
    7: (387, 31),
    8: (387, 125),  # set monster
    9: (387, 75),   # summon
    10: (387, 75),
    11: (387, 106), # attack
    12: (387, 128), # end turn
    13: (387, 131), # damage
    14: (387, 137), # heavy damage
    15: (387, 136), # effect damage
    16: (391, 0),   # duel win
    17: (392, 0),   # duel lose
    18: (393, 0),   # duel draw
    19: (387, 106), # attack
    20: (387, 31),  # activate on the field
    21: (387, 37),  # signature activation from hand
    22: (387, 75),  # summon
    23: (387, 75),  # summon
    24: (387, 143), # shock
}

YUBEL_TF3_ANIM_SLOT = {
    1: 516,   # duelStart204
    16: 661,  # win204
    17: 589,  # lose204
    18: 448,  # draw204
}


def _read_tf3_voice_triggers(tf3_iso):
    try:
        lbn, sz = find_iso_entry(tf3_iso, "PSP_GAME/USRDIR/gmodule/rel_duel_draw.prx")
    except Exception:
        return {}
    with open(tf3_iso, "rb") as f:
        f.seek(lbn * 2048)
        prx = f.read(sz)
    pat = struct.pack("<3I", 8, 0xFFFFD8F2, 0xFFFFD8F1)
    off = prx.find(pat)
    if off < 4:
        return {}
    triggers = {}
    p = off - 4
    while p + 36 <= len(prx):
        vals = struct.unpack_from("<9I", prx, p)
        if vals[0] >= 2000 or vals[1] >= 1000:
            break
        if 0xFFFFD8F2 not in vals[2:] and 0xFFFFD8F1 not in vals[2:]:
            break
        triggers[vals[0]] = vals[1]
        p += 36
    return triggers


def _read_yubel_voice_banks(iso_path, need_banks):
    try:
        snd_lbn, snd_sz = find_iso_entry(iso_path, "PSP_GAME/USRDIR/SND/PSP_SNDDAT.BIN")
    except Exception:
        return {}
    banks = {}
    end_off = (snd_lbn * 2048) + snd_sz
    with open(iso_path, "rb") as f:
        pos = snd_lbn * 2048
        while pos < end_off and len(banks) < len(need_banks):
            f.seek(pos)
            hdr = f.read(16)
            if len(hdr) < 16 or hdr[:2] != b"SP":
                break
            bid, span, _ = struct.unpack_from("<HII", hdr, 2)
            if span == 0:
                break
            if bid in need_banks:
                f.seek(pos)
                banks[bid] = f.read(span)
            pos += span
    return banks


def _read_cue_riff(banks, bank_id, slot):
    raw = banks.get(bank_id)
    if not raw or len(raw) < 0x30:
        return b""
    data_off, = struct.unpack_from("<I", raw, 12)
    nslots = (data_off - 0x30) // 32
    if slot < 0 or slot >= nslots:
        return b""
    rel_off, = struct.unpack_from("<I", raw, 0x30 + slot * 32 + 8)
    p = data_off + rel_off
    if p + 8 > len(raw):
        return b""
    sz, = struct.unpack_from("<I", raw, p)
    if p + 4 + sz > len(raw) or raw[p + 4 : p + 8] != b"RIFF":
        return b""
    return raw[p + 4 : p + 4 + sz]


def _bank_block_align(banks, bank_id=387, slot=1):
    riff = _read_cue_riff(banks, bank_id, slot)
    if len(riff) < 12 or riff[:4] != b"RIFF" or riff[8:12] != b"WAVE":
        return 0
    pos = 12
    while pos + 8 <= len(riff):
        cid = riff[pos : pos + 4]
        csz, = struct.unpack_from("<I", riff, pos + 4)
        if cid == b"fmt " and pos + 8 + 14 <= len(riff) and csz >= 14:
            return struct.unpack_from("<H", riff, pos + 8 + 12)[0]
        pos += 8 + ((csz + 1) & ~1)
    return 0


def extract_yubel_voice(tf3_iso, out_path, voice_iso=None):
    """Extract Yubel's TF3 PSP_SNDDAT.BIN RIFF clips & trigger frames into YVB2."""
    need_banks = {b for b, _ in YUBEL_VOICE_ACTION_MAP.values()}
    cand = voice_iso or tf3_iso
    banks = _read_yubel_voice_banks(cand, need_banks)
    req_banks = (387, 390, 391, 392)

    if not voice_iso and _bank_block_align(banks) < 240:
        tf3_abs = os.path.abspath(tf3_iso)
        iso_dir = os.path.dirname(tf3_abs)
        for name in sorted(os.listdir(iso_dir)):
            if not name.lower().endswith(".iso"):
                continue
            sib = os.path.join(iso_dir, name)
            if os.path.abspath(sib) == tf3_abs or not os.path.isfile(sib):
                continue
            sib_banks = _read_yubel_voice_banks(sib, need_banks)
            if all(r in sib_banks for r in req_banks):
                ba = _bank_block_align(sib_banks)
                if ba >= 240:
                    banks = sib_banks
                    print(f"Using Japanese voice banks from {sib} (ba={ba})")
                    break

    for req in req_banks:
        if req not in banks:
            raise RuntimeError(f"Missing Yubel voice bank {req} in {cand}")

    triggers = _read_tf3_voice_triggers(tf3_iso)
    max_action = max(YUBEL_VOICE_ACTION_MAP) + 1
    hdr_size = 8 + max_action * 12
    blob = bytearray()
    dedup = {}
    entries = []
    for action in range(max_action):
        spec = YUBEL_VOICE_ACTION_MAP.get(action)
        if not spec:
            entries.append((0, 0, 8))
            continue
        trig = triggers.get(YUBEL_TF3_ANIM_SLOT.get(action, -1), 8)
        if spec not in dedup:
            riff = _read_cue_riff(banks, *spec)
            if not riff:
                dedup[spec] = (0, 0)
            else:
                while len(blob) & 3:
                    blob.append(0)
                off = hdr_size + len(blob)
                blob.extend(riff)
                dedup[spec] = (off, len(riff))
        off, sz = dedup[spec]
        entries.append((off, sz, trig))

    out = bytearray()
    out.extend(b"YVB2")
    out.extend(struct.pack("<I", max_action))
    for off, sz, trig in entries:
        out.extend(struct.pack("<III", off, sz, trig))
    out.extend(blob)

    with open(out_path, "wb") as f:
        f.write(out)
    return len(out), sum(1 for _, sz, _ in entries if sz > 0)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf1-iso", required=True)
    ap.add_argument("--tf3-iso", required=True)
    ap.add_argument("--tf3-voice-iso", default=None)
    ap.add_argument("--gx-data-dir", default=os.path.join(root, "build", "gx_data"))
    args = ap.parse_args()

    os.makedirs(args.gx_data_dir, exist_ok=True)
    cutin_sz = convert_cutin_yuberu(
        args.tf1_iso, args.tf3_iso, os.path.join(args.gx_data_dir, "cutin_yuberu01.ehp")
    )
    deck_sz, main_cnt = build_yubel_deck_header(
        args.gx_data_dir, os.path.join(args.gx_data_dir, "gx_yubel_deck.h")
    )
    voice_sz, voice_cnt = extract_yubel_voice(
        args.tf3_iso, os.path.join(args.gx_data_dir, "yubel_voice.bin"), voice_iso=args.tf3_voice_iso
    )
    print(
        f"TF3 Stage-1 Yubel built: cutin_yuberu01.ehp={cutin_sz:,}B/1,471,328B, "
        f"gx_yubel_deck.h={deck_sz}B (main={main_cnt} cards), "
        f"yubel_voice.bin={voice_sz:,}B ({voice_cnt} actions)"
    )


if __name__ == "__main__":
    main()
