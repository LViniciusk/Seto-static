#!/usr/bin/env python3
"""Apply Phase C VFS & 2480->3480 / 6958->7958 patches idempotently."""
import os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def patch_exact(rel_path, old, new, label):
    p = os.path.join(ROOT, rel_path)
    raw = open(p, "rb").read()
    crlf = b"\r\n" in raw
    txt = raw.decode("utf-8").replace("\r\n", "\n")
    old_n = old.replace("\r\n", "\n")
    new_n = new.replace("\r\n", "\n")
    if new_n in txt and old_n not in txt:
        print(f"  [already] {label} ({rel_path})")
        return
    cnt = txt.count(old_n)
    if cnt != 1:
        raise RuntimeError(f"Expected 1 match for {label} in {rel_path}, got {cnt}")
    out = txt.replace(old_n, new_n, 1)
    if crlf:
        out = out.replace("\n", "\r\n")
    with open(p, "wb") as f:
        f.write(out.encode("utf-8"))
    print(f"  [patched] {label} ({rel_path})")

print("=== 1. iofilemgr.c VFS overrides ===")
iofile_path = os.path.join(ROOT, "build/deps/psprecomp/src/hle/iofilemgr.c")
if "gx_resolve_override" in open(iofile_path, "r", encoding="utf-8").read():
    print("  [already] iofilemgr VFS overrides (included in psprecomp patch)")
else:
    patch_exact(
        "build/deps/psprecomp/src/hle/iofilemgr.c",
        """static FILE *open_lbn(const char *guest, uint64_t *start, uint64_t *end) {
    unsigned long lbn, size;
    if (sscanf(guest, "disc0:/sce_lbn0x%lx_size0x%lx", &lbn, &size) != 2)
        return NULL;
    if (!g_umd[0]) return NULL;
    FILE *f = fopen(g_umd, "rb");
    if (!f) return NULL;
    uint64_t off = (uint64_t)lbn * 2048u;
    if (off > 0x7FFFFFFFull || fseek(f, (long)off, SEEK_SET) != 0) {
        fclose(f);
        return NULL;
    }
    *start = off;
    *end = off + (uint64_t)size;
    return f;
}

static void hle_Open(void) {
    char guest[512], host[1024];
    psp_str(psp_arg(0), guest, sizeof guest);
    uint32_t flags = psp_arg(1);

    const int raw = !strcmp(guest, "umd0:") || !strcmp(guest, "umd1:");
    FILE *f = NULL;
    uint64_t lbn_start = 0, lbn_end = 0;
    if (!strncmp(guest, "disc0:/sce_lbn0x", 16)) {
        f = open_lbn(guest, &lbn_start, &lbn_end);
        snprintf(host, sizeof host, "%s @ %llu", g_umd[0] ? g_umd : "(no disc image set)",
                 (unsigned long long)lbn_start);
    } else if (raw) {
        if (g_umd[0]) f = fopen(g_umd, "rb");
        snprintf(host, sizeof host, "%s", g_umd[0] ? g_umd : "(no disc image set)");
    } else {
        map_path(guest, host, sizeof host);
        /* The system font library opens its PGF files from flash0. A host
         * directory (a PSP flash0 dump or an emulator asset tree) stands in
         * for it when PSPRECOMP_FLASH0 names one. */
        if (!strncmp(guest, "flash0:/", 8)) {
            const char *root = getenv("PSPRECOMP_FLASH0");
            if (root)
                snprintf(host, sizeof host, "%s/%s", root, guest + 8);
        }""",
        """static int gx_ascii_ieq(const char *a, const char *b) {
    while (*a && *b) {
        unsigned char ca = (unsigned char)*a++, cb = (unsigned char)*b++;
        if (ca >= 'A' && ca <= 'Z') ca += 32;
        if (cb >= 'A' && cb <= 'Z') cb += 32;
        if (ca != cb) return 0;
    }
    return *a == *b;
}

static const char *gx_lbn_filename(unsigned long lbn) {
    switch (lbn) {
    case 0x4b1e0ul: return "cardinfo_eng.ehp";
    case 0x37d90ul: return "cardh_e.cip";
    case 0x39160ul: return "cardm_e.cip";
    case 0x39f30ul: return "deck_all_e.ehp";
    default:        return NULL;
    }
}

static const char *gx_guest_filename(const char *guest) {
    const char *p = guest;
    if (!strncmp(p, "disc0:", 6)) p += 6;
    else if (!strncmp(p, "umd0:", 5)) p += 5;
    while (*p == '/' || *p == '\\\\') p++;
    if (gx_ascii_ieq(p, "PSP_GAME/USRDIR/duelsys/cardinfo_eng.ehp")) return "cardinfo_eng.ehp";
    if (gx_ascii_ieq(p, "PSP_GAME/USRDIR/card/cardh_e.cip"))         return "cardh_e.cip";
    if (gx_ascii_ieq(p, "PSP_GAME/USRDIR/card/cardm_e.cip"))         return "cardm_e.cip";
    if (gx_ascii_ieq(p, "PSP_GAME/USRDIR/deck/all_e.ehp"))           return "deck_all_e.ehp";
    return NULL;
}

static int gx_resolve_override(const char *fname, char *out, size_t cap, uint64_t *out_sz) {
    if (!fname) return 0;
    const char *env = getenv("SETO_GX_DATA_DIR");
    const char *candidates[4];
    char buf[4][1024];
    int n = 0;
    if (env && env[0]) {
        snprintf(buf[n], sizeof buf[n], "%s/%s", env, fname);
        candidates[n] = buf[n]; n++;
    }
    snprintf(buf[n], sizeof buf[n], "build/gx_data/%s", fname);
    candidates[n] = buf[n]; n++;
    snprintf(buf[n], sizeof buf[n], "gx_data/%s", fname);
    candidates[n] = buf[n]; n++;
    snprintf(buf[n], sizeof buf[n], "%s/gx_data/%s", g_root, fname);
    candidates[n] = buf[n]; n++;

    for (int i = 0; i < n; i++) {
#ifdef _WIN32
        struct _stat64 st;
        if (_stat64(candidates[i], &st) == 0 && !(st.st_mode & _S_IFDIR)) {
            if (out) snprintf(out, cap, "%s", candidates[i]);
            if (out_sz) *out_sz = (uint64_t)st.st_size;
            return 1;
        }
#else
        struct stat st;
        if (stat(candidates[i], &st) == 0 && !S_ISDIR(st.st_mode)) {
            if (out) snprintf(out, cap, "%s", candidates[i]);
            if (out_sz) *out_sz = (uint64_t)st.st_size;
            return 1;
        }
#endif
    }
    return 0;
}

static FILE *open_lbn(const char *guest, uint64_t *start, uint64_t *end, char *ovr_host, size_t ovr_cap) {
    unsigned long lbn, size;
    if (sscanf(guest, "disc0:/sce_lbn0x%lx_size0x%lx", &lbn, &size) != 2)
        return NULL;
    uint64_t ovr_sz = 0;
    if (ovr_host) ovr_host[0] = '\\0';
    if (gx_resolve_override(gx_lbn_filename(lbn), ovr_host, ovr_cap, &ovr_sz)) {
        FILE *f = fopen(ovr_host, "rb");
        if (f) {
            *start = 0;
            *end = ovr_sz;
            if (getenv("PSPRECOMP_TRACE_IO"))
                fprintf(stderr, "io: VFS override LBN 0x%lx -> %s (%llu bytes)\\n",
                        lbn, ovr_host, (unsigned long long)ovr_sz);
            return f;
        }
    }
    if (!g_umd[0]) return NULL;
    FILE *f = fopen(g_umd, "rb");
    if (!f) return NULL;
    uint64_t off = (uint64_t)lbn * 2048u;
    if (off > 0x7FFFFFFFull || fseek(f, (long)off, SEEK_SET) != 0) {
        fclose(f);
        return NULL;
    }
    *start = off;
    *end = off + (uint64_t)size;
    return f;
}

static void hle_Open(void) {
    char guest[512], host[1024];
    psp_str(psp_arg(0), guest, sizeof guest);
    uint32_t flags = psp_arg(1);

    const int raw = !strcmp(guest, "umd0:") || !strcmp(guest, "umd1:");
    FILE *f = NULL;
    uint64_t lbn_start = 0, lbn_end = 0;
    if (!strncmp(guest, "disc0:/sce_lbn0x", 16)) {
        char ovr[1024] = "";
        f = open_lbn(guest, &lbn_start, &lbn_end, ovr, sizeof ovr);
        if (ovr[0])
            snprintf(host, sizeof host, "%s", ovr);
        else
            snprintf(host, sizeof host, "%s @ %llu", g_umd[0] ? g_umd : "(no disc image set)",
                     (unsigned long long)lbn_start);
    } else if (raw) {
        if (g_umd[0]) f = fopen(g_umd, "rb");
        snprintf(host, sizeof host, "%s", g_umd[0] ? g_umd : "(no disc image set)");
    } else {
        map_path(guest, host, sizeof host);
        uint64_t ovr_sz = 0;
        /* The system font library opens its PGF files from flash0. A host
         * directory (a PSP flash0 dump or an emulator asset tree) stands in
         * for it when PSPRECOMP_FLASH0 names one. */
        if (!strncmp(guest, "flash0:/", 8)) {
            const char *root = getenv("PSPRECOMP_FLASH0");
            if (root)
                snprintf(host, sizeof host, "%s/%s", root, guest + 8);
        } else if (gx_resolve_override(gx_guest_filename(guest), host, sizeof host, &ovr_sz)) {
            lbn_start = 0;
            lbn_end = ovr_sz;
        }""",
        "iofilemgr open_lbn + hle_Open",
    )

    patch_exact(
        "build/deps/psprecomp/src/hle/iofilemgr.c",
        """    unsigned long lbn, lbn_size;
    if (!strncmp(guest, "disc0:/sce_lbn0x", 16) &&
        sscanf(guest, "disc0:/sce_lbn0x%lx_size0x%lx", &lbn, &lbn_size) == 2) {
        fill_io_stat(stat_addr, 0, (uint64_t)lbn_size, 0, 0, 0);
        psp_ret(0);
        return;
    }

    map_path(guest, host, sizeof host);
    if (!strncmp(guest, "flash0:/", 8)) {
        const char *root = getenv("PSPRECOMP_FLASH0");
        if (root) snprintf(host, sizeof host, "%s/%s", root, guest + 8);
    }""",
        """    unsigned long lbn, lbn_size;
    if (!strncmp(guest, "disc0:/sce_lbn0x", 16) &&
        sscanf(guest, "disc0:/sce_lbn0x%lx_size0x%lx", &lbn, &lbn_size) == 2) {
        uint64_t sz = (uint64_t)lbn_size;
        uint64_t ovr_sz = 0;
        if (gx_resolve_override(gx_lbn_filename(lbn), host, sizeof host, &ovr_sz))
            sz = ovr_sz;
        fill_io_stat(stat_addr, 0, sz, 0, 0, 0);
        psp_ret(0);
        return;
    }

    map_path(guest, host, sizeof host);
    uint64_t dummy_sz = 0;
    if (!strncmp(guest, "flash0:/", 8)) {
        const char *root = getenv("PSPRECOMP_FLASH0");
        if (root) snprintf(host, sizeof host, "%s/%s", root, guest + 8);
    } else {
        gx_resolve_override(gx_guest_filename(guest), host, sizeof host, &dummy_sz);
    }""",
        "iofilemgr hle_Getstat",
    )

