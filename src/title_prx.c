/* SETO-static S6: place the relocated modtitle image and run its module_start.
 *
 * The EBOOT is `modehsys` and exports 1,245 libehsys functions. libtitle.prx
 * imports 197 of them. Its own export table is empty, so the only binding that
 * matters is the other direction: each libtitle import is forwarded to the
 * real EBOOT export, resolved from the EBOOT's own module tables in guest RAM.
 *
 * The module links one PT_LOAD and reserves 12.7 MB of .bss, which does not fit
 * the RAM window next to sceFont_Library and the runtime heap. It is mapped in
 * the free window after the EBOOT and before VRAM (0x00640000..0x0126FE90).
 */
#include <psprecomp/mem.h>
#include <psprecomp/cpu.h>
#include <psprecomp/dispatch.h>
#include <psprecomp/hle.h>

#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TITLE_BASE      0x00640000u
#define TITLE_END_MAX   0x04000000u   /* VRAM starts here */
#define TITLE_UID       0x00070002u
/* The EBOOT's loader resolves libtitle.prx to this ISO extent before it calls
 * sceKernelLoadModule; the 0x38B12 size is the 232,210-byte ELF checked below. */
#define TITLE_LBN_PATH  "disc0:/sce_lbn0x5e70_size0x38b12"
/* The EBOOT corpus is relocated to 0x08000000 so the game's own pointers and
 * hashed handles occupy the live RAM window instead of the low scratch area. */
#define EBOOT_BASE      0x08000000u
#define EBOOT_INFO      (EBOOT_BASE + 0x0006B81Cu)   /* modehsys module info */
#define EBOOT_SIZE      0x00631A80u
#define TITLE_MAX_EXP   1300

static uint16_t rd16(const uint8_t *p) {
    return (uint16_t)(p[0] | (p[1] << 8));
}

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

void title_psp_recomp_register(void);

static int g_title_loaded;
static uint32_t g_title_gp, g_eboot_gp;
static struct { uint32_t nid, addr; } g_exports[TITLE_MAX_EXP];
static int g_nexports;

static int cmp_export(const void *a, const void *b) {
    uint32_t x = ((const uint32_t *)a)[0], y = ((const uint32_t *)b)[0];
    return x < y ? -1 : x > y;
}

/* Built from the EBOOT's .lib.ent table in guest memory. Only libehsys is
 * needed; the unnamed main-module entry is ignored. */
static int build_exports(uint32_t info) {
    if (info != EBOOT_INFO) {
        fprintf(stderr, "title PRX: EBOOT corpus is not relocated to 0x08000000 "
                        "(module info 0x%08X, expected 0x%08X); see README\n",
                info, EBOOT_INFO);
        return -1;
    }
    char name[29];
    for (int i = 0; i < 28; i++) name[i] = (char)psp_read8(info + 4u + (uint32_t)i);
    name[28] = 0;
    if (strcmp(name, "modehsys") != 0) {
        fprintf(stderr, "title PRX: EBOOT module is '%s', expected modehsys\n", name);
        return -1;
    }
    g_eboot_gp = psp_read32(info + 0x20);
    if (!g_eboot_gp) {
        fprintf(stderr, "title PRX: EBOOT module info has no $gp\n");
        return -1;
    }
    uint32_t ent = psp_read32(info + 0x24);
    uint32_t ent_end = psp_read32(info + 0x28);
    if (ent >= ent_end) {
        fprintf(stderr, "title PRX: empty EBOOT export table\n");
        return -1;
    }
    g_nexports = 0;
    for (uint32_t e = ent; e + 0x10 <= ent_end; ) {
        uint32_t namep = psp_read32(e);
        uint8_t ent_len = psp_read8(e + 8);
        uint8_t nvar = psp_read8(e + 9);
        uint16_t nfunc = psp_read16(e + 10);
        uint32_t table = psp_read32(e + 12);
        uint32_t stride = ent_len ? (uint32_t)ent_len * 4u : 0x10u;
        if (stride < 0x10) break;
        char lib[32] = "";
        if (namep) {
            for (int i = 0; i < 31; i++) {
                char c = (char)psp_read8(namep + (uint32_t)i);
                if (!c) break;
                lib[i] = c;
            }
        }
        if (strcmp(lib, "libehsys") == 0) {
            uint32_t total = (uint32_t)nfunc + nvar;
            for (uint16_t i = 0; i < nfunc; i++) {
                uint32_t nid = psp_read32(table + (uint32_t)i * 4u);
                uint32_t addr = psp_read32(table + (total + i) * 4u);
                if (addr < EBOOT_BASE || addr >= EBOOT_BASE + EBOOT_SIZE ||
                    !psp_lookup(addr)) continue;
                if (g_nexports < TITLE_MAX_EXP) {
                    g_exports[g_nexports].nid = nid;
                    g_exports[g_nexports].addr = addr;
                    g_nexports++;
                }
            }
            fprintf(stderr, "title PRX: %d libehsys exports in guest memory\n", nfunc);
        }
        e += stride;
    }
    if (!g_nexports) {
        fprintf(stderr, "title PRX: no libehsys export resolved\n");
        return -1;
    }
    qsort(g_exports, (size_t)g_nexports, sizeof g_exports[0], cmp_export);
    return 0;
}

