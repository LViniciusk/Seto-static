#ifndef _WIN32

#include "launcher_core.h"
#include "launcher_font8x16.h"

#include <SDL2/SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define WIN_W 680
#define WIN_H 600

typedef struct OptionItem {
    const char *label;
    const char *value;
} OptionItem;

typedef struct CycleWidget {
    const char *title;
    SDL_Rect rect;
    const OptionItem *items;
    int count;
    int index;
    char *target;
    size_t target_cap;
} CycleWidget;

typedef struct TextField {
    const char *title;
    SDL_Rect rect;
    char *buf;
    size_t cap;
} TextField;

static const OptionItem k_scale_opts[] = {
    {"1x", "1"}, {"2x", "2"}, {"3x", "3"}, {"4x", "4"},
    {"5x", "5"}, {"6x", "6"}, {"7x", "7"}, {"8x", "8"}, {"Max", "max"}
};
static const OptionItem k_rscale_opts[] = {
    {"Auto", "auto"}, {"1x", "1"}, {"2x", "2"}, {"3x", "3"},
    {"4x", "4"}, {"5x", "5"}, {"6x", "6"}, {"7x", "7"}, {"8x", "8"}
};
static const OptionItem k_msaa_opts[] = {
    {"Off", "0"}, {"2x", "2"}, {"4x", "4"}, {"8x", "8"}
};
static const OptionItem k_aniso_opts[] = {
    {"Off", "0"}, {"2x", "2"}, {"4x", "4"}, {"8x", "8"}, {"16x", "16"}
};
static const OptionItem k_filter_opts[] = {
    {"Nearest", "0"}, {"Linear", "1"}, {"Lanczos", "2"}, {"Area", "3"}
};
static const OptionItem k_post_opts[] = {
    {"Off", "0"}, {"Sharpen", "1"}, {"Subtle", "2"}
};
static const OptionItem k_lang_opts[] = {
    {"English", "en"}, {"PT-BR", "pt-br"}
};

static int find_opt_index(const OptionItem *items, int count, const char *val) {
    for (int i = 0; i < count; i++) {
        if (strcmp(items[i].value, val) == 0) return i;
    }
    return 0;
}

static void set_color(SDL_Renderer *ren, Uint8 r, Uint8 g, Uint8 b, Uint8 a) {
    SDL_SetRenderDrawColor(ren, r, g, b, a);
}

static void fill_rect(SDL_Renderer *ren, SDL_Rect rc, Uint8 r, Uint8 g, Uint8 b) {
    set_color(ren, r, g, b, 255);
    SDL_RenderFillRect(ren, &rc);
}

static void draw_rect(SDL_Renderer *ren, SDL_Rect rc, Uint8 r, Uint8 g, Uint8 b) {
    set_color(ren, r, g, b, 255);
    SDL_RenderDrawRect(ren, &rc);
}

static void draw_text_scaled(SDL_Renderer *ren, int x, int y, const char *text,
                             int scale, Uint8 r, Uint8 g, Uint8 b) {
    if (!text) return;
    set_color(ren, r, g, b, 255);
    int cx = x;
    for (const unsigned char *p = (const unsigned char *)text; *p; p++) {
        unsigned char c = *p;
        if (c < 32 || c > 126) c = '?';
        const unsigned char *glyph = k_launcher_font6x8[c - 32];
        for (int row = 0; row < 8; row++) {
            unsigned char bits = glyph[row];
            for (int col = 0; col < 6; col++) {
                if (bits & (0x20 >> col)) {
                    SDL_Rect px = {cx + col * scale, y + row * scale, scale, scale};
                    SDL_RenderFillRect(ren, &px);
                }
            }
        }
        cx += 6 * scale;
    }
}

