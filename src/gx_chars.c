/* Pure GX Phase C character & recipe hooks (Stage 1 PoC: Yubel). */
#include <psprecomp/mem.h>
#include <psprecomp/hle.h>
#include "build/gx_data/gx_yubel_deck.h"

#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <sys/stat.h>
#else
#include <sys/stat.h>
#endif

extern void psp_io_set_cutin_override(unsigned long lbn, const char *host_path);
extern int seto_jp_voice_enabled(void);
extern void seto_voice_play_at3(const uint8_t *riff, uint32_t size);
extern int seto_voice_lip_level(void);

#define GX_CHAR_ID_YUBEL       137u
#define GX_RECIPE_ID_YUBEL     336u
#define GX_DONOR_CUTIN_STR     0x030705A0u /* "cutin_abdos01.ehp" */
#define GX_DONOR_CUTIN_LBN     0x42A60ul

/* Unused upper half of 0x06600000..0x0660FFFF GX extra window
 * (extended trunk only occupies 0x06600000..0x06600FA0). */
#define GX_CHAR_SCRATCH        0x0660A000u
#define GX_CHAR_SAVE_OFF       0x0000u
#define GX_CHAR_NAME_OFF       0x0020u
#define GX_CHAR_RNAME_OFF      0x0060u
#define GX_CHAR_YDC_OFF        0x00C0u

static uint32_t gx_yubel_ehp;

void gx_yubel_trace(const char *format, ...) {
    if (!getenv("SETO_YUBEL_TRACE")) return;
    char line[512];
    va_list args;
    va_start(args, format);
    vsnprintf(line, sizeof line, format, args);
    va_end(args);
    static char hud[3][512];
    const int hud_line = strncmp(line, "HUD ", 4) == 0 ? 0 :
                         strstr(line, "from=03049bc8") ? 1 :
                         strstr(line, "from=03049be8") ? 2 : -1;
    if (hud_line >= 0) {
        if (strcmp(hud[hud_line], line) == 0) return;
        snprintf(hud[hud_line], sizeof hud[hud_line], "%s", line);
    }
    fprintf(stderr, "[yubel] %s\n", line);
}

void gx_yubel_trace_request(uint32_t entry, uint32_t name) {
    if (!getenv("SETO_YUBEL_TRACE")) return;
    char file[128];
    const char *filename = name ? psp_str(name, file, sizeof file) : "(null)";
    gx_yubel_trace("cutin request id=%u costume=%u entry=%08x file=%s",
                   psp_read32(entry), psp_read32(entry + 4), entry, filename);
}

void gx_yubel_trace_loaded(uint32_t entry, int32_t bytes) {
    if (!getenv("SETO_YUBEL_TRACE")) return;
    const uint32_t id = psp_read32(entry);
    const uint32_t costume = psp_read32(entry + 4);
    const uint32_t ehp = psp_read32(entry + 8);
    gx_yubel_trace("AsyncLoad id=%u costume=%u entry=%08x bytes=%d ehp=%08x",
                   id, costume, entry, bytes, ehp);
    if (id == GX_CHAR_ID_YUBEL)
        gx_yubel_ehp = bytes > 0 ? ehp : 0;
}

void gx_yubel_trace_search(uint32_t ehp, uint32_t name, uint32_t result, uint32_t caller) {
    if (!ehp || ehp != gx_yubel_ehp || !name) return;
    char file[128];
    psp_str(name, file, sizeof file);
    gx_yubel_trace("SearchEhp from=%08x name=%s result=%08x", caller, file, result);
}

static void write_utf16le(uint32_t addr, const char *ascii) {
    size_t i = 0;
    for (; ascii[i] && i < 31; i++) {
        psp_write16(addr + (uint32_t)(i * 2u), (uint16_t)(unsigned char)ascii[i]);
    }
    psp_write16(addr + (uint32_t)(i * 2u), 0u);
}

static int resolve_gx_cutin_path(const char *fname, char *out, size_t cap) {
    const char *env = getenv("SETO_GX_DATA_DIR");
    const char *cands[3];
    char buf[3][1024];
    int n = 0;
    if (env && env[0]) {
        snprintf(buf[n], sizeof buf[n], "%s/%s", env, fname);
        cands[n] = buf[n]; n++;
    }
    snprintf(buf[n], sizeof buf[n], "build/gx_data/%s", fname);
    cands[n] = buf[n]; n++;
    snprintf(buf[n], sizeof buf[n], "gx_data/%s", fname);
    cands[n] = buf[n]; n++;
    for (int i = 0; i < n; i++) {
        FILE *f = fopen(cands[i], "rb");
        if (f) {
            fclose(f);
            snprintf(out, cap, "%s", cands[i]);
            return 1;
        }
    }
    return 0;
}

uint32_t gx_char_name_override(uint32_t chara_id) {
    if (chara_id != GX_CHAR_ID_YUBEL) return 0u;
    if (!psp_mem_ptr(GX_CHAR_SCRATCH, 256u)) return 0u;
    write_utf16le(GX_CHAR_SCRATCH + GX_CHAR_NAME_OFF, "Yubel");
    return GX_CHAR_SCRATCH + GX_CHAR_NAME_OFF;
}