print("\n=== 2. EBOOT patches (tagforce) ===")

# Movie teardown clears the guest's scratch pointer. A later playback request
# can arrive before it is configured again. Fail before building the MPEG
# ring buffer and starting its workers with addresses derived from zero.
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_057.c",
    """L_0804D3E0: PSP_MARK(0x0804D3E0u);
    /* 0804D3E0  addiu      $sp, $sp, -384 */""",
    """L_0804D3E0: PSP_MARK(0x0804D3E0u);
    if (!psp_read32(0x083E4EE8u)) {
        r_v0 = 0xFFFFFFFFu;
        if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; }
        PSP_SP_CHECK(0x0804D3E0u);
        return;
    }
    /* 0804D3E0  addiu      $sp, $sp, -384 */""",
    "EBOOT 0x0804D3E0 reject playback without MPEG scratch memory",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_054.c",
    """L_08049458: PSP_MARK(0x08049458u);
    /* 08049458  lui        $a2, 0x82C */
    r_a2 = 0x082C0000u;
    /* 0804945C  addiu      $a2, $a2, 20100 */
    r_a2 = r_a2 + 20100;""",
    """L_08049458: PSP_MARK(0x08049458u);
    /* 08049458  relocated 2MB cardinfo_eng.ehp buffer to 0x06400000 (avoiding 0x083E0000 .bss overflow) */
    r_a2 = 0x06400000u;""",
    "EBOOT 0x08049458 cardinfo_eng.ehp buffer -> 0x06400000",
)

patch_exact(
    "build/reloc/tagforce/tagforce_funcs_045.c",
    """L_0803B390: PSP_MARK(0x0803B390u);
    /* 0803B390  addu       $v0, $s1, $v0 */
    r_v0 = r_s1 + r_v0;
    /* 0803B394  addiu      $v0, $v0, 5464 */
    r_v0 = r_v0 + 5464;
L_0803B398: PSP_MARK(0x0803B398u);""",
    """L_0803B390: PSP_MARK(0x0803B390u);
    /* Redirect Pure GX card_idx >= 2480 to persistent extended trunk window (0x06600000) */
    if (r_s0 >= 2480u) {
        r_v0 = (r_s0 < 3480u) ? (0x06600000u + (r_s0 - 2480u) * 4u) : 0u;
        goto L_0803B398;
    }
    /* 0803B390  addu       $v0, $s1, $v0 */
    r_v0 = r_s1 + r_v0;
    /* 0803B394  addiu      $v0, $v0, 5464 */
    r_v0 = r_v0 + 5464;
L_0803B398: PSP_MARK(0x0803B398u);""",
    "EBOOT 0x0803B340 extended trunk 2480..3479",
)

patch_exact(
    "build/reloc/tagforce/tagforce_funcs_046.c",
    """    /* 0803B990  slti       $v0, $s0, 6958 */
    r_v0 = psp_slt(r_s0, (uint32_t)6958);""",
    """    /* 0803B990  slti       $v0, $s0, 7958 */
    r_v0 = psp_slt(r_s0, (uint32_t)7958);""",
    "EBOOT 0x0803B990 unlock-all 6958->7958",
)

patch_exact(
    "build/reloc/tagforce/tagforce_funcs_048.c",
    """    /* 0803DECC  slti       $v0, $s0, 6958 */
    r_v0 = psp_slt(r_s0, (uint32_t)6958);""",
    """    /* 0803DECC  slti       $v0, $s0, 7958 */
    r_v0 = psp_slt(r_s0, (uint32_t)7958);""",
    "EBOOT 0x0803DECC (0x5777192D) 6958->7958",
)

patch_exact(
    "build/reloc/tagforce/tagforce_funcs_054.c",
    """    /* 0804997C  slti       $v0, $s0, 6958 */
    r_v0 = psp_slt(r_s0, (uint32_t)6958);""",
    """    /* 0804997C  slti       $v0, $s0, 7958 */
    r_v0 = psp_slt(r_s0, (uint32_t)7958);""",
    "EBOOT 0x0804997C FindCardByPassword 6958->7958",
)

print("\n=== 3. UI & Duel PRX loop bounds (6958->7958 / 2480->3480) ===")
simple_6958 = [
    ("build/reloc/deck/deck_funcs_000.c", "r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);", "moddeck 01400274"),
    ("build/reloc/deck/deck_funcs_003.c", "r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);", "moddeck 0140886C/0140894C"),
    ("build/reloc/deck/deck_funcs_003.c", "r_v1 = psp_slt(r_s1, (uint32_t)6958);", "r_v1 = psp_slt(r_s1, (uint32_t)7958);", "moddeck 01408A04"),
    ("build/reloc/deck/deck_funcs_005.c", "r_v1 = psp_slt(r_s0, (uint32_t)6958);", "r_v1 = psp_slt(r_s0, (uint32_t)7958);", "moddeck 0140DB0C"),
    ("build/reloc/limitlist/limitlist_funcs_001.c", "r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);", "modlimitlist 094334D8"),
    ("build/reloc/limitlist/limitlist_funcs_002.c", "r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);", "modlimitlist 09435398"),
    ("build/reloc/selectcard/selectcard_funcs_002.c", "r_v0 = psp_slt(r_s1, (uint32_t)6958);", "r_v0 = psp_slt(r_s1, (uint32_t)7958);", "modselectcard 09465E74/F84"),
    ("build/reloc/selectcard/selectcard_funcs_002.c", "r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);", "modselectcard 094660A4"),
    ("build/reloc/selectcard/selectcard_funcs_005.c", "r_v1 = psp_slt(r_s0, (uint32_t)6958);", "r_v1 = psp_slt(r_s0, (uint32_t)7958);", "modselectcard 0946E3E8"),
    ("build/reloc/password/password_funcs_000.c", "r_at = psp_slt(r_s1, (uint32_t)6958);", "r_at = psp_slt(r_s1, (uint32_t)7958);", "modpassword 057027DC"),
    ("build/reloc/duel-swap/duelswap_funcs_004.c", "r_v1 = psp_slt(r_s0, (uint32_t)6958);", "r_v1 = psp_slt(r_s0, (uint32_t)7958);", "moddeck_swap 0350B5F8"),
]
for relp, old, new, label in simple_6958:
    p = os.path.join(ROOT, relp)
    raw = open(p, "rb").read()
    crlf = b"\r\n" in raw
    txt = raw.decode("utf-8").replace("\r\n", "\n")
    if new in txt and old not in txt:
        print(f"  [already] {label}")
        continue
    assert old in txt, f"Missing {old} in {relp}"
    out = txt.replace(old, new)
    if crlf: out = out.replace("\n", "\r\n")
    open(p, "wb").write(out.encode("utf-8"))
    print(f"  [patched] {label}")

print("\n=== 4. modduel_draw patches (funcs 040/041/073) ===")
# The field's Triangle menu crosses an emitted function boundary at a jal
# delay slot. Capture the row pointer before the texture lookup clobbers v0,
# and resume after the delay slot, like the original MIPS call.
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_074.c",
    """    /* 030635F4  jal        0x03068C9C */
    r_ra = 0x030635FCu;
    PSP_CALL_BEGIN(0x030635FCu);
    psp_import_03068C9C();
    PSP_CALL_END(0x030635FCu);
    /* falls into 0x030635F8, owned by another function */
    PSP_SP_LEAVE(0x030635F8u);
    psp_dispatch(0x030635F8u);  /* not discovered */""",
    """    /* 030635F4  jal        0x03068C9C */
    /* 030635F8  addu       $s2, $v0, $v1 (delay slot) */
    r_s2 = r_v0 + r_v1;
    r_ra = 0x030635FCu;
    PSP_CALL_BEGIN(0x030635FCu);
    psp_import_03068C9C();
    PSP_CALL_END(0x030635FCu);
    /* 030635FC  addu       $a0, $v0, $zero */
    r_a0 = r_v0 + r_zero;
    PSP_SP_LEAVE(0x03063600u);
    psp_at_03063600();""",
    "duel-draw 0x030635F4 preserve the field menu row across the texture lookup",
)

patch_exact("build/reloc/duel-draw/dueldraw_funcs_040.c",
    "r_v0 = r_zero + 6957;", "r_v0 = r_zero + 7957;", "modduel_draw 03054A30")

for old, new, lbl in [
    ("r_v0 = psp_slt(r_v0, (uint32_t)6958);", "r_v0 = psp_slt(r_v0, (uint32_t)7958);", "draw041 6958 v0"),
    ("r_v0 = r_zero + 6957;", "r_v0 = r_zero + 7957;", "draw041 6957 v0"),
    ("r_v1 = psp_slt(r_v1, (uint32_t)6957);", "r_v1 = psp_slt(r_v1, (uint32_t)7957);", "draw041 6957 v1"),
    ("r_v1 = psp_slt(r_s1, (uint32_t)2480);", "r_v1 = psp_slt(r_s1, (uint32_t)3480);", "draw041 2480 s1"),
    ("r_s1 = r_zero + 2479;", "r_s1 = r_zero + 3479;", "draw041 2479 s1"),
    ("r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);", "draw041 6958 s0"),
    ("r_s1 = r_zero + 6957;", "r_s1 = r_zero + 7957;", "draw041 6957 s1"),
    ("r_v0 = psp_slt(r_s1, (uint32_t)6958);", "r_v0 = psp_slt(r_s1, (uint32_t)7958);", "draw041 6958 s1"),
]:
    p = os.path.join(ROOT, "build/reloc/duel-draw/dueldraw_funcs_041.c")
    raw = open(p, "rb").read()
    crlf = b"\r\n" in raw
    txt = raw.decode("utf-8").replace("\r\n", "\n")
    if new in txt and old not in txt:
        print(f"  [already] {lbl}")
        continue
    assert old in txt, f"Missing {old} in dueldraw_funcs_041.c"
    out = txt.replace(old, new)
    if crlf: out = out.replace("\n", "\r\n")
    open(p, "wb").write(out.encode("utf-8"))
    print(f"  [patched] {lbl}")

# dueldraw_funcs_073.c: struct *(0x03457974) alloc 9932->13932, offsets 9920/9924/9928 -> 13920/13924/13928, 6958->7958
p73 = os.path.join(ROOT, "build/reloc/duel-draw/dueldraw_funcs_073.c")
raw73 = open(p73, "rb").read()
crlf73 = b"\r\n" in raw73
txt73 = raw73.decode("utf-8").replace("\r\n", "\n")
if "13932" in txt73 and "r_a0 = r_zero + 9932;" not in txt73:
    print("  [already] dueldraw_funcs_073.c")