static void draw_text_clipped(SDL_Renderer *ren, SDL_Rect box, const char *text,
                              int scale, Uint8 r, Uint8 g, Uint8 b, int tail_mode) {
    if (!text) return;
    int adv = 6 * scale;
    int max_chars = (box.w - 16) / adv;
    if (max_chars <= 3) return;
    size_t len = strlen(text);
    char tmp[LAUNCHER_PATH_MAX];
    if ((int)len <= max_chars) {
        snprintf(tmp, sizeof(tmp), "%s", text);
    } else if (tail_mode) {
        size_t keep = (size_t)(max_chars - 3);
        snprintf(tmp, sizeof(tmp), "...%s", text + len - keep);
    } else {
        size_t keep = (size_t)(max_chars - 3);
        snprintf(tmp, sizeof(tmp), "%.*s...", (int)keep, text);
    }
    int ty = box.y + (box.h - 8 * scale) / 2;
    draw_text_scaled(ren, box.x + 8, ty, tmp, scale, r, g, b);
}

static int point_in(int px, int py, SDL_Rect r) {
    return px >= r.x && px < r.x + r.w && py >= r.y && py < r.y + r.h;
}

static int run_file_dialog(const char *cmd, char *out, size_t cap) {
    FILE *fp = popen(cmd, "r");
    if (!fp) return 0;
    char buf[LAUNCHER_PATH_MAX];
    int got = 0;
    if (fgets(buf, sizeof(buf), fp)) {
        size_t n = strlen(buf);
        while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r')) {
            buf[--n] = '\0';
        }
        if (n > 0) {
            snprintf(out, cap, "%s", buf);
            got = 1;
        }
    }
    int rc = pclose(fp);
    return got && rc == 0;
}

static int browse_iso_linux(char *out, size_t cap) {
    if (run_file_dialog("zenity --file-selection --title=\"Select TF1.iso\" --file-filter=\"ISO images | *.iso *.ISO\" 2>/dev/null", out, cap))
        return 1;
    if (run_file_dialog("kdialog --getopenfilename . \"*.iso *.ISO\" --title \"Select TF1.iso\" 2>/dev/null", out, cap))
        return 1;
    return 0;
}

static int browse_folder_linux(char *out, size_t cap) {
    if (run_file_dialog("zenity --file-selection --directory --title=\"Select HD Textures Folder\" 2>/dev/null", out, cap))
        return 1;
    if (run_file_dialog("kdialog --getexistingdirectory . --title \"Select HD Textures Folder\" 2>/dev/null", out, cap))
        return 1;
    return 0;
}