uint32_t gx_char_unlock_override(uint32_t chara_id) {
    return (chara_id == GX_CHAR_ID_YUBEL) ? 1u : 0u;
}

uint32_t gx_recipe_save_override(uint32_t recipe_id) {
    if (recipe_id != GX_RECIPE_ID_YUBEL) return 0u;
    if (!psp_mem_ptr(GX_CHAR_SCRATCH, 256u)) return 0u;
    /* bit 0 = unlocked, bits 1..8 = owner chara_id (137) */
    psp_write16(GX_CHAR_SCRATCH + GX_CHAR_SAVE_OFF,
                (uint16_t)(1u | (GX_CHAR_ID_YUBEL << 1)));
    return GX_CHAR_SCRATCH + GX_CHAR_SAVE_OFF;
}

uint32_t gx_recipe_name_override(uint32_t recipe_id) {
    if (recipe_id != GX_RECIPE_ID_YUBEL) return 0u;
    if (!psp_mem_ptr(GX_CHAR_SCRATCH, 256u)) return 0u;
    write_utf16le(GX_CHAR_SCRATCH + GX_CHAR_RNAME_OFF, "Yubel 01");
    return GX_CHAR_SCRATCH + GX_CHAR_RNAME_OFF;
}

uint32_t gx_recipe_ydc_override(uint32_t recipe_id) {
    if (recipe_id != GX_RECIPE_ID_YUBEL) return 0u;
    if (!psp_mem_ptr(GX_CHAR_SCRATCH + GX_CHAR_YDC_OFF, GX_YUBEL_YDC_SIZE)) return 0u;
    if (psp_mem_write_block(GX_CHAR_SCRATCH + GX_CHAR_YDC_OFF,
                            g_gx_yubel_ydc, GX_YUBEL_YDC_SIZE) != 0)
        return 0u;
    return GX_CHAR_SCRATCH + GX_CHAR_YDC_OFF;
}

uint32_t gx_duel_cutin_override(uint32_t chara_id, uint32_t orig_fname_ptr) {
    if (chara_id == 19u) {
        psp_io_set_cutin_override(0ul, NULL);
        return orig_fname_ptr;
    }
    if (chara_id != GX_CHAR_ID_YUBEL) return orig_fname_ptr;
    char host_path[1024];
    if (!resolve_gx_cutin_path("cutin_yuberu01.ehp", host_path, sizeof host_path)) {
        fprintf(stderr, "gx_chars: FAILED to locate cutin_yuberu01.ehp for chara=%u\n", chara_id);
        return orig_fname_ptr;
    }
    psp_io_set_cutin_override(GX_DONOR_CUTIN_LBN, host_path);
    fprintf(stderr, "gx_chars: cutin override chara=%u -> %s\n", chara_id, host_path);
    return GX_DONOR_CUTIN_STR;
}

int gx_char_is_custom_named(uint32_t chara_id) {
    return chara_id == GX_CHAR_ID_YUBEL;
}

uint32_t gx_yubel_subtitle(uint32_t model) {
    if (psp_read32(model) != GX_CHAR_ID_YUBEL) return 0;

    /* TF1 cut-in actions mapped to representative lines in Yubel's TF3 table. */
    static const uint8_t line_by_action[] = {
        [1] = 1,    /* duel start */
        [2] = 4,    /* turn start */
        [3] = 27,   /* draw */
        [4] = 114,  /* set spell or trap */
        [5] = 40,   /* activate from hand */
        [6] = 34, [7] = 34, [20] = 34, /* activate on the field */
        [8] = 116,  /* set monster */
        [9] = 74, [10] = 74, [22] = 74, [23] = 74, /* summon */
        [11] = 100, [19] = 100, /* attack */
        [12] = 118, /* end turn */
        [13] = 120, [14] = 125, [15] = 124, /* damage */
        [16] = 128, [17] = 129, [18] = 130, /* duel result */
        [21] = 40,  /* signature activation from hand */
        [24] = 134, /* shock */
    };
    const uint32_t action = psp_read32(model + 0x40);
    const uint32_t words = psp_read32(model + 0x10);
    if (!words || action >= sizeof line_by_action) return 0;
    const uint32_t line = line_by_action[action];
    return line < psp_read32(words) ? line : 0;
}

static const uint8_t *load_yubel_voice_bank(size_t *out_size) {
    static int attempted = 0;
    static uint8_t *bank = NULL;
    static size_t bank_size = 0;
    if (!attempted) {
        attempted = 1;
        char path[1024];
        if (resolve_gx_cutin_path("yubel_voice.bin", path, sizeof path)) {
            FILE *f = fopen(path, "rb");
            if (f) {
                fseek(f, 0, SEEK_END);
                long sz = ftell(f);
                fseek(f, 0, SEEK_SET);
                if (sz > 8 && sz <= 16 * 1024 * 1024) {
                    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
                    if (buf && fread(buf, 1, (size_t)sz, f) == (size_t)sz &&
                        memcmp(buf, "YVB2", 4) == 0) {
                        bank = buf;
                        bank_size = (size_t)sz;
                    } else {
                        free(buf);
                    }
                }
                fclose(f);
            }
        }
    }
    if (out_size) *out_size = bank_size;
    return bank;
}

