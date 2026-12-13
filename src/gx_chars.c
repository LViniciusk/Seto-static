/* Pure GX Free Duel character and recipe hooks. */
#include <psprecomp/mem.h>
#include <psprecomp/hle.h>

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
#define GX_DONOR_CUTIN_STR     0x030705A0u /* "cutin_abdos01.ehp" */
#define GX_DONOR_CUTIN_LBN     0x42A60ul
#define GX_CUTIN_BUFFER_BASE   0x04400000u
#define GX_CUTIN_BUFFER_SIZE   0x00190000u
#define GX_CUTIN_SLOTS         4u

/* Unused upper half of 0x06600000..0x0660FFFF GX extra window
 * (extended trunk only occupies 0x06600000..0x06600FA0). */
#define GX_CHAR_SCRATCH        0x0660A000u
#define GX_CHAR_NAME_OFF       0x0020u
#define GX_CHAR_CLASS_OFF      0x01C0u
#define GX_RECIPE_SCRATCH      0x06601000u
#define GX_RECIPE_NAME_OFF     0x0004u
#define GX_RECIPE_YDC_OFF      0x0044u
#define GX_RECIPE_STRIDE       0x0130u
#define GX_RECIPE_LIST_MAX     6u
#define GX_RECIPE_INFO_SIZE    18u

typedef struct {
    uint16_t slot, frame, sound;
} gx_cutin_sound;

typedef struct {
    uint16_t id;
    uint16_t owner;
    uint16_t rank;
    const char *name;
    const char *name_ptbr;
    const uint8_t *deck;
    uint32_t deck_size;
} gx_recipe;

typedef struct {
    uint16_t id;
    const char *name;
    const char *cutin;
    const char *voice;
    uint16_t recipes[GX_RECIPE_LIST_MAX];
    const gx_cutin_sound *sounds;
    uint16_t disc_open_frame;
    uint8_t duel_tab;
    uint8_t duel_class;
    uint16_t lines[25];
    uint8_t joints[33];
    uint32_t effects[5][7];
} gx_character;

typedef struct {
    uint16_t id;
    uint8_t costume;
    uint8_t duel_class;
    const char *cutin;
    const char *voice;
    uint16_t recipes[GX_RECIPE_LIST_MAX];
    const uint16_t *lines;
    uint16_t line_count;
    uint8_t joints[33];
    uint32_t effects[5][7];
} gx_alt_costume;

#include "build/gx_data/gx_characters.h"
#include "build/gx_data/gx_id_map.h"

#define GX_CHAR_COUNT (sizeof g_gx_characters / sizeof *g_gx_characters)
#define GX_ALT_COSTUME_COUNT (sizeof g_gx_alt_costumes / sizeof *g_gx_alt_costumes)
#define GX_RECIPE_COUNT (sizeof g_gx_recipes / sizeof *g_gx_recipes)
#define GX_CHAR_SCRATCH_STRIDE 0x200u
#define GX_CHAR_RECIPE_INFO_OFF 0xA0u
#define GX_ALT_RECIPE_INFO_BASE 0x0660FA00u
#define GX_ALT_CLASS_SCRATCH   0x0660FC00u

_Static_assert(GX_CHAR_SCRATCH + GX_CHAR_COUNT * GX_CHAR_SCRATCH_STRIDE <= GX_ALT_RECIPE_INFO_BASE,
               "Free Duel character scratch space exhausted");
_Static_assert(GX_RECIPE_SCRATCH + GX_RECIPE_COUNT * GX_RECIPE_STRIDE <= GX_CHAR_SCRATCH,
               "Free Duel recipe scratch space exhausted");
_Static_assert(GX_ALT_RECIPE_INFO_BASE + GX_ALT_COSTUME_COUNT * GX_RECIPE_INFO_SIZE <= GX_ALT_CLASS_SCRATCH,
               "Free Duel costume recipe scratch space exhausted");

static uint8_t g_active_costume[256];

static const gx_character *find_character(uint32_t id) {
    for (size_t i = 0; i < GX_CHAR_COUNT; i++)
        if (g_gx_characters[i].id == id) return &g_gx_characters[i];
    return NULL;
}