static uint32_t title_export(uint32_t nid) {
    int lo = 0, hi = g_nexports - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (g_exports[mid].nid == nid) return g_exports[mid].addr;
        if (g_exports[mid].nid < nid) lo = mid + 1; else hi = mid - 1;
    }
    return 0;
}

/* Called by every libtitle import stub (the corpus is compiled with
 * -Dpsp_hle_call=title_import_forward). The call reaches the real EBOOT
 * function through psp_call_from_host(), so the guest register file, stack
 * arguments, $ra and frame chain are the normal generated path. */
static _Atomic int g_scene_state;
static _Atomic int g_scene_phase;

#if defined(HAVE_CHARALIST_CORPUS) || defined(HAVE_SHOP_CORPUS)
uint32_t psp_store_export(uint32_t nid, uint32_t *gp_out);
#endif
#ifdef HAVE_DECKTUT_CORPUS
uint32_t psp_decktut_export(uint32_t nid, uint32_t *gp_out);
#endif
#ifdef HAVE_DUEL_CORPUS
uint32_t psp_duel_export(uint32_t nid, uint32_t *gp_out);
#endif
#ifdef HAVE_EXTRA_CORPUS
uint32_t psp_extra_export(uint32_t nid, uint32_t *gp_out);
#endif
/* The title's English hint uses U+25A1, which its font leaves blank. Keep
 * the label the same length so adjacent entries in the message table stay put. */
static void title_fix_random_button_hint(uint32_t table) {
    static const uint16_t prefix[] = {0x25A1u, ' ', 'b', 'u', 't', 't', 'o', 'n', ':'};
    static const char replacement[] = "[Square]:";
    const uint32_t index = 76u;
    const uint32_t offsets = 12u;
    const uint32_t strings = 328u;

    if (!psp_mem_ptr(table, strings) ||
        psp_read32(table) != 79u ||
        psp_read32(table + 4u) != offsets ||
        psp_read32(table + 8u) != strings) return;
    const uint32_t start = psp_read32(table + offsets + index * 4u);
    const uint32_t end = psp_read32(table + offsets + (index + 1u) * 4u);
    if (start > end || end - start < sizeof prefix || end > 4058u - strings) return;

    const uint32_t text = table + strings + start;
    if (!psp_mem_ptr(text, sizeof prefix)) return;
    for (uint32_t i = 0; i < sizeof prefix / sizeof prefix[0]; i++) {
        if (psp_read16(text + i * 2u) != prefix[i]) return;
    }
    for (uint32_t i = 0; i < sizeof replacement - 1u; i++)
        psp_write16(text + i * 2u, (uint16_t)replacement[i]);
}