else:
    txt73 = txt73.replace("r_a0 = r_zero + 9932;", "r_a0 = r_zero + 13932;")
    txt73 = txt73.replace("psp_write32(r_v1 + 9928, r_a0);", "psp_write32(r_v1 + 13928, r_a0);")
    txt73 = txt73.replace("r_a2 = psp_read32(r_v1 + 9920);", "r_a2 = psp_read32(r_v1 + 13920);")
    txt73 = txt73.replace("psp_write32(r_s1 + 9920,", "psp_write32(r_s1 + 13920,")
    txt73 = txt73.replace("psp_read32(r_s1 + 9920)", "psp_read32(r_s1 + 13920)")
    txt73 = txt73.replace("psp_read32(r_s3 + 9920)", "psp_read32(r_s3 + 13920)")
    txt73 = txt73.replace("psp_read32(r_s0 + 9924)", "psp_read32(r_s0 + 13924)")
    txt73 = txt73.replace("psp_write32(r_s3 + 9924,", "psp_write32(r_s3 + 13924,")
    txt73 = txt73.replace("psp_read32(r_s3 + 9928)", "psp_read32(r_s3 + 13928)")
    txt73 = txt73.replace("r_v0 = psp_slt(r_s0, (uint32_t)6958);", "r_v0 = psp_slt(r_s0, (uint32_t)7958);")
    if crlf73: txt73 = txt73.replace("\n", "\r\n")
    open(p73, "wb").write(txt73.encode("utf-8"))
    print("  [patched] dueldraw_funcs_073.c (13932/13920/13924/13928/7958)")

print("\n=== 5. modcardalbum patches (stack 8000, array 0x06610000, 6958->7958, 2480->3480) ===")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423D38  addiu      $sp, $sp, -6000 */
    r_sp = r_sp + -6000;""",
    """    /* 09423D38  addiu      $sp, $sp, -8000 */
    r_sp = r_sp + -8000;""", "cardalbum stack -8000")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423D60  addiu      $a2, $zero, 4960 */
    r_a2 = r_zero + 4960;""",
    """    /* 09423D60  addiu      $a2, $zero, 6960 */
    r_a2 = r_zero + 6960;""", "cardalbum memset 6960")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423D90  slti       $v0, $s0, 6958 */
    r_v0 = psp_slt(r_s0, (uint32_t)6958);""",
    """    /* 09423D90  slti       $v0, $s0, 7958 */
    r_v0 = psp_slt(r_s0, (uint32_t)7958);""", "cardalbum loop 7958")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423DA0  addiu      $a0, $a0, -25296 */
    r_a0 = r_a0 + -25296;
    /* 09423DA4  addu       $a1, $zero, $zero */
    r_a1 = r_zero + r_zero;
    /* 09423DA8  addiu      $a2, $zero, 4902 */
    r_a2 = r_zero + 4902;""",
    """    /* 09423DA0  relocate album_ids[] to 0x06610000 (6960 bytes) */
    r_a0 = 0x06610000u;
    /* 09423DA4  addu       $a1, $zero, $zero */
    r_a1 = r_zero + r_zero;
    /* 09423DA8  addiu      $a2, $zero, 6960 */
    r_a2 = r_zero + 6960;""", "cardalbum bss clear 0x06610000 (6960)")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423E3C  addiu      $v1, $v1, -25312 */
    r_v1 = r_v1 + -25312;
    /* 09423E40  addu       $v1, $v1, $a0 */
    r_v1 = r_v1 + r_a0;
    /* 09423E44  sh         $zero, 16($v1) */""",
    """    /* 09423E3C  relocated album_ids - 16 */
    r_v1 = 0x06610000u - 16u;
    /* 09423E40  addu       $v1, $v1, $a0 */
    r_v1 = r_v1 + r_a0;
    /* 09423E44  sh         $zero, 16($v1) */""", "cardalbum write0 -> 0x06610000")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423E54  addiu      $v1, $v1, -25312 */
    r_v1 = r_v1 + -25312;
    /* 09423E58  addu       $v1, $v1, $a0 */
    r_v1 = r_v1 + r_a0;
    /* 09423E5C  sh         $s4, 16($v1) */""",
    """    /* 09423E54  relocated album_ids - 16 */
    r_v1 = 0x06610000u - 16u;
    /* 09423E58  addu       $v1, $v1, $a0 */
    r_v1 = r_v1 + r_a0;
    /* 09423E5C  sh         $s4, 16($v1) */""", "cardalbum write id -> 0x06610000")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423E6C  slti       $v1, $s1, 2480 */
    r_v1 = psp_slt(r_s1, (uint32_t)2480);""",
    """    /* 09423E6C  slti       $v1, $s1, 3480 */
    r_v1 = psp_slt(r_s1, (uint32_t)3480);""", "cardalbum 2480->3480")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423EE0  addiu      $v0, $v0, -25312 */
    r_v0 = r_v0 + -25312;
    /* 09423EE4  sll        $v1, $v1, 2 */
    r_v1 = psp_sll(r_v1, 2);
    /* 09423EE8  addu       $v0, $v0, $v1 */
    r_v0 = r_v0 + r_v1;
    /* 09423EEC  jal        0x09425BA0 */
    /* 09423EF0  addiu      $a0, $v0, 16 */""",
    """    /* 09423EE0  relocated album_ids - 16 */
    r_v0 = 0x06610000u - 16u;
    /* 09423EE4  sll        $v1, $v1, 2 */
    r_v1 = psp_sll(r_v1, 2);
    /* 09423EE8  addu       $v0, $v0, $v1 */
    r_v0 = r_v0 + r_v1;
    /* 09423EEC  jal        0x09425BA0 */
    /* 09423EF0  addiu      $a0, $v0, 16 */""", "cardalbum copy -> 0x06610000")
patch_exact("build/reloc/cardalbum/cardalbum_funcs_001.c",
    """    /* 09423F24  addiu      $sp, $sp, 6000 */
    r_sp = r_sp + 6000;""",
    """    /* 09423F24  addiu      $sp, $sp, 8000 */
    r_sp = r_sp + 8000;""", "cardalbum stack +8000")

for old, new, lbl in [
    ("""    /* 0942469C  addiu      $v0, $v0, -25312 */
    r_v0 = r_v0 + -25312;""",
     """    /* 0942469C  relocated album_ids - 16 */
    r_v0 = 0x06610000u - 16u;""", "cardalbum_002 0942469C"),
    ("""    /* 09424700  addiu      $v0, $v0, -25312 */
    r_v0 = r_v0 + -25312;""",
     """    /* 09424700  relocated album_ids - 16 */
    r_v0 = 0x06610000u - 16u;""", "cardalbum_002 09424700"),
    ("""    /* 09424760  addiu      $v0, $v0, -25312 */
    r_v0 = r_v0 + -25312;""",
     """    /* 09424760  relocated album_ids - 16 */
    r_v0 = 0x06610000u - 16u;""", "cardalbum_002 09424760"),
    ("""    /* 094247AC  addiu      $v0, $v0, -25296 */
    r_v0 = r_v0 + -25296;""",
     """    /* 094247AC  relocated album_ids */
    r_v0 = 0x06610000u;""", "cardalbum_002 094247AC"),
    ("""    /* 094247E4  addiu      $v0, $v0, -25312 */
    r_v0 = r_v0 + -25312;""",
     """    /* 094247E4  relocated album_ids - 16 */
    r_v0 = 0x06610000u - 16u;""", "cardalbum_002 094247E4"),
    ("""    /* 09424B0C  addiu      $v0, $v0, -25312 */
    r_v0 = r_v0 + -25312;""",
     """    /* 09424B0C  relocated album_ids - 16 */
    r_v0 = 0x06610000u - 16u;""", "cardalbum_002 09424B0C"),
    ("""    /* 09424EE8  addiu      $s0, $s0, -25312 */
    r_s0 = r_s0 + -25312;""",
     """    /* 09424EE8  relocated album_ids - 16 */
    r_s0 = 0x06610000u - 16u;""", "cardalbum_002 09424EE8"),
    ("""    /* 09425ADC  addiu      $s2, $s2, -25312 */
    r_s2 = r_s2 + -25312;""",
     """    /* 09425ADC  relocated album_ids - 16 */
    r_s2 = 0x06610000u - 16u;""", "cardalbum_002 09425ADC"),
]:
    patch_exact("build/reloc/cardalbum/cardalbum_funcs_002.c", old, new, lbl)