static const gx_alt_costume *find_alt_costume(uint32_t id, uint32_t costume) {
    for (size_t i = 0; i < GX_ALT_COSTUME_COUNT; i++)
        if (g_gx_alt_costumes[i].id == id && g_gx_alt_costumes[i].costume == costume)
            return &g_gx_alt_costumes[i];
    return NULL;
}

static const gx_recipe *find_recipe(uint32_t id) {
    for (size_t i = 0; i < GX_RECIPE_COUNT; i++)
        if (g_gx_recipes[i].id == id) return &g_gx_recipes[i];
    return NULL;
}

static uint32_t character_scratch(const gx_character *ch) {
    return GX_CHAR_SCRATCH + (uint32_t)(ch - g_gx_characters) * GX_CHAR_SCRATCH_STRIDE;
}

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

static int resolve_gx_path(const char *fname, char *out, size_t cap) {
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

static int resolve_gx_cutin_path(const char *fname, char *out, size_t cap) {
    const char *lang = getenv("SETO_LANG");
    if (lang && strcmp(lang, "pt-br") == 0) {
        const char *dirs[] = {getenv("SETO_LANG_DIR"), "build/lang/pt-br", "lang/pt-br"};
        for (size_t i = 0; i < sizeof dirs / sizeof *dirs; i++) {
            if (!dirs[i] || !dirs[i][0]) continue;
            snprintf(out, cap, "%s/%s", dirs[i], fname);
            FILE *f = fopen(out, "rb");
            if (f) {
                fclose(f);
                return 1;
            }
        }
    }
    return resolve_gx_path(fname, out, cap);
}

uint32_t gx_char_name_override(uint32_t chara_id) {
    const gx_character *ch = find_character(chara_id);
    if (!ch) return 0;
    uint32_t addr = character_scratch(ch) + GX_CHAR_NAME_OFF;
    if (!psp_mem_ptr(addr, 64u)) return 0;
    write_utf16le(addr, ch->name);
    return addr;
}

uint32_t gx_char_unlock_override(uint32_t chara_id) {
    if (!find_character(chara_id)) return 0;
    return chara_id == GX_CHAR_ID_YUBEL ? 1u : 3u;
}

static uint32_t write_recipe_info(uint32_t addr, const uint16_t *recipes) {
    uint8_t *record = psp_mem_ptr(addr, GX_RECIPE_INFO_SIZE);
    if (!record) return 0;
    memset(record, 0, GX_RECIPE_INFO_SIZE);
    psp_write16(addr, 3u);
    uint16_t count = 0;
    while (count < GX_RECIPE_LIST_MAX && recipes[count]) {
        psp_write16(addr + 4u + 2u * count, recipes[count]);
        count++;
    }
    psp_write16(addr + 2u, count);
    return addr;
}

uint32_t gx_char_recipe_info(uint32_t chara_id) {
    const gx_character *ch = find_character(chara_id);
    return ch ? write_recipe_info(character_scratch(ch) + GX_CHAR_RECIPE_INFO_OFF, ch->recipes) : 0;
}

uint32_t gx_free_duel_active_costume_recipe_info(uint32_t chara_id) {
    if (chara_id >= sizeof g_active_costume) return 0;
    const gx_alt_costume *alt = find_alt_costume(chara_id, g_active_costume[chara_id]);
    if (!alt) return 0;
    uint32_t addr = GX_ALT_RECIPE_INFO_BASE + (uint32_t)(alt - g_gx_alt_costumes) * GX_RECIPE_INFO_SIZE;
    return write_recipe_info(addr, alt->recipes);
}

static uint32_t recipe_scratch(const gx_recipe *recipe) {
    return GX_RECIPE_SCRATCH + (uint32_t)(recipe - g_gx_recipes) * GX_RECIPE_STRIDE;
}

uint32_t gx_recipe_rank_override(uint32_t recipe_id) {
    const gx_recipe *recipe = find_recipe(recipe_id);
    return recipe ? recipe->rank : 0;
}

uint32_t gx_recipe_save_override(uint32_t recipe_id) {
    const gx_recipe *recipe = find_recipe(recipe_id);
    if (!recipe) return 0;
    uint32_t addr = recipe_scratch(recipe);
    if (!psp_mem_ptr(addr, 2u)) return 0;
    psp_write16(addr, (uint16_t)(1u | (recipe->owner << 1)));
    return addr;
}

uint32_t gx_recipe_name_override(uint32_t recipe_id) {
    const gx_recipe *recipe = find_recipe(recipe_id);
    if (!recipe) return 0;
    uint32_t addr = recipe_scratch(recipe) + GX_RECIPE_NAME_OFF;
    if (!psp_mem_ptr(addr, 64u)) return 0;
    const char *lang = getenv("SETO_LANG");
    const char *name = recipe->name;
    if (recipe->name_ptbr && lang && strcmp(lang, "pt-br") == 0)
        name = recipe->name_ptbr;
    write_utf16le(addr, name);
    return addr;
}

uint32_t gx_recipe_ydc_override(uint32_t recipe_id) {
    const gx_recipe *recipe = find_recipe(recipe_id);
    if (!recipe || recipe->deck_size > GX_RECIPE_STRIDE - GX_RECIPE_YDC_OFF) return 0;
    uint32_t addr = recipe_scratch(recipe) + GX_RECIPE_YDC_OFF;
    if (psp_mem_write_block(addr, recipe->deck, recipe->deck_size) != 0) return 0;
    return addr;
}

uint32_t gx_duel_cutin_override(uint32_t chara_id, uint32_t orig_fname_ptr) {
    if (chara_id == 19u) {
        psp_io_set_cutin_override(0ul, NULL);
        return orig_fname_ptr;
    }
    if (chara_id != GX_CHAR_ID_YUBEL) return orig_fname_ptr;
    const gx_character *ch = find_character(chara_id);
    if (!ch) return orig_fname_ptr;
    char host_path[1024];
    if (!resolve_gx_cutin_path(ch->cutin, host_path, sizeof host_path)) {
        fprintf(stderr, "gx_chars: FAILED to locate cutin_yuberu01.ehp for chara=%u\n", chara_id);
        return orig_fname_ptr;
    }
    psp_io_set_cutin_override(GX_DONOR_CUTIN_LBN, host_path);
    fprintf(stderr, "gx_chars: cutin override chara=%u -> %s\n", chara_id, host_path);
    return GX_DONOR_CUTIN_STR;
}

int gx_char_is_custom_named(uint32_t chara_id) {
    return find_character(chara_id) != NULL;
}

unsigned gx_char_free_duel_tab(unsigned chara_id) {
    const gx_character *ch = find_character(chara_id);
    return ch ? ch->duel_tab : 0u;
}

uint32_t gx_char_selection_record(uint32_t chara_id) {
    const gx_character *ch = find_character(chara_id);
    if (!ch) return 0;
    uint32_t addr = character_scratch(ch) + 4u;
    uint8_t *record = psp_mem_ptr(addr, 24u);
    if (!record) return 0;
    memset(record, 0, 24u);
    psp_write16(addr, (uint16_t)(chara_id | (1u << 10) | (1u << 13)));
    psp_write32(addr + 4u, 0x0941A5E0u);
    psp_write32(addr + 8u, 0x0941A5E0u);
    psp_write32(addr + 12u, 0x0941A5E0u);
    record[16] = ch->duel_class;
    return addr;
}

uint32_t gx_char_costume_count(uint32_t chara_id) {
    switch (chara_id) {
        case 2u: case 8u: case 11u: case 143u: return 2u;
        case 3u: return 3u;
        case 24u: return 4u;
        default: return 0u;
    }
}

void gx_char_set_active_costume(uint32_t chara_id, uint32_t costume) {
    if (chara_id < sizeof g_active_costume)
        g_active_costume[chara_id] = (uint8_t)costume;
}

int gx_char_is_native_alt(uint32_t chara_id, uint32_t costume) {
    return chara_id < 137u && find_alt_costume(chara_id, costume) != NULL;
}

uint32_t gx_char_selection_portrait_ex(uint32_t chara_id, uint32_t costume) {
    if (chara_id == 11u && costume == 1u) return 0u; /* Keep TF1's native HD Obelisk Blue portrait. */
    static uint32_t loaded[GX_CHAR_COUNT + GX_ALT_COSTUME_COUNT];
    const gx_alt_costume *alt = find_alt_costume(chara_id, costume);
    const gx_character *ch = alt ? NULL : find_character(chara_id);
    if (!alt && !ch) return 0;
    const char *cutin = alt ? alt->cutin : ch->cutin;
    size_t index = alt ? GX_CHAR_COUNT + (size_t)(alt - g_gx_alt_costumes) : (size_t)(ch - g_gx_characters);
    if (loaded[index]) return loaded[index];
    const uint32_t base = 0x04A80000u, stride = 0x5000u;
    const uint32_t total = (uint32_t)(GX_CHAR_COUNT + GX_ALT_COSTUME_COUNT) * stride;
    if (!psp_mem_ptr(base, total) && psp_mem_map_extra(base, total) != 0) return 0;
    char name[128], path[1024];
    snprintf(name, sizeof name, "%.*s_portrait.gim", (int)strlen(cutin) - 4, cutin);
    if (!resolve_gx_path(name, path, sizeof path)) return 0;
    FILE *file = fopen(path, "rb");
    if (!file) return 0;
    uint32_t addr = base + (uint32_t)index * stride;
    uint8_t *dst = psp_mem_ptr(addr, stride);
    size_t size = dst ? fread(dst, 1, stride, file) : 0;
    int overflow = fgetc(file) != EOF;
    fclose(file);
    if (size < 128 || overflow || memcmp(dst, "MIG.", 4)) return 0;
    loaded[index] = addr;
    return addr;
}

static uint32_t g_mini_char_id, g_mini_cur_costume;

void gx_char_set_mini_ctx(uint32_t chara_id, uint32_t costume) {
    g_mini_char_id = chara_id;
    g_mini_cur_costume = costume;
}

uint32_t gx_char_mini_portrait(uint32_t side) {
    int32_t target = (int32_t)g_mini_cur_costume + (side ? 1 : -1);
    if (target < 0) return 0u;
    return gx_char_selection_portrait_ex(g_mini_char_id, (uint32_t)target);
}

uint32_t gx_char_selection_portrait(uint32_t chara_id) {
    uint32_t costume = chara_id < sizeof g_active_costume ? g_active_costume[chara_id] : 0u;
    return gx_char_selection_portrait_ex(chara_id, costume);
}

uint32_t gx_char_duel_class(uint32_t packed) {
    static const char *const labels[][2] = {
        [1] = {"Slifer Red", "Slifer Vermelho"},
        [2] = {"Ra Yellow", "R\xe1 Amarelo"},
        [3] = {"Obelisk Blue", "Obelisco Azul"},
        [4] = {"Obelisk Blue", "Obelisco Azul"},
        [5] = {"Teacher", "Professor(a)"},
        [7] = {"West Academy", "Academia do Oeste"},
        [9] = {"East Academy", "Academia do Leste"},
        [10] = {"South Academy", "Academia do Sul"},
        [11] = {"Other", "Outro"},
        [12] = {"Arctic Academy", "Academia do Norte"},
    };
    const uint32_t id = packed & 0x3FFu;
    const uint32_t costume = (packed >> 10) & 3u;
    const gx_alt_costume *alt = find_alt_costume(id, costume);
    const gx_character *ch = find_character(id);
    if (!alt && !ch) return 0;
    const uint32_t cls = alt ? alt->duel_class : ch->duel_class;
    if (cls >= sizeof labels / sizeof *labels || !labels[cls][0]) return 0;
    const char *lang = getenv("SETO_LANG");
    uint32_t addr = ch ? (character_scratch(ch) + GX_CHAR_CLASS_OFF) : GX_ALT_CLASS_SCRATCH;
    if (!psp_mem_ptr(addr, 64u)) return 0;
    write_utf16le(addr, labels[cls][lang && !strcmp(lang, "pt-br")]);
    return addr;
}

int gx_char_class_color(uint32_t packed) {
    const uint32_t id = packed & 0x3FFu;
    const uint32_t costume = (packed >> 10) & 3u;
    const gx_alt_costume *alt = find_alt_costume(id, costume);
    const gx_character *ch = alt ? NULL : find_character(id);
    if (!alt && !ch) return -1;
    const uint32_t cls = alt ? alt->duel_class : ch->duel_class;
    switch (cls) {
        case 1: return 1;          /* Slifer Red */
        case 2: return 2;          /* Ra Yellow */
        case 3: case 4: return 3;  /* Obelisk Blue */
        default: return 0;         /* Beige/neutral (Teacher, Foreign Academy, Other) */
    }
}

static uint32_t load_gx_ehp(const char *path, uint32_t dst, uint32_t capacity) {
    FILE *file = fopen(path, "rb");
    if (!file) return 0;

    uint32_t loaded = 0;
    if (fseek(file, 0, SEEK_END) == 0) {
        long size = ftell(file);
        if (size >= 16 && (unsigned long)size <= capacity && fseek(file, 0, SEEK_SET) == 0) {
            uint8_t *buffer = psp_mem_ptr(dst, (uint32_t)size);
            if (buffer && fread(buffer, 1, (size_t)size, file) == (size_t)size &&
                memcmp(buffer, "EHP\x03", 4) == 0 && psp_read32(dst + 4u) == (uint32_t)size)
                loaded = (uint32_t)size;
        }
    }
    fclose(file);
    return loaded;
}

uint32_t gx_char_load_cutin(uint32_t entry, uint32_t dst, uint32_t capacity, uint32_t slot) {
    const uint32_t id = psp_read32(entry);
    const uint32_t costume = psp_read32(entry + 4u);
    const gx_alt_costume *alt = find_alt_costume(id, costume);
    const gx_character *ch = alt ? NULL : find_character(id);
    if (!alt && (!ch || ch->id == GX_CHAR_ID_YUBEL)) return 0; /* Retain the validated donor path. */
    char path[1024];
    if (!resolve_gx_cutin_path(alt ? alt->cutin : ch->cutin, path, sizeof path)) return 0;
    if (!alt && ch->id < 140u) return load_gx_ehp(path, dst, capacity);

    /* Preserve each draw entry's lifetime while giving the larger TF3 models room. */
    if (slot >= GX_CUTIN_SLOTS) return 0;
    if (!psp_mem_ptr(GX_CUTIN_BUFFER_BASE, GX_CUTIN_SLOTS * GX_CUTIN_BUFFER_SIZE) &&
        psp_mem_map_extra(GX_CUTIN_BUFFER_BASE, GX_CUTIN_SLOTS * GX_CUTIN_BUFFER_SIZE) != 0)
        return 0;
    dst = GX_CUTIN_BUFFER_BASE + slot * GX_CUTIN_BUFFER_SIZE;
    uint32_t size = load_gx_ehp(path, dst, GX_CUTIN_BUFFER_SIZE);
    if (size) psp_write32(entry + 8u, dst);
    return size;
}

int32_t gx_load_field_background(uint32_t kid, uint32_t dst, uint32_t capacity) {
    if (kid <= GX_TF1_EXT_KID_MAX - GX_NEW_CARDS || kid > GX_TF1_EXT_KID_MAX) return 0;
    char name[32], path[1024];
    snprintf(name, sizeof name, "fmagic%04u.ehp", (unsigned)kid);
    uint32_t bytes = resolve_gx_path(name, path, sizeof path) ? load_gx_ehp(path, dst, capacity) : 0;
    return bytes ? (int32_t)bytes : -1;
}

static int is_cutin_scene(uint32_t action) {
    return action == 1u || (action >= 16u && action <= 18u);
}

static uint32_t alt_voice_key(uint32_t model, uint32_t action) {
    if (action > 24u) return 0;
    if (is_cutin_scene(action)) return action;
    uint32_t cue = psp_read32(model + 96u);
    /* Align the shared combat cue groups in the TF1 and TF3 banks. */
    if ((action == 2u && cue >= 2u && cue <= 25u) ||
        (action == 3u && cue >= 26u && cue <= 28u) ||
        ((action == 5u || action == 6u || action == 7u || action == 20u || action == 21u)
         && cue >= 29u && cue <= 73u))
        return GX_ALT_COMBAT_CUE_BASE + cue - 2u;
    if ((action == 9u || action == 10u || action == 22u || action == 23u) && cue >= 75u && cue <= 94u)
        return GX_ALT_COMBAT_CUE_BASE + cue - 1u;
    if ((action == 11u || action == 19u) && cue >= 103u && cue <= 114u)
        return GX_ALT_COMBAT_CUE_BASE + cue - 1u;
    if (action == 4u && cue >= 122u && cue <= 123u)
        return GX_ALT_COMBAT_CUE_BASE + cue;
    if (action == 8u && cue == 124u) return GX_ALT_COMBAT_CUE_BASE + 125u;
    if ((action == 12u && cue >= 125u && cue <= 127u) ||
        (action == 13u && cue >= 128u && cue <= 131u))
        return GX_ALT_COMBAT_CUE_BASE + cue + 3u;
    return action;
}

uint32_t gx_char_subtitle(uint32_t model, uint32_t native_voice_active) {
    const uint32_t id = psp_read32(model);
    const uint32_t action = psp_read32(model + 0x40);
    const uint32_t words = psp_read32(model + 0x10);
    if (!words) return 0;
    const gx_alt_costume *alt = find_alt_costume(id, psp_read32(model + 4u));
    if (alt) {
        uint32_t key = alt_voice_key(model, action);
        uint32_t line = key < alt->line_count ? alt->lines[key] : 0;
        return line && line <= psp_read32(words) ? line : 0;
    }
    if (native_voice_active) return 0;
    const gx_character *ch = find_character(id);
    if (!ch || action >= sizeof ch->lines / sizeof ch->lines[0]) return 0;
    const uint32_t line = ch->lines[action];
    return line && line < psp_read32(words) ? line + 1u : 0;
}

void gx_char_disc_open_timing(uint32_t model, uint32_t effect) {
    const gx_character *ch = find_character(psp_read32(model));
    if (!ch || !ch->disc_open_frame || psp_read32(model + 64u) != 1u) return;
    psp_write32(effect + 4u, ch->disc_open_frame);
    psp_write32(effect + 8u, ch->disc_open_frame + 8u);
}

int gx_char_cutin_se(uint32_t model, uint32_t slot, uint32_t frame, uint32_t flags_addr) {
    const gx_character *ch = model ? find_character(psp_read32(model)) : NULL;
    if (!ch) return -1;
    int handled = ch->disc_open_frame && psp_read32(model + 64u) == 1u;
    uint32_t flags = psp_read32(flags_addr);
    uint32_t bit = 1u;
    for (const gx_cutin_sound *cue = ch->sounds; cue->slot != UINT16_MAX; cue++) {
        if (cue->slot != slot) continue;
        handled = 1;
        if (!(flags & bit) && frame >= cue->frame) {
            psp_write32(flags_addr, flags | bit);
            return cue->sound;
        }
        bit <<= 1;
    }
    return handled ? 0 : -1;
}

static const uint8_t *load_voice_bank(const char *name, size_t i, size_t *out_size) {
    static struct {
        uint8_t *data;
        size_t size;
        int attempted;
    } banks[GX_CHAR_COUNT + GX_ALT_COSTUME_COUNT];
    if (!banks[i].attempted) {
        banks[i].attempted = 1;
        char path[1024];
        if (resolve_gx_path(name, path, sizeof path)) {
            FILE *f = fopen(path, "rb");
            if (f) {
                fseek(f, 0, SEEK_END);
                long sz = ftell(f);
                fseek(f, 0, SEEK_SET);
                if (sz > 8 && sz <= 16 * 1024 * 1024) {
                    uint8_t *buf = (uint8_t *)malloc((size_t)sz);
                    if (buf && fread(buf, 1, (size_t)sz, f) == (size_t)sz &&
                        memcmp(buf, "YVB2", 4) == 0) {
                        banks[i].data = buf;
                        banks[i].size = (size_t)sz;
                    } else {
                        free(buf);
                    }
                }
                fclose(f);
            }
        }
    }
    *out_size = banks[i].size;
    return banks[i].data;
}

static uint32_t rd_le32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int voice_lookup(const char *name, size_t index, uint32_t action, const uint8_t **out_riff,
                        uint32_t *out_sz, int32_t *out_trigger) {
    size_t sz = 0;
    const uint8_t *bank = load_voice_bank(name, index, &sz);
    if (!bank || sz < 8u) return 0;
    uint32_t count = rd_le32(bank + 4u);
    if (action >= count || count > (sz - 8u) / 12u) return 0;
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

static uint32_t g_cutin_voice_model;

int gx_char_on_cutin_frame(uint32_t model, uint32_t schedule, uint32_t frame) {
    if (!model) return 0;
    const uint32_t id = psp_read32(model);
    const uint32_t action = psp_read32(model + 64u);
    const gx_character *ch = find_character(id);
    const gx_alt_costume *alt = find_alt_costume(id, psp_read32(model + 4u));
    if (!ch && !alt) return 0;
    /* TF1 resets the cue index to -1 at each cut-in. Leave it pending until the TF3 cue. */
    if ((int32_t)psp_read32(model + 160u) >= 0 || !seto_jp_voice_enabled()) return 1;
    const char *voice = alt ? alt->voice : ch->voice;
    size_t index = alt ? GX_CHAR_COUNT + (size_t)(alt - g_gx_alt_costumes)
                       : (size_t)(ch - g_gx_characters);
    const uint8_t *riff = NULL;
    uint32_t rsz = 0;
    int32_t trigger = 0;
    uint32_t key = alt ? alt_voice_key(model, action) : action;
    if (!voice_lookup(voice, index, key, &riff, &rsz, &trigger)) return 1;
    if (alt && !is_cutin_scene(action) && schedule) {
        int32_t native_trigger = (int32_t)psp_read32(schedule + 4u);
        if (native_trigger >= 0) trigger = native_trigger;
    }
    if ((int32_t)frame >= trigger) {
        psp_write32(model + 160u, 0u);
        psp_write32(model + 92u, 0u);
        g_cutin_voice_model = model;
        seto_voice_play_at3(riff, rsz);
    }
    return 1;
}

int gx_char_lip_level(uint32_t model) {
    if (!model || !seto_jp_voice_enabled()) return -1;
    const uint32_t id = psp_read32(model);
    const uint32_t action = psp_read32(model + 64u);
    const gx_alt_costume *alt = find_alt_costume(id, psp_read32(model + 4u));
    if (alt) {
        if (is_cutin_scene(action) || action == 0u || action > 24u) return -1;
        if (g_cutin_voice_model != model) return 0;
    } else if (!find_character(id)) {
        return -1;
    } else if (is_cutin_scene(action)) {
        if (id < 152u) return -1;
    } else if (action == 0u || action > 24u) {
        return -1;
    }
    if ((int32_t)psp_read32(model + 160u) < 0) return 0;
    int level = seto_voice_lip_level();
    return level < 0 ? 0 : level;
}

void gx_char_init_controller(uint32_t model) {
    if (find_character(psp_read32(model)))
        psp_write32(model + 28u, 0x03024470u); /* Shared cut-in frame callback. */
}

int gx_char_joint_override(uint32_t model, uint32_t joint) {
    const uint32_t id = psp_read32(model);
    const gx_alt_costume *alt = find_alt_costume(id, psp_read32(model + 4u));
    if (alt) return joint < sizeof alt->joints ? alt->joints[joint] : 0;
    const gx_character *ch = find_character(id);
    if (!ch) return -1;
    return joint < sizeof ch->joints ? ch->joints[joint] : 0;
}

int gx_char_effect_override(uint32_t model, uint32_t pos, uint32_t rot, uint32_t socket) {
    const gx_character *ch = find_character(psp_read32(model));
    if (!ch) return -1;

    const uint32_t index = socket - 37u;
    /* Use the identity offset when the original controller has no matching socket. */
    const uint32_t *transform = ch->effects[index < 5u ? index : 4u];
    for (uint32_t i = 0; i < 3u; i++)
        psp_write32(pos + 4u * i, transform[i]);
    psp_write32(pos + 12u, 0x3f800000u);
    for (uint32_t i = 0; i < 4u; i++)
        psp_write32(rot + 4u * i, transform[3u + i]);
    return 1;
}