void title_import_forward(uint32_t nid) {
    if (getenv("SETO_TRACE_CONFIRM") && atomic_load(&g_scene_state) == 4 &&
        atomic_load(&g_scene_phase) == 6) {
        static uint32_t seen[64];
        static int nseen;
        int k = 0;
        while (k < nseen && seen[k] != nid) k++;
        if (k == nseen && nseen < 64) {
            seen[nseen++] = nid;
            fprintf(stderr, "title import p6: nid=0x%08X ra=0x%08X a0=0x%08X\n",
                    nid, psp_cpu.r[PSP_REG_RA], psp_cpu.r[PSP_REG_A0]);
        }
    }
    if (nid == 0xF6269B82u || nid == 0xF3F76017u ||
        nid == 0x4B85C861u || nid == 0x3DFAEBA9u) {
        psp_hle_call(nid);
        return;
    }
    uint32_t addr = title_export(nid);
    uint32_t gp = g_eboot_gp;
#if defined(HAVE_CHARALIST_CORPUS) || defined(HAVE_SHOP_CORPUS)
    if (!addr) addr = psp_store_export(nid, &gp);
#endif
#ifdef HAVE_EXTRA_CORPUS
    if (!addr) addr = psp_extra_export(nid, &gp);
#endif
#ifdef HAVE_DECKTUT_CORPUS
    if (!addr) addr = psp_decktut_export(nid, &gp);
#endif
#ifdef HAVE_DUEL_CORPUS
    if (!addr) addr = psp_duel_export(nid, &gp);
#endif
    if (!addr) {
        static unsigned logged;
        if (logged++ < 20)
            fprintf(stderr, "title PRX: import NID 0x%08X has no EBOOT export\n", nid);
        psp_ret(0x80020001u);
        return;
    }
    /* A cross-module call must run the callee with its own globals base. The
     * title code has no $gp-relative access, but the EBOOT does. */
    uint32_t caller_gp = psp_cpu.r[PSP_REG_GP];
    uint32_t caller_ra = psp_cpu.r[PSP_REG_RA];
    uint32_t win = psp_cpu.r[PSP_REG_A0];
    static const char english_messages[] = "title_msg_e.bin";
    const char *member = nid == 0xC6C15111u
        ? psp_mem_ptr(psp_cpu.r[PSP_REG_A1], sizeof english_messages) : NULL;
    const int fix_square_hint = member && !memcmp(member, english_messages, sizeof english_messages);
    psp_cpu.r[PSP_REG_GP] = gp;
    psp_call_from_host(addr);
    psp_cpu.r[PSP_REG_GP] = caller_gp;
    if (fix_square_hint)
        title_fix_random_button_hint(psp_cpu.r[PSP_REG_V0]);
    if (nid == 0xE29EEFC7u && caller_ra == 0x0066116Cu &&
        (win == 84u || win == 107u) && getenv("SETO_TRACE_NOVA")) {
        const uint32_t slot = psp_cpu.r[PSP_REG_V0];
        if (slot >= 0x08000000u && slot <= 0x0BFFFFEEu) {
            fprintf(stderr, "[NOVA_SLOT] type=%u level=%u count=%u recipes=%u,%u,%u,%u,%u,%u value=%u\n",
                    win, psp_read16(slot), psp_read16(slot + 2u),
                    psp_read16(slot + 4u), psp_read16(slot + 6u), psp_read16(slot + 8u),
                    psp_read16(slot + 10u), psp_read16(slot + 12u), psp_read16(slot + 14u),
                    psp_read16(slot + 16u));
        }
    }
    if (nid == 0x39ADDA9Fu && getenv("SETO_TRACE_CONFIRM") &&
        atomic_load(&g_scene_state) == 4 && atomic_load(&g_scene_phase) == 6 &&
        win >= 0x01200000u && win < 0x01270000u) {
        static int last_state = -1, last_sel = -1;
        static uint32_t last_pad;
        const int wstate = psp_read8(win + 233);
        const int sel = psp_read8(win + 211);
        const uint32_t pad = psp_read32(0x08101540u);
        if (wstate != last_state || sel != last_sel || pad != last_pad) {
            fprintf(stderr, "title window: state=%d sel=%d cfg=0x%02X pad=0x%08X "
                            "edge=0x%08X ret=0x%08X\n",
                    wstate, sel, psp_read8(win + 201), pad,
                    psp_read32(0x08101538u), psp_cpu.r[PSP_REG_V0]);
            last_state = wstate;
            last_sel = sel;
            last_pad = pad;
        }
    }
}

static void title_entered(uint32_t addr) {
    fprintf(stderr, "title: entered recompiled function 0x%08X (module_start)\n", addr);
}

/* Set from the guest's own step-1 dispatcher entry, so the host never reads
 * guest memory from its input thread. */
static _Atomic int g_menu_ready;

int psp_title_menu_ready(void) { return atomic_load(&g_menu_ready); }