print("\n=== 6. EBOOT out-of-band CIP/CPM tables & preload/LRU cache ===")
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_059.c",
    """    /* 0805040C  addu       $a1, $t2, $zero */
    r_a1 = r_t2 + r_zero;
    /* 08050410  addiu      $a2, $t2, 2220 */
    r_a2 = r_t2 + 2220;""",
    """    /* 0805040C  addu       $a1, $t2, $zero */
    r_a1 = r_t2 + r_zero;
    /* 08050410  out-of-band CIP/CPM index table read (copies 2048B header to GX_CIP_TBL_BASE) */
    { extern uint32_t gx_cip_prepare_tbl_read(uint32_t); r_a2 = gx_cip_prepare_tbl_read(r_t2); }""",
    "EBOOT 0x08050410 gx_cip_prepare_tbl_read",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_059.c",
    """    /* 08050488  sw         $a1, 152($a0) */
    psp_write32(r_a0 + 152, r_a1);
    /* 0805048C  sw         $zero, 156($a0) */
    psp_write32(r_a0 + 156, r_zero);""",
    """    /* 08050488  sw         $a1, 152($a0) */
    psp_write32(r_a0 + 152, r_a1);
    /* Out-of-band CIP/CPM preload & LRU cache setup */
    { extern void gx_cip_setup_cache(uint32_t); gx_cip_setup_cache(r_a0); }
    /* 0805048C  sw         $zero, 156($a0) */
    psp_write32(r_a0 + 156, r_zero);""",
    "EBOOT 0x08050488 gx_cip_setup_cache",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_059.c",
    """L_08050678: PSP_MARK(0x08050678u);
    /* 08050678  lw         $v0, 200($a0) */
    r_v0 = psp_read32(r_a0 + 200);
    /* 0805067C  addu       $v0, $v0, $a0 */
    r_v0 = r_v0 + r_a0;
    /* 08050680  jr         $ra */
    { uint32_t _t = r_ra;
    /* 08050684  addiu      $v0, $v0, 172 */
    r_v0 = r_v0 + 172;
    if (psp_ra_is_jump(_t)) { psp_dispatch(_t); return; } }""",
    """L_08050678: PSP_MARK(0x08050678u);
    /* 08050678  out-of-band CIP/CPM table pointer */
    {
        extern uint32_t gx_cip_tbl_addr(uint32_t);
        uint32_t _base = (psp_read32(r_a0 + 188) > 2048u) ? gx_cip_tbl_addr(r_a0) : (r_a0 + 172u);
        r_v0 = _base + psp_read32(r_a0 + 200);
    }
    /* 08050680  jr         $ra */
    { uint32_t _t = r_ra;
    if (psp_ra_is_jump(_t)) { psp_dispatch(_t); return; } }""",
    "EBOOT 0x08050678 gx_cip_tbl_addr",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_059.c",
    """L_08050358: PSP_MARK(0x08050358u);
    /* 08050358  srl        $v0, $v0, 1 */
    r_v0 = psp_srl(r_v0, 1);
    /* 0805035C  addu       $v0, $v0, $s0 */
    r_v0 = r_v0 + r_s0;
    /* 08050360  addiu      $a1, $v0, 172 */
    r_a1 = r_v0 + 172;""",
    """L_08050358: PSP_MARK(0x08050358u);
    /* 08050358  srl        $v0, $v0, 1 */
    r_v0 = psp_srl(r_v0, 1);
    /* 0805035C  out-of-band CIP/CPM table base for alt-art chain */
    {
        extern uint32_t gx_cip_tbl_addr(uint32_t);
        uint32_t _base = (psp_read32(r_s0 + 188) > 2048u) ? gx_cip_tbl_addr(r_s0) : (r_s0 + 172u);
        r_a1 = _base + r_v0;
    }""",
    "EBOOT 0x0805035C gx_cip_tbl_addr",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_058.c",
    """L_0804FF98: PSP_MARK(0x0804FF98u);
    /* 0804FF98  addu       $a0, $s1, $zero */
    r_a0 = r_s1 + r_zero;
    /* 0804FF9C  addiu      $s0, $s1, 172 */
    r_s0 = r_s1 + 172;""",
    """L_0804FF98: PSP_MARK(0x0804FF98u);
    /* 0804FF98  addu       $a0, $s1, $zero */
    r_a0 = r_s1 + r_zero;
    /* 0804FF9C  out-of-band CIP/CPM table base for alt-art chain */
    { extern uint32_t gx_cip_tbl_addr(uint32_t); r_s0 = (psp_read32(r_s1 + 188) > 2048u) ? gx_cip_tbl_addr(r_s1) : (r_s1 + 172u); }""",
    "EBOOT 0x0804FF9C gx_cip_tbl_addr",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_058.c",
    """L_08050148: PSP_MARK(0x08050148u);
    /* 08050148  jal        0x08050678 */
    /* 0805014C  addiu      $s6, $s1, 172 */
    r_s6 = r_s1 + 172;""",
    """L_08050148: PSP_MARK(0x08050148u);
    /* 08050148  jal        0x08050678 */
    /* 0805014C  out-of-band CIP/CPM table base for alt-art chain */
    { extern uint32_t gx_cip_tbl_addr(uint32_t); r_s6 = (psp_read32(r_s1 + 188) > 2048u) ? gx_cip_tbl_addr(r_s1) : (r_s1 + 172u); }""",
    "EBOOT 0x0805014C gx_cip_tbl_addr",
)

print("\n=== 7. TF3 Free Duel roster and cut-in hooks ===")

patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    "L_094162D8: PSP_MARK(0x094162D8u);\n",
    """L_094162D8:
    PSP_MARK(0x094162D8u);
    {
        extern uint32_t gx_char_selection_record(uint32_t);
        uint32_t record = gx_char_selection_record(r_a0 & 0xffffu);
        if (record) { r_v0 = record; return; }
    }
""",
    "Free Duel imported selection profiles",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """      if (_c) { psp_func_094153CC(); return; } }
    /* 09415340  andi       $v1, $fp, 0xFFFF */""",
    """      if (_c) { psp_func_094153CC(); return; } }
    { extern int gx_char_is_custom_named(uint32_t);
      if (gx_char_is_custom_named(r_fp)) { psp_func_094153CC(); return; } }
    /* 09415340  andi       $v1, $fp, 0xFFFF */""",
    "Free Duel custom profiles skip TF1 costume text tables",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    "L_094153CC: PSP_MARK(0x094153CCu);\n",
    """L_094153CC:
    PSP_MARK(0x094153CCu);
    { extern int gx_char_is_custom_named(uint32_t);
      if (gx_char_is_custom_named(r_fp)) { r_v1 = psp_read8(r_s1 + 16u); goto L_09415408; } }
""",
    "Free Duel custom profiles skip TF1 biography indices",
)

patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    "L_094140E8: PSP_MARK(0x094140E8u);\n",
    """L_094140E8:
    PSP_MARK(0x094140E8u);
    { extern int gx_char_is_custom_named(uint32_t);
      if (gx_char_is_custom_named(r_s0)) r_s1 = 1u; }
""",
    "Free Duel imported roster bypasses native unlock records",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_000.c",
    """L_09411CC8: PSP_MARK(0x09411CC8u);
    /* 09411CC8  addu       $s0, $v0, $zero */
    r_s0 = r_v0 + r_zero;
    /* 09411CCC  lbu        $v0, 3($s2) */""",
    """L_09411CC8: PSP_MARK(0x09411CC8u);
    /* 09411CC8  addu       $s0, $v0, $zero */
    r_s0 = r_v0 + r_zero;
    {
        extern uint32_t gx_char_selection_portrait_ex(uint32_t, uint32_t);
        uint32_t portrait = gx_char_selection_portrait_ex(
            psp_read16(r_s2) & 0x3FFu, (psp_read8(psp_read32(r_s2 + 8)) >> 2) & 3u);
        if (portrait) {
            r_a0 = r_s0; r_a1 = portrait;
            psp_import_094175EC();
            r_a0 = r_v0; r_a1 = UINT32_MAX;
            psp_import_09417914();
            r_a0 = r_v0; r_a1 = 1u; r_a2 = 1u;
            psp_import_0941795C();
            r_a0 = r_v0; r_a1 = 40u; r_a2 = 40u;
            r_a3 = 40u; r_t0 = 40u;
            psp_import_0941788C();
            r_a0 = r_v0; r_a1 = r_s4 + 3u; r_a2 = r_s3 + 3u;
            r_a3 = 0; r_t0 = 0; r_t1 = 0; r_t2 = 0; r_t3 = 0;
            psp_import_09417884();
            { uint32_t _ent = psp_read32(r_s2 + 8u);
              r_s1 = (((uint32_t)psp_read16(_ent) << 17) >> 24) + ((psp_read8(_ent) >> 2) & 3u); }
            goto L_09411D40;
        }
    }
    /* 09411CCC  lbu        $v0, 3($s2) */""",
    "Free Duel draw imported list row portraits",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    "L_09415F68: PSP_MARK(0x09415F68u);\n",
    """L_09415F68:
    PSP_MARK(0x09415F68u);
    {
        extern uint32_t gx_char_selection_portrait(uint32_t);
        uint32_t portrait = gx_char_selection_portrait(r_a0);
        if (portrait) {
            r_a0 = r_s5; r_a1 = UINT32_MAX;
            psp_import_09417914();
            r_a0 = r_v0; r_a1 = 1u; r_a2 = 1u;
            psp_import_0941795C();
            r_a0 = r_v0; r_a1 = portrait;
            psp_import_094175EC();
            r_a0 = r_v0; r_a1 = 40u; r_a2 = 40u;
            r_a3 = 40u * r_s3 / 100u; r_t0 = r_a3;
            psp_import_0941788C();
            r_a0 = r_v0; r_a1 = r_s4; r_a2 = r_s6;
            r_a3 = 0; r_t0 = 0; r_t1 = 0; r_t2 = 0; r_t3 = 0;
            psp_import_09417884();
            goto L_094162A8;
        }
    }
""",
    "Free Duel draw imported selection portraits",
)
patch_exact(
    "build/reloc/duel-mgr/duelmgr_funcs_006.c",
    "L_0220B578: PSP_MARK(0x0220B578u);\n",
    """L_0220B578:
    PSP_MARK(0x0220B578u);
    {
        extern uint32_t gx_char_selection_portrait(uint32_t);
        uint32_t portrait = gx_char_selection_portrait(r_a0);
        if (portrait) {
            uint32_t dst = (r_s3 == 165u) ? 64u : (51u * r_s3 / 100u);
            uint32_t px = (r_s3 == 165u) ? (r_s4 + 9u) : r_s4;
            uint32_t py = (r_s3 == 165u) ? (r_s6 + 21u) : r_s6;
            r_a0 = r_s5; r_a1 = UINT32_MAX;
            psp_import_02212E50();
            r_a0 = r_v0; r_a1 = 1u; r_a2 = 1u;
            psp_import_02212E98();
            r_a0 = r_v0; r_a1 = portrait;
            psp_import_02212B28();
            r_a0 = r_v0; r_a1 = 40u; r_a2 = 40u;
            r_a3 = dst; r_t0 = dst;
            psp_import_02212DC8();
            r_a0 = r_v0; r_a1 = px; r_a2 = py;
            r_a3 = 0; r_t0 = 0; r_t1 = 0; r_t2 = 0; r_t3 = 0;
            psp_import_02212DC0();
            goto L_0220B8B8;
        }
    }
""",
    "Duel manager draw imported jokenpo portraits",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_076.c",
    "L_03063F3C: PSP_MARK(0x03063F3Cu);\n",
    """L_03063F3C:
    PSP_MARK(0x03063F3Cu);
    {
        extern uint32_t gx_char_selection_portrait(uint32_t);
        uint32_t portrait = gx_char_selection_portrait(r_a0);
        if (portrait) {
            r_a0 = r_s5; r_a1 = UINT32_MAX;
            psp_import_03068C9C();
            r_a0 = r_v0; r_a1 = 1u; r_a2 = 1u;
            psp_import_03068CE4();
            r_a0 = r_v0; r_a1 = portrait;
            psp_import_03068974();
            r_a0 = r_v0; r_a1 = 40u; r_a2 = 40u;
            r_a3 = 51u * r_s3 / 100u; r_t0 = r_a3;
            psp_import_03068C14();
            r_a0 = r_v0; r_a1 = r_s4; r_a2 = r_s6 + 2u;
            r_a3 = 0; r_t0 = 0; r_t1 = 0; r_t2 = 0; r_t3 = 0;
            psp_import_03068C0C();
            psp_func_0306427C();
            return;
        }
    }
""",
    "Duel-draw draw imported jokenpo portraits",
)
patch_exact(
    "build/reloc/title/title_funcs_020.c",
    "L_00662744: PSP_MARK(0x00662744u);\n",
    """L_00662744:
    PSP_MARK(0x00662744u);
    {
        extern uint32_t gx_char_selection_portrait(uint32_t);
        uint32_t portrait = gx_char_selection_portrait(r_a0);
        if (portrait) {
            uint32_t dst = (r_s3 == 165u) ? 64u : (51u * r_s3 / 100u);
            uint32_t px = (r_s3 == 165u) ? (r_s4 + 9u) : r_s4;
            uint32_t py = (r_s3 == 165u) ? (r_s6 + 21u) : r_s6;
            r_a0 = r_s5; r_a1 = UINT32_MAX;
            psp_import_00664154();
            r_a0 = r_v0; r_a1 = 1u; r_a2 = 1u;
            psp_import_0066419C();
            r_a0 = r_v0; r_a1 = portrait;
            psp_import_00663E2C();
            r_a0 = r_v0; r_a1 = 40u; r_a2 = 40u;
            r_a3 = dst; r_t0 = dst;
            psp_import_006640CC();
            r_a0 = r_v0; r_a1 = px; r_a2 = py;
            r_a3 = 0; r_t0 = 0; r_t1 = 0; r_t2 = 0; r_t3 = 0;
            psp_import_006640C4();
            goto L_00662A84;
        }
    }
""",
    "Title draw imported Versus portraits",
)