static uint32_t rd_le32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int yubel_voice_lookup(uint32_t action, const uint8_t **out_riff,
                              uint32_t *out_sz, int32_t *out_trigger) {
    size_t sz = 0;
    const uint8_t *bank = load_yubel_voice_bank(&sz);
    if (!bank || sz < 8u) return 0;
    uint32_t count = rd_le32(bank + 4u);
    if (action >= count || 8u + (size_t)count * 12u > sz) return 0;
    const uint8_t *ent = bank + 8u + (size_t)action * 12u;
    uint32_t off = rd_le32(ent + 0u);
    uint32_t rsz = rd_le32(ent + 4u);
    int32_t trig = (int32_t)rd_le32(ent + 8u);
    if (rsz < 44u || (uint64_t)off + (uint64_t)rsz > (uint64_t)sz) return 0;
    if (out_riff) *out_riff = bank + off;
    if (out_sz) *out_sz = rsz;
    if (out_trigger) *out_trigger = trig;
    return 1;
}

int gx_yubel_on_cutin_frame(uint32_t model, uint32_t frame) {
    if (!model || psp_read32(model) != GX_CHAR_ID_YUBEL) return 0;
    /* TF1 resets the cue index to -1 at each cut-in. Leave it pending until the TF3 cue. */
    if ((int32_t)psp_read32(model + 160u) >= 0 || !seto_jp_voice_enabled()) return 1;
    const uint32_t action = psp_read32(model + 64u);
    const uint8_t *riff = NULL;
    uint32_t rsz = 0;
    int32_t trigger = 0;
    if (yubel_voice_lookup(action, &riff, &rsz, &trigger) && (int32_t)frame >= trigger) {
        psp_write32(model + 160u, 0u);
        seto_voice_play_at3(riff, rsz);
    }
    return 1;
}

int gx_yubel_lip_level(uint32_t model) {
    if (!model || psp_read32(model) != GX_CHAR_ID_YUBEL)
        return -1;
    const uint32_t action = psp_read32(model + 64u);
    if (action <= 1u || (action >= 16u && action <= 18u) || action > 24u ||
        (int32_t)psp_read32(model + 160u) < 0 || !seto_jp_voice_enabled())
        return -1;
    return seto_voice_lip_level();
}

void gx_yubel_init_controller(uint32_t model) {
    if (psp_read32(model) == GX_CHAR_ID_YUBEL)
        psp_write32(model + 28u, 0x03024470u); /* Shared cut-in frame callback. */
}

int gx_yubel_joint_override(uint32_t model, uint32_t joint) {
    /* TF3 Yubel costume 0, joint selector at 0x03077978. */
    static const uint8_t joints[] = {
        42, 0, 0, 0, 19, 22, 23, 24, 25, 53, 54, 26, 27, 60, 4, 2, 1,
        9, 7, 6, 35, 34, 33, 41, 40, 39, 12, 0, 0, 34, 0, 28, 29,
    };
    if (psp_read32(model) != GX_CHAR_ID_YUBEL) return -1;
    return joint < sizeof joints ? joints[joint] : 0;
}

int gx_yubel_effect_override(uint32_t model, uint32_t pos, uint32_t rot, uint32_t socket) {
    /* TF1 sockets 37–41 correspond to TF3 sockets 42–46. Data at 0x03094C70. */
    static const uint32_t transforms[][7] = {
        {0xc117d429u, 0xc03184a7u, 0x3b370d5bu, 0xbbe50f23u, 0x3f3502aeu, 0x3be50f1fu, 0x3f3502b1u},
        {0x40fe54ceu, 0x40dfb2c6u, 0xc0335de2u, 0x3814c188u, 0xbac6f676u, 0xbc6e8445u, 0x3f7ff8fbu},
        {0, 0, 0x42300000u, 0x3f800000u, 0, 0, 0},
        {0x41c9ab0bu, 0xbfd30b4bu, 0xc18a4de4u, 0xbca94025u, 0xbf7bde49u, 0x3dbfca7bu, 0xbe1ab1a9u},
        {0, 0, 0, 0, 0, 0, 0x3f800000u},
    };
    if (psp_read32(model) != GX_CHAR_ID_YUBEL) return -1;

    const uint32_t index = socket - 37u;
    /* Use the identity offset when the original controller has no matching socket. */
    const uint32_t *transform = index < sizeof transforms / sizeof *transforms ?
        transforms[index] : transforms[4];
    for (uint32_t i = 0; i < 3u; i++)
        psp_write32(pos + 4u * i, transform[i]);
    psp_write32(pos + 12u, 0x3f800000u);
    for (uint32_t i = 0; i < 4u; i++)
        psp_write32(rot + 4u * i, transform[3u + i]);
    return 1;
}