/* The title reads the game's one-frame press edge at 0x08101530, and the
 * EBOOT input update clears it on its next run. If the title's frame lands
 * after that, the press is lost. Re-issue the edge on the guest's own input
 * update until the title reaches step 3; then stop. The same update carries
 * the menu buttons after START. */
static _Atomic int g_start_request;
static _Atomic int g_start_done;
static _Atomic int g_scene3;
static _Atomic int g_scene_cursor;
static _Atomic uint32_t g_menu_request;
static _Atomic uint32_t g_pad_request;
static int g_pad_on;
static int g_menu_on;
static int g_pad_release;

int psp_title_scene3(void) { return atomic_load(&g_scene3); }
int psp_title_scene_state(void) { return atomic_load(&g_scene_state); }
int psp_title_scene_phase(void) { return atomic_load(&g_scene_phase); }
int psp_title_scene_cursor(void) { return atomic_load(&g_scene_cursor); }

/* The name dialog's message-window object: byte 211 is the selected item.
 * Read-only, so the host can wait for the original code to consume a pulse
 * instead of assuming a fixed frame timing. */
int psp_title_confirm_sel(void) { return psp_read8(0x0126C898u + 211u); }
int psp_title_confirm_state(void) { return psp_read8(0x0126C898u + 233u); }

void psp_title_menu_request(uint32_t mask) {
    atomic_store(&g_menu_request, mask);
}

/* One frame of pad state, applied by the vblank hook so it cannot be cleared
 * before the game samples it. Used by the name-entry screens (state 4). */
void psp_title_pad_request(uint32_t mask) {
    atomic_store(&g_pad_request, mask);
}

/* Held analog/button state, applied every vblank until cleared. Used for
 * movement, where a one-frame press is not enough. */
static _Atomic uint32_t g_walk_mask;
static _Atomic int g_walk_x = 128, g_walk_y = 128;

void psp_title_walk(uint32_t mask, int ax, int ay) {
    atomic_store(&g_walk_x, ax);
    atomic_store(&g_walk_y, ay);
    atomic_store(&g_walk_mask, mask);
}

void psp_title_start_request(int on) {
    if (on) {
        atomic_store(&g_start_done, 0);
        atomic_store(&g_start_request, 1);
    } else {
        atomic_store(&g_start_request, 0);
    }
}

int psp_title_start_done(void) { return atomic_load(&g_start_done); }

static void title_input_update(uint32_t addr) {
    (void)addr;
    static int valid;
    static uint32_t last_input;
    static uint8_t last_event;
    int step = (short)psp_read16(0x0126C6FCu);
    int state = psp_read8(0x0126CF6Cu);
    int phase = (short)psp_read16(0x0126C700u);
    int cursor = psp_read8(0x0126CFBCu);
    atomic_store(&g_scene_state, state);
    atomic_store(&g_scene_phase, phase);
    atomic_store(&g_scene_cursor, cursor);
    if (state == 3) atomic_store(&g_scene3, 1);
    static int modal_trace_dumped;
    if (!modal_trace_dumped && state == 4 && phase == 6 &&
        getenv("SETO_TRACE_CONFIRM")) {
        fprintf(stderr, "title trace: recent function entries at scene=%d/%d\n",
                state, phase);
        psp_trace_dump();
        modal_trace_dumped = 1;
    }
    if (state == 4 && phase == 6) {
        const uint32_t input = psp_read32(0x08101530u);
        const uint8_t event = psp_read8(0x08262BF4u);
        const uint32_t caller = psp_cpu.r[PSP_REG_RA];
        static uint32_t last_caller;
        if (!valid || input != last_input || event != last_event ||
            caller != last_caller) {
            fprintf(stderr, "title event: input=0x%08X code=0x%02X caller=0x%08X\n",
                    input, event, caller);
            last_input = input;
            last_event = event;
            last_caller = caller;
            valid = 1;
        }
    } else {
        valid = 0;
    }

    uint32_t menu = atomic_load(&g_menu_request);
    if (menu && (state == 3 || (state == 4 && (phase == 9 ||
                               (phase == 6 && psp_title_confirm_state() == 3))))) {
        g_pad_on = 0;
        g_menu_on ^= 1;
        psp_ctrl_set(g_menu_on ? menu : 0u, 128, 128);
        return;
    }
    if (g_menu_on) { psp_ctrl_set(0, 128, 128); g_menu_on = 0; }

    const int wx = atomic_load(&g_walk_x), wy = atomic_load(&g_walk_y);
    const uint32_t walk = atomic_load(&g_walk_mask);
    if (walk || wx != 128 || wy != 128) {
        psp_ctrl_set(walk, (uint8_t)wx, (uint8_t)wy);
        return;
    }

    uint32_t pad = atomic_exchange(&g_pad_request, 0);
    if (pad) {
        if (state == 4 && phase == 6)
            fprintf(stderr, "title input: phase6 pad 0x%08X\n", pad);
        if (g_pad_on) { psp_ctrl_set(0, 128, 128); g_pad_on = 0; }
        psp_ctrl_set(pad, 128, 128);
        g_pad_release = 1;
        return;
    }
    if (g_pad_release) {
        psp_ctrl_set(0, 128, 128);
        g_pad_release = 0;
        return;
    }

    if (!atomic_load(&g_start_request) || atomic_load(&g_start_done) || step < 1) {
        if (g_pad_on) { psp_ctrl_set(0, 128, 128); g_pad_on = 0; }
        return;
    }
    if (step >= 3) {
        if (g_pad_on) { psp_ctrl_set(0, 128, 128); g_pad_on = 0; }
        atomic_store(&g_start_done, 1);
        return;
    }
    g_pad_on ^= 1;
    psp_ctrl_set(g_pad_on ? 0x00000008u : 0u, 128, 128);
}