# TF1 reserves 160 18-byte save records before the recipe area (DATA0+0xBA4).
for path, old, new in (
    ("charalist/charalist_funcs_001.c", "r_a1 = r_zero + 608;\n    r_ra = 0x09413F98u;",
     "r_a1 = 157u * 4u;\n    r_ra = 0x09413F98u;"),
    ("charalist/charalist_funcs_001.c", "r_v0 = psp_slt(r_s0, (uint32_t)152);",
     "r_v0 = psp_slt(r_s0, (uint32_t)157);"),
    ("tagforce/tagforce_funcs_047.c", "r_at = psp_slt(r_a1, (uint32_t)152);\n      if (_c) goto L_0803CB04;",
     "r_at = psp_slt(r_a1, (uint32_t)157);\n      if (_c) goto L_0803CB04;"),
    ("tagforce/tagforce_funcs_047.c", "r_at = psp_slt(r_a0, (uint32_t)152);\n    /* 0803D07C",
     "r_at = psp_slt(r_a0, (uint32_t)157);\n    /* 0803D07C"),
):
    patch_exact("build/reloc/" + path, old, new, "Free Duel IDs through 156")

# Upgrade existing generated sources in incremental builds.
for file, hook in [
    ("035", "init_controller"),
    ("022", "subtitle"),
    ("072", "on_cutin_frame"),
    ("009", "lip_level"),
    ("009", "joint_override"),
    ("009", "effect_override"),
]:
    path = f"build/reloc/duel-draw/dueldraw_funcs_{file}.c"
    with open(os.path.join(ROOT, path), encoding="utf-8") as generated:
        for line in generated.read().splitlines():
            old_name = f"gx_yubel_{hook}"
            if old_name in line:
                patch_exact(path, line, line.replace(old_name, f"gx_char_{hook}"), f"rename {old_name}")

