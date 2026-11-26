#!/usr/bin/env python3
"""Extract lightweight PT-BR translation data from TF1-BR.iso and TF3-BR.iso.

Outputs to lang/pt-br/:
  - cards_ptbr.json.gz       : TF1 card names/descriptions (idx 1..2479),
                               TF1 duel dialog tables (DLG_Indx_E / DLG_Text_E),
                               and TF3 card names/descriptions keyed by TF3 KID.
  - ehp_text_overrides.zip   : Only the changed non-media subfiles (e.g. .bin,
                               .bin.gz, .dat) from TF1-BR.iso vs TF1.iso,
                               plus manifest.json mapping LBN -> iso_path/subfiles.

Requires the original and PT-BR ISOs only when regenerating lang/pt-br/;
end users only need lang/pt-br/ (committed) + their TF1.iso and TF3.iso.
"""
import argparse
import base64
import gzip
import json
import os
import struct
import zipfile

import build_gx_carddb as gx

SKIP_MEDIA_EXTS = (".gmo", ".at3", ".pmf", ".png")
START_ALL_EHP = "PSP_GAME/USRDIR/DUEL/START/START_ALL.EHP"
SKIP_OTHER_LANG_SUFFIXES = ("_f.bin", "_g.bin", "_i.bin", "_s.bin", "_j.bin", "_j.ehf")
CARDINFO_PATH = "PSP_GAME/USRDIR/DUELSYS/CARDINFO_ENG.EHP"

RESULT_E_PTBR_FIXES = {
    254: "1º Round",
    255: "2º Round",
    256: "3º Round",
    257: "Gostaria de tentar novamente?\nDesistir aqui fará com que todos os dados não salvos sejam perdidos.",
    258: "Duelar novamente com as mesmas configurações?",
    259: "Aguardando a decisão do outro jogador.\nPor favor, aguarde um momento.",
    260: "O outro jogador não escolheu duelar novamente.\nO duelo será encerrado.",
    261: "Cards-Chave Destruídos",
    262: "Bônus de Destruição de Card-Chave",
    263: 'Invocou "Maligno Raiz do Medo"',
    264: 'Invocou "Superdragão Quimeratech"',
    265: 'Usou "Retirada do Escorpião Negro"',
    266: 'Usou "Portão da Ilusão"',
    267: "Invocou todas as Bestas Sagradas e venceu o duelo.",
    268: 'Usou "Retirada do Escorpião Negro" e venceu o duelo.',
    269: "Recorde",
    270: "Bônus",
    271: "Desafio",
}


def repair_strtbl(en_bytes, br_bytes, ptbr_overrides=None):
    """Fill empty BR entries or broken BR strTbl headers from EN / PT-BR overrides."""
    if len(en_bytes) < 16:
        return br_bytes
    cnt, toff, sbase = struct.unpack_from("<3I", en_bytes, 0)
    if not (1 <= cnt <= 5000 and toff == 12 and sbase == 12 + cnt * 4 and sbase < len(en_bytes)):
        return br_bytes

    if len(br_bytes) < 16:
        return en_bytes
    c2, t2, sb2 = struct.unpack_from("<3I", br_bytes, 0)
    if not (t2 == 12 and sb2 == 12 + c2 * 4 and sb2 < len(br_bytes) and c2 >= cnt):
        return en_bytes

    offs_en = struct.unpack_from(f"<{cnt}I", en_bytes, toff)
    offs_br = struct.unpack_from(f"<{c2}I", br_bytes, t2)
    ptbr_overrides = ptbr_overrides or {}

    strings = []
    changed = False
    for i in range(cnt):
        s_en = gx.read_utf16_at(en_bytes, sbase + offs_en[i])
        s_br = gx.read_utf16_at(br_bytes, sb2 + offs_br[i])
        if s_en and not s_br:
            s_br = ptbr_overrides.get(i, s_en)
            changed = True
        strings.append(s_br)

    if not changed:
        return br_bytes

    new_sbase = 12 + cnt * 4
    str_blob = bytearray()
    new_offs = []
    empty_off = None
    if strings and strings[0] == "":
        empty_off = 0
        str_blob.extend(b"\x00\x00")
        new_offs.append(0)
        start_i = 1
    else:
        start_i = 0
    for s in strings[start_i:]:
        if s == "" and empty_off is not None:
            new_offs.append(empty_off)
        else:
            off = len(str_blob)
            if s == "":
                empty_off = off
            str_blob.extend(s.encode("utf-16-le") + b"\x00\x00")
            new_offs.append(off)
    return struct.pack("<3I", cnt, 12, new_sbase) + struct.pack(f"<{cnt}I", *new_offs) + bytes(str_blob)