static void title_confirm_widget_trace(uint32_t addr) {
    (void)addr;
    const int state = atomic_load(&g_scene_state);
    const int phase = atomic_load(&g_scene_phase);
    fprintf(stderr, "title confirm widget: scene=%d/%d pad=0x%08X event=0x%02X "
                    "caller=0x%08X a0=0x%08X s0=0x%08X s1=0x%08X s2=0x%08X\n",
            state, phase, psp_read32(0x08101530u), psp_read8(0x08262BF4u),
            psp_cpu.r[PSP_REG_RA], psp_cpu.r[PSP_REG_A0],
            psp_cpu.r[PSP_REG_S0], psp_cpu.r[PSP_REG_S1],
            psp_cpu.r[PSP_REG_S2]);
}

static void title_menu_ready(uint32_t addr) {
    (void)addr;
    atomic_store(&g_menu_ready, 1);
    psp_trace_watch(0x08035AC8u, title_input_update);
    if (getenv("SETO_TRACE_CONFIRM"))
        psp_trace_watch_label(0x0064C214u, title_confirm_widget_trace);
}

static void title_callback_entered(uint32_t addr) {
    fprintf(stderr, "title: entered recompiled callback 0x%08X\n", addr);
    psp_trace_watch(0x00647128u, title_menu_ready);
}