patch_exact(
    "build/reloc/tagforce/tagforce_funcs_047.c",
    """L_0803CF28: PSP_MARK(0x0803CF28u);
    /* 0803CF28  addiu      $sp, $sp, -48 */""",
    """L_0803CF28: PSP_MARK(0x0803CF28u);
    { extern uint32_t gx_char_name_override(uint32_t); uint32_t _cn = gx_char_name_override(r_a1); if (_cn) { r_v0 = _cn; if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; } PSP_SP_CHECK(0x0803CF28u); return; } }
    /* 0803CF28  addiu      $sp, $sp, -48 */""",
    "EBOOT 0x0803CF28 gx_char_name_override",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_047.c",
    """L_0803D1F0: PSP_MARK(0x0803D1F0u);
    /* 0803D1F0  addiu      $sp, $sp, -16 */""",
    """L_0803D1F0: PSP_MARK(0x0803D1F0u);
    { extern uint32_t gx_char_unlock_override(uint32_t); uint32_t _cu = gx_char_unlock_override(r_a0); if (_cu) { r_v0 = _cu; if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; } PSP_SP_CHECK(0x0803D1F0u); return; } }
    /* 0803D1F0  addiu      $sp, $sp, -16 */""",
    "EBOOT 0x0803D1F0 gx_char_unlock_override",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_047.c",
    """L_0803D2B8: PSP_MARK(0x0803D2B8u);
    /* 0803D2B8  addiu      $sp, $sp, -16 */""",
    """L_0803D2B8: PSP_MARK(0x0803D2B8u);
    {
        extern uint32_t gx_char_recipe_info(uint32_t);
        uint32_t record = gx_char_recipe_info(r_a0);
        if (record) {
            r_v0 = record;
            if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; }
            PSP_SP_CHECK(0x0803D2B8u);
            return;
        }
    }
    /* 0803D2B8  addiu      $sp, $sp, -16 */""",
    "EBOOT 0x0803D2B8 Free Duel recipes for the imported roster",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_047.c",
    """L_0803CB24: PSP_MARK(0x0803CB24u);
    /* 0803CB24  slti       $at, $a0, 355 */""",
    """L_0803CB24: PSP_MARK(0x0803CB24u);
    {
        extern uint32_t gx_recipe_rank_override(uint32_t);
        if (gx_recipe_rank_override(r_a0)) goto L_0803CC08;
    }
    /* 0803CB24  slti       $at, $a0, 355 */""",
    "EBOOT materialize imported recipe name and cards in the duel slot",
)
patch_exact(
    "build/reloc/title/title_funcs_020.c",
    """L_0066116C: PSP_MARK(0x0066116Cu);
    /* 0066116C  lhu        $s6, 2($v0) */""",
    """L_0066116C: PSP_MARK(0x0066116Cu);
    {
        extern uint32_t gx_free_duel_active_costume_recipe_info(uint32_t);
        uint32_t recipes = gx_free_duel_active_costume_recipe_info(psp_read32(r_s5));
        if (recipes) r_v0 = recipes;
    }
    /* 0066116C  lhu        $s6, 2($v0) */""",
    "Free Duel recipe list for the selected TF3 costume",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """L_09414014: PSP_MARK(0x09414014u);
    /* 09414014  lw         $v0, 20($sp) */""",
    """L_09414014: PSP_MARK(0x09414014u);
    {
        extern int gx_char_is_custom_named(uint32_t);
        if (gx_char_is_custom_named(r_s0)) psp_write32(r_sp + 20u, 1u);
    }
    /* 09414014  lw         $v0, 20($sp) */""",
    "charalist 0x09414014 expose the imported costume in Free Duel",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    "L_094140F8: PSP_MARK(0x094140F8u);\n",
    """L_094140F8:
    PSP_MARK(0x094140F8u);
    { extern unsigned gx_char_free_duel_tab(unsigned);
      unsigned tab = gx_char_free_duel_tab(r_s0);
      if (tab) r_v0 = tab; }
""",
    "charalist 0x094140F8 use the TF3 Free Duel tab",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """    r_t0 = psp_read8(r_v0 + 16);
    /* 09413388""",
    """    r_t0 = psp_read8(r_v0 + 16) | ((psp_read16(r_s1) & 0x3ffu) << 16) |
           (((psp_read8(r_v1) >> 2) & 3u) << 26);
    /* 09413388""",
    "charalist pass the selected duelist to the class label",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    "L_09412854: PSP_MARK(0x09412854u);\n",
    """L_09412854:
    PSP_MARK(0x09412854u);
    { extern uint32_t gx_char_duel_class(uint32_t);
      uint32_t label = gx_char_duel_class(r_s0 >> 16);
      if (label) r_v0 = label; }
""",
    "charalist draw the original TF3 class",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """L_09412708: PSP_MARK(0x09412708u);
    /* 09412708  andi       $a0, $s0, 0xFFFF */
    r_a0 = r_s0 & 0xFFFFu;
    /* 0941270C  addiu      $v1, $zero, 3 */""",
    """L_09412708: PSP_MARK(0x09412708u);
    /* 09412708  andi       $a0, $s0, 0xFFFF */
    r_a0 = r_s0 & 0xFFFFu;
    { extern int gx_char_class_color(uint32_t);
      int cc = gx_char_class_color(r_s0 >> 16);
      if (cc >= 0) r_a0 = (uint32_t)cc; }
    /* 0941270C  addiu      $v1, $zero, 3 */""",
    "charalist draw the original TF3 class bar color",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_000.c",
    """L_09411C8C: PSP_MARK(0x09411C8Cu);
    /* 09411C8C  andi       $t0, $s0, 0xFFFF */
    r_t0 = r_s0 & 0xFFFFu;""",
    """L_09411C8C: PSP_MARK(0x09411C8Cu);
    /* 09411C8C  andi       $t0, $s0, 0xFFFF */
    { uint32_t _cost = (psp_read8(psp_read32(r_s2 + 8)) >> 2) & 3u;
      r_t0 = (r_s0 & 0xFFFFu) | ((psp_read16(r_s2) & 0x3FFu) << 16) | (_cost << 26); }""",
    "charalist pass the list row duelist to the class label",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """L_094152E8: PSP_MARK(0x094152E8u);
    /* 094152E8  blezl      $s6, 0x094152FC */""",
    """L_094152E8: PSP_MARK(0x094152E8u);
    { extern uint32_t gx_char_costume_count(uint32_t);
      uint32_t cc = gx_char_costume_count(r_fp);
      if (cc) { uint32_t _c = cc > 3u ? 3u : cc; r_s0 = _c; r_s6 = _c; } }
    /* 094152E8  blezl      $s6, 0x094152FC */""",
    "charalist 0x094152E8 expose TF3 alternate costume counts",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_000.c",
    """    /* 09410EB0  andi       $a0, $a0, 0x3 */
    r_a0 = r_a0 & 0x3u;
    /* 09410EB4  div        $v0, $a0 */""",
    """    /* 09410EB0  andi       $a0, $a0, 0x3 */
    r_a0 = r_a0 & 0x3u;
    { extern uint32_t gx_char_costume_count(uint32_t);
      uint32_t _cc = gx_char_costume_count(psp_read16(r_s0) & 0x3FFu);
      if (_cc) r_a0 = _cc; }
    /* 09410EB4  div        $v0, $a0 */""",
    "charalist 0x09410EB0 random costume count",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_000.c",
    """L_09411D4C: PSP_MARK(0x09411D4Cu);
    /* 09411D4C  lw         $v1, 8($s2) */""",
    """L_09411D4C: PSP_MARK(0x09411D4Cu);
    { extern void gx_char_set_mini_ctx(uint32_t, uint32_t);
      gx_char_set_mini_ctx(psp_read16(r_s2) & 0x3FFu, (psp_read8(psp_read32(r_s2 + 8u)) >> 2) & 3u); }
    /* 09411D4C  lw         $v1, 8($s2) */""",
    "charalist 0x09411D4C record mini portrait context",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_000.c",
    """    /* 09411D8C  andi       $v1, $a1, 0x3 */
    r_v1 = r_a1 & 0x3u;
    /* 09411D90  addiu      $v1, $v1, -1 */""",
    """    /* 09411D8C  andi       $v1, $a1, 0x3 */
    r_v1 = r_a1 & 0x3u;
    { extern uint32_t gx_char_costume_count(uint32_t);
      uint32_t _cc = gx_char_costume_count(psp_read16(r_s2) & 0x3FFu);
      if (_cc) r_v1 = _cc; }
    /* 09411D90  addiu      $v1, $v1, -1 */""",
    "charalist 0x09411D8C right mini icon count",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """L_09413EA8: PSP_MARK(0x09413EA8u);
    /* 09413EA8  jal        0x094102F4 */""",
    """L_09413EA8: PSP_MARK(0x09413EA8u);
    {
        extern uint32_t gx_char_mini_portrait(uint32_t);
        uint32_t _mp = gx_char_mini_portrait(r_s1);
        if (_mp) {
            r_a0 = r_s0; r_a1 = _mp;
            psp_import_094175EC();
            r_a0 = r_v0; r_a1 = 1u; r_a2 = 1u;
            psp_import_0941795C();
            r_a0 = r_v0; r_a1 = 40u; r_a2 = 40u;
            r_a3 = 10u; r_t0 = 10u;
            psp_import_0941788C();
            r_a0 = r_v0; r_a1 = r_s4 + 1u; r_a2 = r_s3 + 1u;
            r_a3 = 0; r_t0 = 0; r_t1 = 0; r_t2 = 0; r_t3 = 0;
            psp_import_09417884();
            goto L_09413F48;
        }
    }
    /* 09413EA8  jal        0x094102F4 */""",
    "charalist 0x09413EA8 draw custom mini costume portrait",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """    /* 094144B8  andi       $v0, $v1, 0x3 */
    r_v0 = r_v1 & 0x3u;
    /* 094144BC  slt        $at, $a0, $v0 */""",
    """    /* 094144B8  andi       $v0, $v1, 0x3 */
    r_v0 = r_v1 & 0x3u;
    { extern uint32_t gx_char_costume_count(uint32_t);
      uint32_t _cc = gx_char_costume_count(psp_read16(r_a1) & 0x3FFu);
      if (_cc) r_v0 = _cc; }
    /* 094144BC  slt        $at, $a0, $v0 */""",
    "charalist 0x094144B8 confirm costume count",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """    /* 09414780  lw         $a2, 8($a1) */
    r_a2 = psp_read32(r_a1 + 8);
    /* 09414784  lbu        $a1, 0($a2) */
    r_a1 = psp_read8(r_a2 + 0);
    /* 09414788  sll        $v1, $a1, 28 */
    r_v1 = psp_sll(r_a1, 28);
    /* 0941478C  srl        $v1, $v1, 30 */
    r_v1 = psp_srl(r_v1, 30);
    /* 09414790  andi       $a0, $v1, 0xFF */
    r_a0 = r_v1 & 0xFFu;
    /* 09414794  andi       $v1, $a1, 0x3 */
    r_v1 = r_a1 & 0x3u;
    /* 09414798  addiu      $v1, $v1, -1 */""",
    """    uint32_t _gx_cid = psp_read16(r_a1) & 0x3FFu;
    /* 09414780  lw         $a2, 8($a1) */
    r_a2 = psp_read32(r_a1 + 8);
    /* 09414784  lbu        $a1, 0($a2) */
    r_a1 = psp_read8(r_a2 + 0);
    /* 09414788  sll        $v1, $a1, 28 */
    r_v1 = psp_sll(r_a1, 28);
    /* 0941478C  srl        $v1, $v1, 30 */
    r_v1 = psp_srl(r_v1, 30);
    /* 09414790  andi       $a0, $v1, 0xFF */
    r_a0 = r_v1 & 0xFFu;
    /* 09414794  andi       $v1, $a1, 0x3 */
    r_v1 = r_a1 & 0x3u;
    { extern uint32_t gx_char_costume_count(uint32_t);
      uint32_t _cc = gx_char_costume_count(_gx_cid);
      if (_cc) r_v1 = _cc; }
    /* 09414798  addiu      $v1, $v1, -1 */""",
    "charalist 0x09414780 right arrow costume count",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_073.c",
    """L_03062028: PSP_MARK(0x03062028u);
    /* 03062028  addiu      $sp, $sp, -48 */""",
    """L_03062028: PSP_MARK(0x03062028u);
    { extern int gx_char_is_native_alt(uint32_t, uint32_t);
      if (gx_char_is_native_alt(r_a0, r_a1)) r_a1 = 0u; }
    /* 03062028  addiu      $sp, $sp, -48 */""",
    "duel-draw 0x03062028 native alt voice and subtitle lookup",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_038.c",
    """L_03051738: PSP_MARK(0x03051738u);
    /* 03051738  addiu      $sp, $sp, -32 */""",
    """L_03051738: PSP_MARK(0x03051738u);
    { extern int gx_char_is_native_alt(uint32_t, uint32_t);
      if (gx_char_is_native_alt(r_a0, r_a1)) r_a1 = 0u; }
    /* 03051738  addiu      $sp, $sp, -32 */""",
    "duel-draw 0x03051738 native alt voice bank loader",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_imports.c",
    "void psp_import_03069B9C(void) { PSP_ENTER(0x03069B9Cu); psp_hle_call(0x595083E7u); }",
    "void psp_import_03069B9C(void) { PSP_ENTER(0x03069B9Cu); { extern int gx_char_is_native_alt(uint32_t, uint32_t); if (gx_char_is_native_alt(r_a0, r_a1)) r_a1 = 0u; } psp_hle_call(0x595083E7u); }",
    "duel-draw 0x03069B9C native alt voice bank query",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_069.c",
    """L_080617A8: PSP_MARK(0x080617A8u);
    /* 080617A8  addiu      $sp, $sp, -16 */""",
    """L_080617A8: PSP_MARK(0x080617A8u);
    { extern int gx_char_is_native_alt(uint32_t, uint32_t);
      if (gx_char_is_native_alt(r_a0, r_a1)) r_a1 = 0u; }
    /* 080617A8  addiu      $sp, $sp, -16 */""",
    "EBOOT 0x080617A8 native alt voice bank ID lookup",
)
patch_exact(
    "build/reloc/charalist/charalist_funcs_001.c",
    """L_094144E8: PSP_MARK(0x094144E8u);
    /* 094144E8  lui        $v0, 0x942 */""",
    """L_094144E8: PSP_MARK(0x094144E8u);
    { extern void gx_char_set_active_costume(uint32_t, uint32_t);
      gx_char_set_active_costume(psp_read16(r_a1) & 0x3FFu, psp_read32(0x09420000u - 20792)); }
    /* 094144E8  lui        $v0, 0x942 */""",
    "charalist 0x094144E8 record active costume",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_047.c",
    """L_0803D4C0: PSP_MARK(0x0803D4C0u);
    /* 0803D4C0  addiu      $sp, $sp, -16 */""",
    """L_0803D4C0: PSP_MARK(0x0803D4C0u);
    { extern uint32_t gx_recipe_save_override(uint32_t); uint32_t _rs = gx_recipe_save_override(r_a0); if (_rs) { r_v0 = _rs; if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; } PSP_SP_CHECK(0x0803D4C0u); return; } }
    /* 0803D4C0  addiu      $sp, $sp, -16 */""",
    "EBOOT 0x0803D4C0 gx_recipe_save_override",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_053.c",
    """L_080488D0: PSP_MARK(0x080488D0u);
    /* 080488D0  slti       $at, $a0, 352 */""",
    """L_080488D0: PSP_MARK(0x080488D0u);
    {
        extern uint32_t gx_recipe_rank_override(uint32_t);
        uint32_t rank = gx_recipe_rank_override(r_a0);
        if (rank) {
            r_v0 = rank;
            if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; }
            PSP_SP_CHECK(0x080488D0u);
            return;
        }
    }
    /* 080488D0  slti       $at, $a0, 352 */""",
    "EBOOT rank for TF3 recipes in the Free Duel menu",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_053.c",
    """L_080488F8: PSP_MARK(0x080488F8u);
    /* 080488F8  addiu      $sp, $sp, -64 */""",
    """L_080488F8: PSP_MARK(0x080488F8u);
    { extern uint32_t gx_recipe_name_override(uint32_t); uint32_t _rn = gx_recipe_name_override(r_a0); if (_rn) { r_v0 = _rn; if (psp_ra_is_jump(r_ra)) { psp_dispatch(r_ra); return; } PSP_SP_CHECK(0x080488F8u); return; } }
    /* 080488F8  addiu      $sp, $sp, -64 */""",
    "EBOOT 0x080488F8 gx_recipe_name_override",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_053.c",
    """L_08048A18: PSP_MARK(0x08048A18u);
    /* 08048A18  beql       $v0, $zero, 0x08048AFC */
    if (r_v0 == r_zero) {""",
    """L_08048A18: PSP_MARK(0x08048A18u);
    { extern uint32_t gx_recipe_ydc_override(uint32_t); uint32_t _ry = gx_recipe_ydc_override(r_s1); if (_ry) r_v0 = _ry; }
    /* 08048A18  beql       $v0, $zero, 0x08048AFC */
    if (r_v0 == r_zero) {""",
    "EBOOT 0x08048A18 gx_recipe_ydc_override",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_000.c",
    """L_03000F04: PSP_MARK(0x03000F04u);
    /* 03000F04  lw         $a0, 0($s4) */
    r_a0 = psp_read32(r_s4 + 0);
    /* 03000F08  addu       $s3, $v0, $zero */
    r_s3 = r_v0 + r_zero;""",
    """L_03000F04: PSP_MARK(0x03000F04u);
    /* 03000F04  lw         $a0, 0($s4) */
    r_a0 = psp_read32(r_s4 + 0);
    { extern uint32_t gx_duel_cutin_override(uint32_t, uint32_t); r_v0 = gx_duel_cutin_override(r_a0, r_v0); }
    /* 03000F08  addu       $s3, $v0, $zero */
    r_s3 = r_v0 + r_zero;""",
    "duel-draw 0x03000F04 gx_duel_cutin_override",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_000.c",
    """    PSP_CALL_BEGIN(0x03000B9Cu);
    psp_import_0306878C();
    PSP_CALL_END(0x03000B9Cu);""",
    """    PSP_CALL_BEGIN(0x03000B9Cu);
    {
        extern int32_t gx_load_field_background(uint32_t, uint32_t, uint32_t);
        int32_t bytes = gx_load_field_background(r_s3, r_a2, r_a3);
        if (bytes > 0) {
            r_a0 = r_s1;
            r_a1 = (uint32_t)bytes;
            uint32_t sp = r_sp;
            psp_func_0300129C();
            PSP_SP_CALL(0x0300129Cu, sp, r_sp);
        } else {
            // Extended cards without a compatible scene still complete the transition.
            if (bytes < 0) r_a1 = 0x0307043Cu;
            psp_import_0306878C();
        }
    }
    PSP_CALL_END(0x03000B9Cu);""",
    "duel-draw 0x03000B94 load TF3 field backgrounds by Pure GX ID",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_000.c",
    """    PSP_CALL_BEGIN(0x03000F7Cu);
    psp_import_0306878C();
    PSP_CALL_END(0x03000F7Cu);""",
    """    PSP_CALL_BEGIN(0x03000F7Cu);
    {
        extern uint32_t gx_char_load_cutin(uint32_t, uint32_t, uint32_t, uint32_t);
        uint32_t bytes = gx_char_load_cutin(r_s4, r_a2, r_a3, r_s2);
        if (bytes) {
            r_a0 = r_s4;
            r_a1 = bytes;
            uint32_t sp = r_sp;
            psp_func_03001908();
            PSP_SP_CALL(0x03001908u, sp, r_sp);
        } else {
            psp_import_0306878C();
        }
    }
    PSP_CALL_END(0x03000F7Cu);""",
    "duel-draw 0x03000F74 load roster cut-ins in their own buffers",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_000.c",
    """L_03000F14: PSP_MARK(0x03000F14u);
    /* 03000F14  bltzl      $v0, 0x03000F28 */
    if ((int32_t)r_v0 < 0) {""",
    """L_03000F14: PSP_MARK(0x03000F14u);
    { extern int gx_char_is_custom_named(uint32_t); if (gx_char_is_custom_named(psp_read32(r_s4 + 0))) r_v0 = 0xFFFFFFFFu; }
    /* 03000F14  bltzl      $v0, 0x03000F28 */
    if ((int32_t)r_v0 < 0) {""",
    "duel-draw 0x03000F14 gx_char_is_custom_named",
)