int main(int argc, char **argv) {
    LauncherLayout layout;
    LauncherConfig cfg;
    launcher_detect_layout(&layout, NULL);
    launcher_load_config(&layout, &cfg);

    int cli_rc = 0;
    if (launcher_handle_cli(argc, argv, &layout, &cfg, &cli_rc)) {
        return cli_rc;
    }

    if (SDL_Init(SDL_INIT_VIDEO) != 0) {
        fprintf(stderr, "SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }

    SDL_Window *win = SDL_CreateWindow(
        "Yu-Gi-Oh! GX Tag Force - Launcher",
        SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
        WIN_W, WIN_H, SDL_WINDOW_SHOWN);
    if (!win) {
        fprintf(stderr, "SDL_CreateWindow failed: %s\n", SDL_GetError());
        SDL_Quit();
        return 1;
    }

    SDL_Renderer *ren = SDL_CreateRenderer(
        win, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
    if (!ren) {
        ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_SOFTWARE);
    }
    if (!ren) {
        SDL_DestroyWindow(win);
        SDL_Quit();
        return 1;
    }

    CycleWidget cycles[7] = {
        {"Window Scale",  {24, 96,  200, 32}, k_scale_opts,  9, 0, cfg.scale,        sizeof(cfg.scale)},
        {"Render Scale",  {240, 96, 200, 32}, k_rscale_opts, 9, 0, cfg.render_scale, sizeof(cfg.render_scale)},
        {"MSAA",          {456, 96, 200, 32}, k_msaa_opts,   4, 0, cfg.msaa,         sizeof(cfg.msaa)},
        {"Anisotropy",    {24, 158, 200, 32}, k_aniso_opts,  5, 0, cfg.anisotropy,   sizeof(cfg.anisotropy)},
        {"Upscale Filter",{240, 158, 200, 32}, k_filter_opts, 4, 0, cfg.filter,       sizeof(cfg.filter)},
        {"Post Filter",   {456, 158, 200, 32}, k_post_opts,   3, 0, cfg.post_filter,  sizeof(cfg.post_filter)},
        {"Language",      {24, 220, 200, 32}, k_lang_opts,   2, 0, cfg.lang,         sizeof(cfg.lang)},
    };
    for (int i = 0; i < 7; i++) {
        cycles[i].index = find_opt_index(cycles[i].items, cycles[i].count, cycles[i].target);
        snprintf(cycles[i].target, cycles[i].target_cap, "%s",
                 cycles[i].items[cycles[i].index].value);
    }

    SDL_Rect rc_jp_voice  = {240, 224, 200, 28};
    TextField fields[4] = {
        {"TF1.iso",     {24, 286, 536, 32}, cfg.iso,        sizeof(cfg.iso)},
        {"HD Textures", {24, 348, 456, 32}, cfg.hd_tex_dir, sizeof(cfg.hd_tex_dir)},
        {"Server",      {24, 410, 308, 32}, cfg.server,     sizeof(cfg.server)},
        {"Nickname",    {348, 410, 308, 32}, cfg.nickname,   sizeof(cfg.nickname)},
    };
    SDL_Rect rc_iso_browse = {568, 286, 88, 32};
    SDL_Rect rc_hd_browse  = {488, 348, 84, 32};
    SDL_Rect rc_hd_clear   = {580, 348, 76, 32};
    SDL_Rect rc_play_btn   = {476, 532, 180, 44};
    SDL_Rect rc_save_btn   = {348, 532, 116, 44};

    int focused_field = -1;
    char status_msg[512] = "";
    int status_ok = launcher_validate(&layout, &cfg, status_msg, sizeof(status_msg));
    if (status_ok) {
        snprintf(status_msg, sizeof(status_msg), "Ready to launch.");
    }

    SDL_StartTextInput();
    int running = 1;
    int launched = 0;

    while (running) {
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            if (ev.type == SDL_QUIT) {
                running = 0;
            } else if (ev.type == SDL_MOUSEBUTTONDOWN && ev.button.button == SDL_BUTTON_LEFT) {
                int mx = ev.button.x;
                int my = ev.button.y;
                focused_field = -1;

                for (int i = 0; i < 7; i++) {
                    if (point_in(mx, my, cycles[i].rect)) {
                        cycles[i].index = (cycles[i].index + 1) % cycles[i].count;
                        snprintf(cycles[i].target, cycles[i].target_cap, "%s",
                                 cycles[i].items[cycles[i].index].value);
                    }
                }
                if (point_in(mx, my, rc_jp_voice)) {
                    cfg.jp_voice = !cfg.jp_voice;
                }
                for (int i = 0; i < 4; i++) {
                    if (point_in(mx, my, fields[i].rect)) {
                        focused_field = i;
                    }
                }
                if (point_in(mx, my, rc_iso_browse)) {
                    char picked[LAUNCHER_PATH_MAX];
                    if (browse_iso_linux(picked, sizeof(picked))) {
                        snprintf(cfg.iso, sizeof(cfg.iso), "%s", picked);
                        status_ok = launcher_validate(&layout, &cfg, status_msg, sizeof(status_msg));
                        if (status_ok) snprintf(status_msg, sizeof(status_msg), "Ready to launch.");
                    }
                } else if (point_in(mx, my, rc_hd_browse)) {
                    char picked[LAUNCHER_PATH_MAX];
                    if (browse_folder_linux(picked, sizeof(picked))) {
                        snprintf(cfg.hd_tex_dir, sizeof(cfg.hd_tex_dir), "%s", picked);
                    }
                } else if (point_in(mx, my, rc_hd_clear)) {
                    cfg.hd_tex_dir[0] = '\0';
                } else if (point_in(mx, my, rc_save_btn)) {
                    if (launcher_save_config(&layout, &cfg) == 0) {
                        status_ok = launcher_validate(&layout, &cfg, status_msg, sizeof(status_msg));
                        if (status_ok) snprintf(status_msg, sizeof(status_msg), "Settings saved.");
                    } else {
                        status_ok = 0;
                        snprintf(status_msg, sizeof(status_msg), "Failed saving launcher.ini.");
                    }
                } else if (point_in(mx, my, rc_play_btn)) {
                    launcher_save_config(&layout, &cfg);
                    char err[512];
                    if (launcher_launch_game(&layout, &cfg, err, sizeof(err)) == 0) {
                        launched = 1;
                        running = 0;
                    } else {
                        status_ok = 0;
                        snprintf(status_msg, sizeof(status_msg), "%s", err);
                    }
                }
            } else if (ev.type == SDL_TEXTINPUT && focused_field >= 0) {
                TextField *tf = &fields[focused_field];
                size_t cur = strlen(tf->buf);
                size_t add = strlen(ev.text.text);
                if (cur + add < tf->cap) {
                    memcpy(tf->buf + cur, ev.text.text, add + 1);
                    if (focused_field == 0) {
                        status_ok = launcher_validate(&layout, &cfg, status_msg, sizeof(status_msg));
                        if (status_ok) snprintf(status_msg, sizeof(status_msg), "Ready to launch.");
                    }
                }
            } else if (ev.type == SDL_KEYDOWN) {
                SDL_Keycode sym = ev.key.keysym.sym;
                SDL_Keymod mod = SDL_GetModState();
                if (sym == SDLK_ESCAPE) {
                    running = 0;
                } else if (sym == SDLK_RETURN && focused_field < 0) {
                    launcher_save_config(&layout, &cfg);
                    char err[512];
                    if (launcher_launch_game(&layout, &cfg, err, sizeof(err)) == 0) {
                        launched = 1;
                        running = 0;
                    } else {
                        status_ok = 0;
                        snprintf(status_msg, sizeof(status_msg), "%s", err);
                    }
                } else if (focused_field >= 0 && sym == SDLK_BACKSPACE) {
                    TextField *tf = &fields[focused_field];
                    size_t cur = strlen(tf->buf);
                    if (cur > 0) tf->buf[cur - 1] = '\0';
                    if (focused_field == 0) {
                        status_ok = launcher_validate(&layout, &cfg, status_msg, sizeof(status_msg));
                        if (status_ok) snprintf(status_msg, sizeof(status_msg), "Ready to launch.");
                    }
                } else if (focused_field >= 0 && (mod & KMOD_CTRL) && sym == SDLK_v) {
                    char *clip = SDL_GetClipboardText();
                    if (clip) {
                        TextField *tf = &fields[focused_field];
                        size_t cur = strlen(tf->buf);
                        size_t add = strlen(clip);
                        if (cur + add < tf->cap) {
                            memcpy(tf->buf + cur, clip, add + 1);
                        }
                        SDL_free(clip);
                    }
                }
            }
        }

        int mx = 0, my = 0;
        SDL_GetMouseState(&mx, &my);

        fill_rect(ren, (SDL_Rect){0, 0, WIN_W, WIN_H}, 18, 22, 30);
        fill_rect(ren, (SDL_Rect){0, 0, WIN_W, 60}, 26, 32, 44);
        draw_text_scaled(ren, 24, 14, "YU-GI-OH! GX TAG FORCE", 2, 235, 240, 248);
        draw_text_scaled(ren, 24, 36, "Native Launcher (Click options to cycle)", 1, 155, 168, 190);

        SDL_Rect badge = {540, 16, 116, 26};
        fill_rect(ren, badge, layout.is_portable ? 26 : 45, layout.is_portable ? 92 : 70, layout.is_portable ? 68 : 115);
        draw_rect(ren, badge, layout.is_portable ? 55 : 95, layout.is_portable ? 175 : 140, layout.is_portable ? 120 : 210);
        draw_text_clipped(ren, badge, layout.is_portable ? "PORTABLE" : "DEV BUILD", 1, 240, 248, 255, 0);

        for (int i = 0; i < 7; i++) {
            draw_text_scaled(ren, cycles[i].rect.x, cycles[i].rect.y - 16,
                             cycles[i].title, 1, 165, 178, 200);
            int hov = point_in(mx, my, cycles[i].rect);
            fill_rect(ren, cycles[i].rect, hov ? 44 : 32, hov ? 52 : 39, hov ? 68 : 52);
            draw_rect(ren, cycles[i].rect, 72, 86, 112);
            draw_text_clipped(ren, cycles[i].rect,
                              cycles[i].items[cycles[i].index].label, 2, 230, 236, 245, 0);
        }

        draw_text_scaled(ren, rc_jp_voice.x, rc_jp_voice.y - 20, "Audio", 1, 165, 178, 200);
        SDL_Rect chk_box = {rc_jp_voice.x, rc_jp_voice.y + 4, 20, 20};
        fill_rect(ren, chk_box, cfg.jp_voice ? 45 : 32, cfg.jp_voice ? 135 : 39, cfg.jp_voice ? 210 : 52);
        draw_rect(ren, chk_box, 90, 110, 145);
        if (cfg.jp_voice) {
            draw_text_scaled(ren, chk_box.x + 4, chk_box.y + 2, "X", 2, 255, 255, 255);
        }
        draw_text_scaled(ren, chk_box.x + 28, chk_box.y + 6, "Japanese Voices", 1, 225, 232, 244);

        for (int i = 0; i < 4; i++) {
            draw_text_scaled(ren, fields[i].rect.x, fields[i].rect.y - 16,
                             fields[i].title, 1, 165, 178, 200);
            fill_rect(ren, fields[i].rect, 24, 29, 38);
            if (focused_field == i) {
                draw_rect(ren, fields[i].rect, 75, 150, 240);
            } else {
                draw_rect(ren, fields[i].rect, 66, 78, 102);
            }
            const char *txt = fields[i].buf[0] ? fields[i].buf : "(empty)";
            Uint8 tr = fields[i].buf[0] ? 230 : 105;
            Uint8 tg = fields[i].buf[0] ? 236 : 115;
            Uint8 tb = fields[i].buf[0] ? 244 : 132;
            draw_text_clipped(ren, fields[i].rect, txt, 1, tr, tg, tb, i < 2 ? 1 : 0);
        }

        SDL_Rect btns[3] = {rc_iso_browse, rc_hd_browse, rc_hd_clear};
        const char *btn_lbl[3] = {"Browse", "Browse", "Clear"};
        for (int i = 0; i < 3; i++) {
            int hov = point_in(mx, my, btns[i]);
            fill_rect(ren, btns[i], hov ? 54 : 40, hov ? 64 : 48, hov ? 82 : 64);
            draw_rect(ren, btns[i], 85, 100, 128);
            draw_text_clipped(ren, btns[i], btn_lbl[i], 1, 232, 238, 248, 0);
        }

        SDL_Rect status_box = {24, 464, 632, 52};
        fill_rect(ren, status_box, status_ok ? 20 : 48, status_ok ? 40 : 24, status_ok ? 30 : 28);
        draw_rect(ren, status_box, status_ok ? 52 : 165, status_ok ? 130 : 65, status_ok ? 84 : 72);
        draw_text_clipped(ren, status_box, status_msg, 1,
                          status_ok ? 140 : 245, status_ok ? 230 : 165, status_ok ? 175 : 165, 0);

        int hov_save = point_in(mx, my, rc_save_btn);
        fill_rect(ren, rc_save_btn, hov_save ? 52 : 38, hov_save ? 62 : 46, hov_save ? 80 : 62);
        draw_rect(ren, rc_save_btn, 88, 104, 134);
        draw_text_scaled(ren, rc_save_btn.x + 34, rc_save_btn.y + 14, "SAVE", 2, 230, 236, 245);

        int hov_play = point_in(mx, my, rc_play_btn);
        fill_rect(ren, rc_play_btn, hov_play ? 54 : 38, hov_play ? 146 : 124, hov_play ? 235 : 206);
        draw_rect(ren, rc_play_btn, 100, 185, 255);
        draw_text_scaled(ren, rc_play_btn.x + 62, rc_play_btn.y + 14, "PLAY", 2, 255, 255, 255);

        SDL_RenderPresent(ren);
    }

    SDL_StopTextInput();
    SDL_DestroyRenderer(ren);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return launched ? 0 : 0;
}

#endif /* !_WIN32 */