int psp_title_image_load(const char *path, uint32_t eboot_info) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "title PRX: cannot open %s\n", path); return -1; }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    rewind(f);
    uint8_t *d = n > 52 ? (uint8_t *)malloc((size_t)n) : NULL;
    if (!d || fread(d, 1, (size_t)n, f) != (size_t)n) {
        fclose(f); free(d);
        fprintf(stderr, "title PRX: cannot read %s\n", path);
        return -1;
    }
    fclose(f);

    if (memcmp(d, "\x7f" "ELF", 4) != 0 || d[4] != 1 || d[5] != 1 ||
        rd16(d + 18) != 8) {
        free(d);
        fprintf(stderr, "title PRX: not an ELF32 MIPS LE image\n");
        return -1;
    }

    uint32_t phoff = rd32(d + 28);
    uint16_t phentsize = rd16(d + 42), phnum = rd16(d + 44);
    if (phentsize < 32 || phoff + (uint32_t)phnum * phentsize > (uint32_t)n) {
        free(d);
        fprintf(stderr, "title PRX: bad program header table\n");
        return -1;
    }

    uint32_t off = 0, vaddr = 0, filesz = 0, memsz = 0;
    int ns = 0;
    for (uint16_t i = 0; i < phnum; i++) {
        const uint8_t *p = d + phoff + (uint32_t)i * phentsize;
        if (rd32(p) != 1) continue;               /* PT_LOAD */
        if (ns++) { free(d); fprintf(stderr, "title PRX: expected one PT_LOAD\n"); return -1; }
        off = rd32(p + 4);
        vaddr = rd32(p + 8);
        filesz = rd32(p + 16);
        memsz = rd32(p + 20);
    }
    if (ns != 1 || vaddr != TITLE_BASE) {
        free(d);
        fprintf(stderr, "title PRX: image is not one segment at 0x%08X\n", TITLE_BASE);
        return -1;
    }
    if (filesz > memsz || (uint64_t)off + filesz > (uint64_t)n ||
        (uint64_t)vaddr + memsz > TITLE_END_MAX) {
        free(d);
        fprintf(stderr, "title PRX: segment outside the reserved window\n");
        return -1;
    }
    if (psp_mem_map_extra(vaddr, memsz) != 0 ||
        psp_mem_write_block(vaddr, d + off, filesz) != 0) {
        free(d);
        fprintf(stderr, "title PRX: cannot place the image at 0x%08X\n", vaddr);
        return -1;
    }
    if (psp_read32(vaddr) != rd32(d + off)) {
        free(d);
        fprintf(stderr, "title PRX: read-back mismatch\n");
        return -1;
    }
    if (memsz > filesz && psp_read8(vaddr + filesz) != 0) {
        free(d);
        fprintf(stderr, "title PRX: .bss is not zero\n");
        return -1;
    }

    /* The module info is at p_paddr of the PT_LOAD (a file offset in a PRX). */
    uint32_t modoff = rd32(d + phoff + 12) & 0x7FFFFFFFu;
    if (modoff < off || modoff >= off + filesz) {
        free(d);
        fprintf(stderr, "title PRX: module info is outside the segment\n");
        return -1;
    }
    uint32_t info = vaddr + (modoff - off);
    char modname[29];
    for (int i = 0; i < 28; i++) modname[i] = (char)psp_read8(info + 4u + (uint32_t)i);
    modname[28] = 0;
    if (strcmp(modname, "modtitle") != 0) {
        free(d);
        fprintf(stderr, "title PRX: module is '%s', expected modtitle\n", modname);
        return -1;
    }
    g_title_gp = psp_read32(info + 0x20);

    title_psp_recomp_register();
    if (!psp_lookup(TITLE_BASE)) {
        free(d);
        fprintf(stderr, "title PRX: dispatch entry at 0x%08X is missing\n", TITLE_BASE);
        return -1;
    }
    if (build_exports(eboot_info ? eboot_info : EBOOT_INFO) != 0) {
        free(d);
        return -1;
    }
    /* Every dispatch into the module image runs with its $gp; the caller's is
     * restored on return. Imports switch to the EBOOT's in the forwarder. */
    psp_dispatch_module_gp(TITLE_BASE, TITLE_BASE + memsz, g_title_gp);
    g_title_loaded = 1;
    free(d);
    fprintf(stderr,
            "title PRX 0x%08X..0x%08X (one segment, %u bytes .bss), gp 0x%08X "
            "(EBOOT 0x%08X), %d libehsys exports, %d imports bound\n",
            vaddr, vaddr + memsz, memsz - filesz, g_title_gp, g_eboot_gp,
            g_nexports, 197);
    return 0;
}

int psp_title_load_uid(const char *path, uint32_t *uid) {
    if (!g_title_loaded) return 0;
    const char *slash = strrchr(path, '/');
    if (strcmp(path, TITLE_LBN_PATH) != 0 &&
        (!slash || strcmp(slash + 1, "libtitle.prx") != 0))
        return 0;
    *uid = TITLE_UID;
    return 1;
}

/* Called from the single ModuleMgr handler in font_prx.c. The module_start
 * receives the same argc/argp the EBOOT passed to sceKernelStartModule. */
int psp_title_start(uint32_t uid, uint32_t status_ptr) {
    if (uid != TITLE_UID || !g_title_loaded) return 0;
    psp_cpu.r[PSP_REG_A0] = psp_arg(1);
    psp_cpu.r[PSP_REG_A1] = psp_arg(2);
    psp_trace_watch(TITLE_BASE, title_entered);
    psp_call_from_host(TITLE_BASE);
    psp_trace_watch_label(TITLE_BASE + 0x34u, title_callback_entered);
    if (status_ptr) psp_write32(status_ptr, 0);
    psp_ret(0);
    return 1;
}