patch_exact(
    "build/reloc/duel-draw/dueldraw_imports.c",
    "void psp_import_0306926C(void) { PSP_ENTER(0x0306926Cu); psp_hle_call(0x1EDFA6C8u); }",
    "void psp_import_0306926C(void) { PSP_ENTER(0x0306926Cu); { extern int gx_char_is_custom_named(uint32_t); if (gx_char_is_custom_named(r_a0)) { r_v0 = 0xFFFFFFFFu; return; } } psp_hle_call(0x1EDFA6C8u); }",
    "duel-draw psp_import_0306926C gx_char_is_custom_named",
)
controller_path = "build/reloc/duel-draw/dueldraw_funcs_035.c"
controller_hook = "    { extern int gx_char_is_custom_named(uint32_t); if (gx_char_is_custom_named(r_a0)) r_a0 = "
controller_entry = "L_03049C84: PSP_MARK(0x03049C84u);\n"
controller_prologue = "    /* 03049C84  addiu      $sp, $sp, -32 */"
with open(os.path.join(ROOT, controller_path), encoding="utf-8") as controller_file:
    controller_text = controller_file.read()
for slot in (0, 2):
    old_controller = controller_entry + controller_hook + f"{slot}u; }}\n" + controller_prologue
    if old_controller in controller_text:
        patch_exact(
            controller_path, old_controller, controller_entry + controller_prologue,
            f"duel-draw 0x03049C84 remove Yubel redirect to slot {slot}",
        )
patch_exact(
    controller_path,
    """L_030498E0: PSP_MARK(0x030498E0u);
    /* 030498E0  jal        0x0300F554 */""",
    """L_030498E0: PSP_MARK(0x030498E0u);
    { extern void gx_char_init_controller(uint32_t); gx_char_init_controller(r_sp + 44u); }
    /* 030498E0  jal        0x0300F554 */""",
    "duel-draw 0x030498E0 initialize Yubel's controller with shared cut-in callbacks",
)
patch_exact(
    "build/reloc/duel-mgr/duelmgr_funcs_001.c",
    """L_02202608: PSP_MARK(0x02202608u);
    /* 02202608  sltiu      $at, $v0, 6 */
    r_at = psp_sltu(r_v0, (uint32_t)6);""",
    """L_02202608: PSP_MARK(0x02202608u);
    /* Yubel reuses ID 137, which TF1 excludes from duel cut-ins. */
    { extern int gx_char_is_custom_named(uint32_t); r_at = !gx_char_is_custom_named(r_a0) && psp_sltu(r_v0, 6); }""",
    "duel-mgr 0x02202608 enable Yubel cut-ins",
)
subtitle_path = "build/reloc/duel-draw/dueldraw_funcs_022.c"
subtitle_original = """L_03024B2C: PSP_MARK(0x03024B2Cu);
    /* 03024B2C  bne        $s2, $zero, 0x03024B44 */"""
subtitle_previous = """L_03024B2C:
    PSP_MARK(0x03024B2Cu);
    /* With no voice sample, use Yubel's cut-in action to select a subtitle. */
    if (r_s2 == 0u) {
        extern uint32_t gx_char_subtitle(uint32_t);
        uint32_t line = gx_char_subtitle(r_s0);
        if (line) { r_s1 = line; goto show_subtitle; }
    }
    /* 03024B2C  bne        $s2, $zero, 0x03024B44 */"""
subtitle_current = """L_03024B2C:
    PSP_MARK(0x03024B2Cu);
    {
        extern uint32_t gx_char_subtitle(uint32_t, uint32_t);
        uint32_t line = gx_char_subtitle(r_s0, r_s2 != 0u);
        if (line) { r_s1 = line; goto show_subtitle; }
    }
    /* 03024B2C  bne        $s2, $zero, 0x03024B44 */"""
with open(os.path.join(ROOT, subtitle_path), encoding="utf-8") as f:
    content = f.read()
subtitle_anchor = next((s for s in (subtitle_previous, subtitle_current) if s in content), subtitle_original)
patch_exact(
    subtitle_path,
    subtitle_anchor,
    subtitle_current.replace("r_s1 = line;", "r_s1 = line - 1u;"),
    "duel-draw 0x03024B2C select custom subtitles",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_022.c",
    "      if (_c) goto L_03024B88; }\n    /* 03024B74  jal        0x030549F0 */",
    "      if (_c) goto L_03024B88; }\nshow_subtitle:\n    /* 03024B74  jal        0x030549F0 */",
    "duel-draw 0x03024B74 subtitle display",
)
patch_exact(
    "build/reloc/tagforce/tagforce_funcs_045.c",
    """L_0803A564: PSP_MARK(0x0803A564u);
    /* 0803A564  addu       $a0, $zero, $zero */
    r_a0 = r_zero + r_zero;
    /* 0803A568  jal        0x08061518 */
    /* 0803A56C  addiu      $a1, $zero, 12 */
    r_a1 = r_zero + 12;
    r_ra = 0x0803A570u;
    PSP_CALL_BEGIN(0x0803A570u);
    { uint32_t _spc = r_sp; psp_func_08061518(); PSP_SP_CALL(0x08061518u, _spc, r_sp); }
    PSP_CALL_END(0x0803A570u);
L_0803A570: PSP_MARK(0x0803A570u);
    /* 0803A570  addiu      $a0, $zero, 1 */
    r_a0 = r_zero + 1;
    /* 0803A574  jal        0x08061518 */
    /* 0803A578  addiu      $a1, $zero, 12 */
    r_a1 = r_zero + 12;
    r_ra = 0x0803A57Cu;
    PSP_CALL_BEGIN(0x0803A57Cu);
    { uint32_t _spc = r_sp; psp_func_08061518(); PSP_SP_CALL(0x08061518u, _spc, r_sp); }
    PSP_CALL_END(0x0803A57Cu);
L_0803A57C: PSP_MARK(0x0803A57Cu);
    /* 0803A57C  addiu      $a0, $zero, 2 */
    r_a0 = r_zero + 2;
    /* 0803A580  jal        0x08061518 */
    /* 0803A584  addiu      $a1, $zero, 12 */
    r_a1 = r_zero + 12;""",
    """L_0803A564: PSP_MARK(0x0803A564u);
    /* 0803A564  addu       $a0, $zero, $zero */
    r_a0 = r_zero + r_zero;
    /* 0803A568  jal        0x08061518 */
    /* 0803A56C  addiu      $a1, $zero, 12 */
    { extern uint32_t seto_startup_saved_vol(uint32_t, uint32_t); r_a1 = seto_startup_saved_vol(r_a0, 12u); }
    r_ra = 0x0803A570u;
    PSP_CALL_BEGIN(0x0803A570u);
    { uint32_t _spc = r_sp; psp_func_08061518(); PSP_SP_CALL(0x08061518u, _spc, r_sp); }
    PSP_CALL_END(0x0803A570u);
L_0803A570: PSP_MARK(0x0803A570u);
    /* 0803A570  addiu      $a0, $zero, 1 */
    r_a0 = r_zero + 1;
    /* 0803A574  jal        0x08061518 */
    /* 0803A578  addiu      $a1, $zero, 12 */
    { extern uint32_t seto_startup_saved_vol(uint32_t, uint32_t); r_a1 = seto_startup_saved_vol(r_a0, 12u); }
    r_ra = 0x0803A57Cu;
    PSP_CALL_BEGIN(0x0803A57Cu);
    { uint32_t _spc = r_sp; psp_func_08061518(); PSP_SP_CALL(0x08061518u, _spc, r_sp); }
    PSP_CALL_END(0x0803A57Cu);
L_0803A57C: PSP_MARK(0x0803A57Cu);
    /* 0803A57C  addiu      $a0, $zero, 2 */
    r_a0 = r_zero + 2;
    /* 0803A580  jal        0x08061518 */
    /* 0803A584  addiu      $a1, $zero, 12 */
    { extern uint32_t seto_startup_saved_vol(uint32_t, uint32_t); r_a1 = seto_startup_saved_vol(r_a0, 12u); }""",
    "EBOOT 0x0803A564..0x0803A57C seto_startup_saved_vol",
)

# ULUS-10136 leaves the Japanese audio banks on disc and gates playback on language.
for corpus, file, address, target, condition in [
    ("tagforce", "tagforce_funcs_069.c", "0806159C", "080615BC", "r_v0 != r_zero && !seto_jp_voice_enabled()"),
    ("title", "title_funcs_005.c", "00647130", "0064715C", "seto_jp_voice_enabled() ? (int32_t)r_v0 < 0 : r_v0 != r_zero"),
    ("shop", "shop_funcs_001.c", "03604950", "03604ABC", "r_v0 != r_zero && !seto_jp_voice_enabled()"),
]:
    anchor = (f"L_{address}: PSP_MARK(0x{address}u);\n"
              f"    /* {address}  bnel       $v0, $zero, 0x{target} */\n")
    patch_exact(
        f"build/reloc/{corpus}/{file}", anchor + "    if (r_v0 != r_zero) {",
        anchor + f"    extern int seto_jp_voice_enabled(void);\n    if ({condition}) {{",
        f"{corpus} 0x{address} Japanese voices",
    )