def walk_iso(iso_path):
    """Return dict mapping upper-case ISO path -> (orig_path, lbn, size)."""
    files = {}
    with open(iso_path, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        root_rec = pvd[156:190]
        root_lbn = struct.unpack_from("<I", root_rec, 2)[0]
        root_sz = struct.unpack_from("<I", root_rec, 10)[0]

        def walk_dir(lbn, sz, prefix):
            f.seek(lbn * 2048)
            data = f.read(sz)
            pos = 0
            while pos < len(data):
                rec_len = data[pos]
                if rec_len == 0:
                    pos = ((pos // 2048) + 1) * 2048
                    continue
                e_lbn = struct.unpack_from("<I", data, pos + 2)[0]
                e_sz = struct.unpack_from("<I", data, pos + 10)[0]
                flags = data[pos + 25]
                nlen = data[pos + 32]
                name = data[pos + 33 : pos + 33 + nlen].decode("ascii", "replace")
                if name not in ("\x00", "\x01"):
                    if ";" in name:
                        name = name.split(";")[0]
                    full = f"{prefix}/{name}" if prefix else name
                    if flags & 2:
                        walk_dir(e_lbn, e_sz, full)
                    else:
                        files[full.upper()] = (full, e_lbn, e_sz)
                pos += rec_len

        walk_dir(root_lbn, root_sz, "")
    return files


def extract_tf1_cards(tf1_br_iso, tf1_br_files):
    _, lbn, sz = tf1_br_files[CARDINFO_PATH]
    raw = gx.read_iso_slice(tf1_br_iso, lbn, sz)
    ci = dict(gx.parse_ehp(raw))

    indx = ci["CARD_Indx_E.bin"]
    name_buf = ci["CARD_Name_E.bin"]
    desc_buf = ci["CARD_Desc_E.bin"]
    n_slots = len(indx) // 8 - 1

    tf1_cards = {}
    for idx in range(1, n_slots):
        noff, doff = struct.unpack_from("<II", indx, idx * 8)
        nm = gx.read_utf16_at(name_buf, noff)
        ds = gx.read_utf16_at(desc_buf, doff)
        tf1_cards[str(idx)] = [nm, ds]

    dlg_indx_b64 = base64.b64encode(ci["DLG_Indx_E.bin"]).decode("ascii")
    dlg_text_b64 = base64.b64encode(ci["DLG_Text_E.bin"]).decode("ascii")
    return tf1_cards, dlg_indx_b64, dlg_text_b64


def extract_tf3_cards(tf3_br_iso, tf3_br_files):
    _, lbn, sz = tf3_br_files[CARDINFO_PATH]
    raw = gx.read_iso_slice(tf3_br_iso, lbn, sz)
    ci = dict(gx.parse_ehp(raw))
    cards_list, _ = gx.decode_tf3_cards(ci)

    tf3_cards = {}
    for idx in range(1, len(cards_list)):
        kid3, nm, ds, _, _, _ = cards_list[idx]
        tf3_cards[str(kid3)] = [nm, ds]
    tf3_dlg_indx_b64 = base64.b64encode(ci["DLG_Indx_E.bin"]).decode("ascii")
    tf3_dlg_text_b64 = base64.b64encode(ci["DLG_Text_E.bin"]).decode("ascii")
    return tf3_cards, tf3_dlg_indx_b64, tf3_dlg_text_b64


def extract_ehp_overrides(tf1_iso, tf1_files, tf1_br_iso, tf1_br_files, out_zip_path):
    manifest = {}
    total_subfiles = 0
    total_raw_bytes = 0

    with zipfile.ZipFile(out_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for key in sorted(set(tf1_files) & set(tf1_br_files)):
            if key == CARDINFO_PATH or not key.endswith(".EHP"):
                continue
            orig_path, lbn_en, sz_en = tf1_files[key]
            _, lbn_br, sz_br = tf1_br_files[key]

            raw_en = gx.read_iso_slice(tf1_iso, lbn_en, sz_en)
            raw_br = gx.read_iso_slice(tf1_br_iso, lbn_br, sz_br)
            if raw_en == raw_br:
                continue

            try:
                map_en = dict(gx.parse_ehp(raw_en))
                map_br = dict(gx.parse_ehp(raw_br))
            except ValueError:
                continue

            lbn_hex = f"{lbn_en:08x}"
            changed_subs = []
            for sub_name, sub_en in map_en.items():
                if sub_name not in map_br:
                    continue
                sub_lower = sub_name.lower()
                if sub_lower.endswith(SKIP_MEDIA_EXTS):
                    continue
                if sub_lower.endswith((".gim", ".ehf")):
                    if not (key == START_ALL_EHP and sub_lower.startswith("jyanken20_")):
                        continue
                if sub_lower.endswith(SKIP_OTHER_LANG_SUFFIXES):
                    continue
                sub_br = map_br[sub_name]
                if sub_lower.endswith(".bin"):
                    ovr = (
                        RESULT_E_PTBR_FIXES
                        if key == "PSP_GAME/USRDIR/DUEL/RESULT/RESULT_E.EHP" and sub_lower == "strtbl.bin"
                        else None
                    )
                    sub_br = repair_strtbl(sub_en, sub_br, ovr)
                if sub_br == sub_en:
                    continue
                zf.writestr(f"{lbn_hex}/{sub_name}", sub_br)
                changed_subs.append(sub_name)
                total_subfiles += 1
                total_raw_bytes += len(sub_br)

            if changed_subs:
                manifest[lbn_hex] = {
                    "iso_path": orig_path,
                    "lbn": lbn_en,
                    "en_size": sz_en,
                    "subfiles": changed_subs,
                }

        zf.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    return len(manifest), total_subfiles, total_raw_bytes


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf1-iso", default=os.path.join(root, "tagforce iso", "TF1.iso"))
    ap.add_argument("--tf1-br-iso", default=os.path.join(root, "tagforce iso", "TF1-BR.iso"))
    ap.add_argument("--tf3-br-iso", default=os.path.join(root, "tagforce iso", "TF3-BR.iso"))
    ap.add_argument("--out-dir", default=os.path.join(root, "lang", "pt-br"))
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    tf1_files = walk_iso(args.tf1_iso)
    tf1_br_files = walk_iso(args.tf1_br_iso)
    tf3_br_files = walk_iso(args.tf3_br_iso)

    tf1_cards, dlg_indx_b64, dlg_text_b64 = extract_tf1_cards(args.tf1_br_iso, tf1_br_files)
    tf3_cards, tf3_dlg_indx_b64, tf3_dlg_text_b64 = extract_tf3_cards(args.tf3_br_iso, tf3_br_files)

    cards_payload = {
        "lang": "pt-br",
        "tf1_cards": tf1_cards,
        "tf3_cards": tf3_cards,
        "dlg_indx_b64": dlg_indx_b64,
        "dlg_text_b64": dlg_text_b64,
        "tf3_dlg_indx_b64": tf3_dlg_indx_b64,
        "tf3_dlg_text_b64": tf3_dlg_text_b64,
    }
    cards_gz_path = os.path.join(args.out_dir, "cards_ptbr.json.gz")
    with gzip.open(cards_gz_path, "wt", encoding="utf-8", compresslevel=9) as gz:
        json.dump(cards_payload, gz, ensure_ascii=False, separators=(",", ":"))

    zip_path = os.path.join(args.out_dir, "ehp_text_overrides.zip")
    n_ehps, n_subs, raw_bytes = extract_ehp_overrides(
        args.tf1_iso, tf1_files, args.tf1_br_iso, tf1_br_files, zip_path
    )

    print(f"cards_ptbr.json.gz     : {os.path.getsize(cards_gz_path):,} B "
          f"(TF1={len(tf1_cards)}, TF3={len(tf3_cards)})")
    print(f"ehp_text_overrides.zip : {os.path.getsize(zip_path):,} B "
          f"({n_ehps} EHPs, {n_subs} text subfiles, {raw_bytes:,} B raw)")
    for sample_idx in ("1", "2", "10"):
        nm, ds = tf1_cards[sample_idx]
        print(f"  TF1[{sample_idx}] {nm} :: {ds[:70]}")
    sample_kids = sorted(tf3_cards, key=int)[-3:]
    for sk in sample_kids:
        nm, ds = tf3_cards[sk]
        print(f"  TF3[{sk}] {nm} :: {ds[:70]}")


if __name__ == "__main__":
    main()