# Trace the translated call sites, leaving the original guest register values intact.
for corpus, address, statement in [
    ("000", "030010D8", 'if (r_a0 == 137u) gx_yubel_trace("cutin lookup costume=%u from=%08x ehp=%08x", r_a1, r_ra, r_v0);'),
    ("001", "03001930", 'if (psp_read32(r_s0) == 137u) gx_yubel_trace("RelocEhp ehp=%08x return=%08x", psp_read32(r_s0 + 8), r_v0);'),
    ("035", "03049868", 'gx_yubel_trace("model setup player=%u id=%u costume=%u", r_a0, r_a1, r_a2);'),
    ("035", "030498B8", 'if (r_s1 == 137u) gx_yubel_trace("controller costume=%u function=%08x", r_s0, r_v0);'),
    ("035", "03049C2C", 'if (r_s2 == 137u) gx_yubel_trace("HUD costume=%u image=%08x", r_s1, r_v0);'),
    ("014", "03015AC4", 'gx_yubel_trace("cut-in dispatch player=%u action=%d", r_a0, (int32_t)r_a1);'),
    ("009", "0300F6BC", 'if (psp_read32(r_s5) == 137u) gx_yubel_trace("model resource costume=%u ehp=%08x", psp_read32(r_s5 + 4), r_v0);'),
    ("009", "0300F7E4", 'if (psp_read32(r_s5) == 137u) gx_yubel_trace("CreateTmsModel tms=%08x animation_table=%08x model=%08x", r_s3, r_s6, r_v0);'),
    ("009", "0300FAB8", 'if (r_a0) gx_yubel_trace("animation request id=%u action=%d selector=%08x model=%08x", psp_read32(r_a0), (int32_t)r_a1, psp_read32(r_a0 + 0x20), psp_read32(r_a0 + 0x38));'),
    ("009", "0300FB1C", 'gx_yubel_trace("animation selection id=%u action=%d slot=%d", psp_read32(r_s2), (int32_t)r_s1, (int32_t)r_v0);'),
    ("009", "0300FBB8", 'if (psp_read32(r_s2) == 137u) gx_yubel_trace("initial animation tmt=%08x model=%08x loaded=%08x", r_s3, psp_read32(r_s2 + 0x38), r_v0);'),
]:
    anchor = f"L_{address}: PSP_MARK(0x{address}u);\n"
    patch_exact(
        f"build/reloc/duel-draw/dueldraw_funcs_{corpus}.c", anchor,
        f"L_{address}:\n    PSP_MARK(0x{address}u);\n"
        f"    {{ extern void gx_yubel_trace(const char *, ...); {statement} }}\n",
        f"Yubel trace {address}",
    )

for address, nid, message, args in (
    ("03069AE4", "2AE3C0AD", "SE caller=%08x id=%04x", "r_ra, r_a0"),
    ("03069AEC", "8884088B", "SE caller=%08x id=%04x gain=%d", "r_ra, r_a0, (int32_t)r_a1"),
    ("03069BCC", "D319DD3A", "voice caller=%08x player=%u cue=%u", "r_ra, r_a0, r_a1"),
):
    anchor = f"void psp_import_{address}(void) {{ PSP_ENTER(0x{address}u); "
    call = f"psp_hle_call(0x{nid}u); }}"
    patch_exact(
        "build/reloc/duel-draw/dueldraw_imports.c", anchor + call,
        anchor + f'extern void gx_yubel_trace(const char *, ...); gx_yubel_trace("{message}", {args}); ' + call,
        f"duel-draw trace audio {address}",
    )

patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_033.c",
    "L_03044BEC: PSP_MARK(0x03044BECu);\n",
    """L_03044BEC:
    PSP_MARK(0x03044BECu);
    { extern void gx_char_disc_open_timing(uint32_t, uint32_t);
      gx_char_disc_open_timing(psp_read32(r_s1 + 20u), r_s2); }
""",
    "duel-draw TF3 disc opening timing",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_035.c",
    """    PSP_CALL_BEGIN(0x03049448u);
    { uint32_t _spc = r_sp; psp_func_03047DB0(); PSP_SP_CALL(0x03047DB0u, _spc, r_sp); }
    PSP_CALL_END(0x03049448u);""",
    """    PSP_CALL_BEGIN(0x03049448u);
    {
        extern int gx_char_cutin_se(uint32_t, uint32_t, uint32_t, uint32_t);
        uint32_t model = psp_read32(r_s2 + 20u);
        uint32_t slot = r_a2, frame = r_a3, flags = r_t0;
        int cue = gx_char_cutin_se(model, slot, frame, flags);
        if (cue < 0) {
            uint32_t sp = r_sp;
            psp_func_03047DB0();
            PSP_SP_CALL(0x03047DB0u, sp, r_sp);
        }
        while (cue > 0) {
            r_a0 = (uint32_t)cue;
            psp_import_03069AE4();
            cue = gx_char_cutin_se(model, slot, frame, flags);
        }
    }
    PSP_CALL_END(0x03049448u);""",
    "duel-draw TF3 cut-in sound cues",
)

patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_000.c",
    "L_03000F50: PSP_MARK(0x03000F50u);\n",
    """L_03000F50:
    PSP_MARK(0x03000F50u);
    {
        extern void gx_yubel_trace_request(uint32_t, uint32_t);
        gx_yubel_trace_request(r_s4, r_s3);
    }
""",
    "Yubel trace cutin request",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_001.c",
    "L_03001908: PSP_MARK(0x03001908u);\n",
    """L_03001908: {
        extern void gx_yubel_trace_loaded(uint32_t, int32_t);
        gx_yubel_trace_loaded(r_a0, (int32_t)r_a1);
    }
    PSP_MARK(0x03001908u);
""",
    "Yubel trace AsyncLoad callback",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_imports.c",
    "void psp_import_030688B4(void) { PSP_ENTER(0x030688B4u); psp_hle_call(0xC6C15111u); }",
    """void psp_import_030688B4(void) {
    extern void gx_yubel_trace_search(uint32_t, uint32_t, uint32_t, uint32_t);
    const uint32_t ehp = r_a0, name = r_a1, caller = r_ra;
    PSP_ENTER(0x030688B4u);
    psp_hle_call(0xC6C15111u);
    gx_yubel_trace_search(ehp, name, r_v0, caller);
}""",
    "Yubel trace SearchEhp",
)
patch_exact(
    "build/deps/psprecomp/src/hle/iofilemgr.c",
    "    /* PSPRECOMP_TRACE_IO=1 names every open and whether it worked.",
    """    if (getenv("SETO_YUBEL_TRACE") &&
        (strstr(guest, "sce_lbn0x42a60_") || strstr(guest, "cutin_abdos01.ehp") ||
         strstr(host, "cutin_yuberu01.ehp")))
        fprintf(stderr, "[yubel] io %s -> %s (%s, %llu B)\\n", guest, host,
                f ? "ok" : "failed", (unsigned long long)(lbn_end - lbn_start));
    /* The general I/O trace names every open and whether it worked.""",
    "Yubel trace donor VFS open",
)

draw_voice_path = "build/reloc/duel-draw/dueldraw_funcs_072.c"
voice_anchor = """      if (_c) { psp_func_0306127C(); return; } }
    /* 03061200  lw         $v1, 160($s4) */"""
old_voice_hook = """      if (_c) { psp_func_0306127C(); return; } }
    { extern void gx_char_on_cutin_frame(uint32_t, uint32_t, uint32_t); gx_char_on_cutin_frame(r_s4, r_s1, r_s2); }
    /* 03061200  lw         $v1, 160($s4) */"""
voice_current = """      if (_c) { psp_func_0306127C(); return; } }
    {
        extern int gx_char_on_cutin_frame(uint32_t, uint32_t);
        if (gx_char_on_cutin_frame(r_s4, r_s2)) { psp_func_0306127C(); return; }
    }
    /* 03061200  lw         $v1, 160($s4) */"""
with open(os.path.join(ROOT, draw_voice_path), encoding="utf-8") as draw:
    content = draw.read()
voice_before = next((s for s in (old_voice_hook, voice_current) if s in content), voice_anchor)
patch_exact(
    draw_voice_path, voice_before,
    voice_current.replace("uint32_t, uint32_t);", "uint32_t, uint32_t, uint32_t);")
                 .replace("(r_s4, r_s2)", "(r_s4, r_s1, r_s2)"),
    "duel-draw 0x03061200 gx_char_on_cutin_frame",
)

draw_lip_path = "build/reloc/duel-draw/dueldraw_funcs_009.c"
patch_exact(
    draw_lip_path,
    """L_03010704: PSP_MARK(0x03010704u);
    if (r_v0 == r_zero) {
        extern int gx_char_lip_level(uint32_t);
        int _lv = gx_char_lip_level(r_s1);
        if (_lv >= 0) { r_v0 = (uint32_t)_lv; goto L_03010718; }
    }
    /* 03010704  addu       $a0, $v0, $zero */""",
    """L_03010704: PSP_MARK(0x03010704u);
    /* 03010704  addu       $a0, $v0, $zero */""",
    "duel-draw 0x03010704 restore native voice-level query",
)
patch_exact(
    draw_lip_path,
    """        goto L_030107AC;
    }
    /* 030106B0  lw         $a0, 0($s1) */
    r_a0 = psp_read32(r_s1 + 0);""",
    """        goto L_030107AC;
    }
    {
        extern int gx_char_lip_level(uint32_t);
        int level = gx_char_lip_level(r_s1);
        if (level >= 0) { r_v0 = (uint32_t)level; goto L_03010718; }
    }
    /* 030106B0  lw         $a0, 0($s1) */
    r_a0 = psp_read32(r_s1 + 0);""",
    "duel-draw 0x030106B0 use Yubel host voice level before native voice checks",
)
patch_exact(
    "build/reloc/duel-draw/dueldraw_funcs_022.c",
    """L_03024578: PSP_MARK(0x03024578u);
    {
        extern uint32_t gx_yubel_mouth_joint(uint32_t, uint32_t, uint32_t);
        r_v0 = gx_yubel_mouth_joint(r_s3, psp_read32(r_s4), r_v0);
    }
    /* 03024578  bnel       $s0, $v0, 0x030245A0 */""",
    """L_03024578: PSP_MARK(0x03024578u);
    /* 03024578  bnel       $s0, $v0, 0x030245A0 */""",
    "duel-draw 0x03024578 restore lookup through the controller",
)

for address, offset, decl, call in [
    ("03010118", 36, "int gx_char_joint_override(uint32_t, uint32_t)", "gx_char_joint_override(r_a0, r_a1)"),
    ("03010124", 40, "int gx_char_effect_override(uint32_t, uint32_t, uint32_t, uint32_t)",
     "gx_char_effect_override(r_a0, r_a1, r_a2, r_a3)"),
]:
    label = f"L_{address}: PSP_MARK(0x{address}u);\n"
    instruction = f"    /* {address}  lw         $v0, {offset}($a0) */"
    patch_exact(
        draw_lip_path, label + instruction,
        label + f"""    {{
        extern {decl};
        int result = {call};
        if (result >= 0) {{
            r_v0 = (uint32_t)result;
            if (psp_ra_is_jump(r_ra)) {{ psp_dispatch(r_ra); return; }}
            PSP_SP_CHECK(0x{address}u);
            return;
        }}
    }}
""" + instruction,
        f"duel-draw 0x{address} Yubel controller callback",
    )

print("All Phase C patches applied cleanly.")
