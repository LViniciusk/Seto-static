#include "launcher_core.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <sys/stat.h>
#define PATH_SEP '\\'
#define EXE_SUFFIX ".exe"
#else
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#define PATH_SEP '/'
#define EXE_SUFFIX ""
#endif

static const char *const k_required_prxs[14] = {
    "font-reloc.elf",
    "title-reloc.elf",
    "story-reloc.elf",
    "field-reloc.elf",
    "deck-reloc.elf",
    "decktut-reloc.elf",
    "duel-mgr-reloc.elf",
    "duel-eng-reloc.elf",
    "duel-draw-reloc.elf",
    "duel-swap-reloc.elf",
    "duel-tut-reloc.elf",
    "duel-rec-reloc.elf",
    "charalist-reloc.elf",
    "shop-reloc.elf"
};

static void copy_str(char *dst, size_t cap, const char *src) {
    if (!dst || cap == 0) return;
    if (!src) { dst[0] = '\0'; return; }
    size_t len = strlen(src);
    if (len >= cap) len = cap - 1;
    memcpy(dst, src, len);
    dst[len] = '\0';
}

static void join_path2(char *out, size_t cap, const char *a, const char *b) {
    if (!out || cap == 0) return;
    if (!a || !a[0]) { copy_str(out, cap, b); return; }
    if (!b || !b[0]) { copy_str(out, cap, a); return; }
    size_t alen = strlen(a);
    int has_sep = (a[alen - 1] == '/' || a[alen - 1] == '\\');
    if (has_sep) {
        snprintf(out, cap, "%s%s", a, b);
    } else {
        snprintf(out, cap, "%s/%s", a, b);
    }
}

static int ascii_ieq(const char *a, const char *b) {
    if (!a || !b) return 0;
    while (*a && *b) {
        if (tolower((unsigned char)*a) != tolower((unsigned char)*b)) return 0;
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

static int path_is_rooted(const char *p) {
    if (!p || !p[0]) return 0;
    if (p[0] == '/' || p[0] == '\\') return 1;
    if (isalpha((unsigned char)p[0]) && p[1] == ':') return 1;
    return 0;
}

static int file_exists(const char *p) {
    if (!p || !p[0]) return 0;
#ifdef _WIN32
    struct _stat64 st;
    if (_stat64(p, &st) != 0) return 0;
    return (st.st_mode & _S_IFDIR) == 0 && st.st_size > 0;
#else
    struct stat st;
    if (stat(p, &st) != 0) return 0;
    return !S_ISDIR(st.st_mode) && st.st_size > 0;
#endif
}

static int file_exists_any_size(const char *p) {
    if (!p || !p[0]) return 0;
#ifdef _WIN32
    struct _stat64 st;
    if (_stat64(p, &st) != 0) return 0;
    return (st.st_mode & _S_IFDIR) == 0;
#else
    struct stat st;
    if (stat(p, &st) != 0) return 0;
    return !S_ISDIR(st.st_mode);
#endif
}

static int dir_exists(const char *p) {
    if (!p || !p[0]) return 0;
#ifdef _WIN32
    struct _stat64 st;
    if (_stat64(p, &st) != 0) return 0;
    return (st.st_mode & _S_IFDIR) != 0;
#else
    struct stat st;
    if (stat(p, &st) != 0) return 0;
    return S_ISDIR(st.st_mode);
#endif
}

static void trim_ws(char *s) {
    if (!s) return;
    size_t len = strlen(s);
    while (len > 0 && (s[len - 1] == ' ' || s[len - 1] == '\t' ||
                       s[len - 1] == '\r' || s[len - 1] == '\n')) {
        s[--len] = '\0';
    }
    size_t start = 0;
    while (s[start] == ' ' || s[start] == '\t' || s[start] == '\r' || s[start] == '\n') {
        start++;
    }
    if (start > 0) memmove(s, s + start, len - start + 1);
}

static void parent_dir(const char *p, char *out, size_t cap) {
    copy_str(out, cap, p);
    size_t len = strlen(out);
    while (len > 1 && (out[len - 1] == '/' || out[len - 1] == '\\')) {
        out[--len] = '\0';
    }
    char *s1 = strrchr(out, '/');
    char *s2 = strrchr(out, '\\');
    char *sep = (s1 && s2) ? (s1 > s2 ? s1 : s2) : (s1 ? s1 : s2);
    if (!sep) {
        copy_str(out, cap, ".");
        return;
    }
    if (sep == out) {
        out[1] = '\0';
        return;
    }
    if (sep == out + 2 && isalpha((unsigned char)out[0]) && out[1] == ':') {
        out[3] = '\0';
        return;
    }
    *sep = '\0';
}

static int get_self_exe_dir(char *out, size_t cap) {
#ifdef _WIN32
    char buf[LAUNCHER_PATH_MAX];
    DWORD n = GetModuleFileNameA(NULL, buf, (DWORD)sizeof(buf));
    if (n == 0 || n >= sizeof(buf)) return -1;
    parent_dir(buf, out, cap);
    return 0;
#else
    char buf[LAUNCHER_PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
    if (n <= 0) return -1;
    buf[n] = '\0';
    parent_dir(buf, out, cap);
    return 0;
#endif
}

void launcher_resolve_path(const LauncherLayout *layout, const char *path, char *out, size_t cap) {
    if (!out || cap == 0) return;
    if (!path || !path[0]) {
        out[0] = '\0';
        return;
    }
    if (path_is_rooted(path) || !layout || !layout->base_dir[0]) {
        copy_str(out, cap, path);
        return;
    }
    join_path2(out, cap, layout->base_dir, path);
}

int launcher_detect_layout(LauncherLayout *out, const char *exe_dir_override) {
    if (!out) return -1;
    memset(out, 0, sizeof(*out));

    if (exe_dir_override && exe_dir_override[0]) {
        copy_str(out->exe_dir, sizeof(out->exe_dir), exe_dir_override);
    } else if (get_self_exe_dir(out->exe_dir, sizeof(out->exe_dir)) != 0) {
        copy_str(out->exe_dir, sizeof(out->exe_dir), ".");
    }

    char probe[LAUNCHER_PATH_MAX];
    join_path2(probe, sizeof(probe), out->exe_dir, "data/reloc/elf/eboot-reloc.elf");
    if (file_exists_any_size(probe)) {
        out->is_portable = 1;
        copy_str(out->base_dir, sizeof(out->base_dir), out->exe_dir);
        join_path2(out->ini_path, sizeof(out->ini_path), out->base_dir, "launcher.ini");

        char bin_engine[LAUNCHER_PATH_MAX];
        join_path2(bin_engine, sizeof(bin_engine), out->exe_dir, "bin/Seto-static" EXE_SUFFIX);
        if (file_exists_any_size(bin_engine)) {
            copy_str(out->engine_exe, sizeof(out->engine_exe), bin_engine);
        } else {
            join_path2(out->engine_exe, sizeof(out->engine_exe), out->exe_dir, "Seto-static" EXE_SUFFIX);
        }

        join_path2(out->elf_dir, sizeof(out->elf_dir), out->base_dir, "data/reloc/elf");
        join_path2(out->flash0_dir, sizeof(out->flash0_dir), out->base_dir, "data/flash0");
        join_path2(out->gx_data_dir, sizeof(out->gx_data_dir), out->base_dir, "data/gx_data");
        join_path2(out->lang_root, sizeof(out->lang_root), out->base_dir, "data/lang");
        copy_str(out->io_root, sizeof(out->io_root), out->base_dir);

        char lib_cand[LAUNCHER_PATH_MAX];
        join_path2(lib_cand, sizeof(lib_cand), out->exe_dir, "lib");
        if (dir_exists(lib_cand)) {
            copy_str(out->lib_dir, sizeof(out->lib_dir), lib_cand);
        }
        return 0;
    }

    /* Repo mode: walk up 0..3 parent levels looking for build/reloc/elf/eboot-reloc.elf
     * first, then CMakeLists.txt. */
    char cur[LAUNCHER_PATH_MAX];
    char found_repo[LAUNCHER_PATH_MAX] = "";
    char found_cmake[LAUNCHER_PATH_MAX] = "";
    copy_str(cur, sizeof(cur), out->exe_dir);
    for (int depth = 0; depth <= 3; depth++) {
        char reloc_probe[LAUNCHER_PATH_MAX];
        char cmake_probe[LAUNCHER_PATH_MAX];
        join_path2(reloc_probe, sizeof(reloc_probe), cur, "build/reloc/elf/eboot-reloc.elf");
        join_path2(cmake_probe, sizeof(cmake_probe), cur, "CMakeLists.txt");
        if (!found_repo[0] && file_exists_any_size(reloc_probe)) {
            copy_str(found_repo, sizeof(found_repo), cur);
        }
        if (!found_cmake[0] && file_exists_any_size(cmake_probe)) {
            copy_str(found_cmake, sizeof(found_cmake), cur);
        }
        char next[LAUNCHER_PATH_MAX];
        parent_dir(cur, next, sizeof(next));
        if (strcmp(next, cur) == 0) break;
        copy_str(cur, sizeof(cur), next);
    }

    if (found_repo[0]) {
        copy_str(out->base_dir, sizeof(out->base_dir), found_repo);
    } else if (found_cmake[0]) {
        copy_str(out->base_dir, sizeof(out->base_dir), found_cmake);
    } else {
        /* Also check current working directory in case exe is outside repo. */
#ifdef _WIN32
        char cwd[LAUNCHER_PATH_MAX] = ".";
        GetCurrentDirectoryA((DWORD)sizeof(cwd), cwd);
#else
        char cwd[LAUNCHER_PATH_MAX] = ".";
        if (!getcwd(cwd, sizeof(cwd))) copy_str(cwd, sizeof(cwd), ".");
#endif
        char cwd_cmake[LAUNCHER_PATH_MAX];
        join_path2(cwd_cmake, sizeof(cwd_cmake), cwd, "CMakeLists.txt");
        if (file_exists_any_size(cwd_cmake)) {
            copy_str(out->base_dir, sizeof(out->base_dir), cwd);
        } else {
            copy_str(out->base_dir, sizeof(out->base_dir), out->exe_dir);
        }
    }

    out->is_portable = 0;
    join_path2(out->ini_path, sizeof(out->ini_path), out->base_dir, "launcher.ini");

    char sibling_engine[LAUNCHER_PATH_MAX];
    join_path2(sibling_engine, sizeof(sibling_engine), out->exe_dir, "Seto-static" EXE_SUFFIX);
    if (file_exists_any_size(sibling_engine)) {
        copy_str(out->engine_exe, sizeof(out->engine_exe), sibling_engine);
    } else {
        join_path2(out->engine_exe, sizeof(out->engine_exe), out->base_dir, "build/out/Seto-static" EXE_SUFFIX);
    }

    join_path2(out->elf_dir, sizeof(out->elf_dir), out->base_dir, "build/reloc/elf");
    join_path2(out->flash0_dir, sizeof(out->flash0_dir), out->base_dir, "build/flash0");
    join_path2(out->gx_data_dir, sizeof(out->gx_data_dir), out->base_dir, "build/gx_data");
    join_path2(out->lang_root, sizeof(out->lang_root), out->base_dir, "build/lang");
    join_path2(out->io_root, sizeof(out->io_root), out->base_dir, "build");
    return 0;
}

static void autodetect_paths(const LauncherLayout *layout, LauncherConfig *cfg) {
    if (!layout || !cfg) return;

    if (cfg->iso[0]) {
        char resolved[LAUNCHER_PATH_MAX];
        launcher_resolve_path(layout, cfg->iso, resolved, sizeof(resolved));
        if (!file_exists_any_size(resolved)) {
            cfg->iso[0] = '\0';
        }
    }
    if (!cfg->iso[0]) {
        const char *cands[2];
        if (layout->is_portable) {
            cands[0] = "data/TF1.iso";
            cands[1] = "TF1.iso";
        } else {
            cands[0] = "tagforce iso/TF1.iso";
            cands[1] = "TF1.iso";
        }
        for (int i = 0; i < 2; i++) {
            char full[LAUNCHER_PATH_MAX];
            launcher_resolve_path(layout, cands[i], full, sizeof(full));
            if (file_exists_any_size(full)) {
                copy_str(cfg->iso, sizeof(cfg->iso), cands[i]);
                break;
            }
        }
    }

    if (cfg->hd_tex_dir[0]) {
        char resolved[LAUNCHER_PATH_MAX];
        launcher_resolve_path(layout, cfg->hd_tex_dir, resolved, sizeof(resolved));
        if (!dir_exists(resolved)) {
            /* Keep non-default custom path untouched? Wait: if it was a repo pack that
             * does not exist in portable mode, clear and let portable pack autodetect. */
            if (layout->is_portable) cfg->hd_tex_dir[0] = '\0';
        }
    }
    if (!cfg->hd_tex_dir[0]) {
        if (layout->is_portable) {
            char ini[LAUNCHER_PATH_MAX];
            join_path2(ini, sizeof(ini), layout->base_dir, "data/hd_textures/textures.ini");
            if (file_exists_any_size(ini)) {
                copy_str(cfg->hd_tex_dir, sizeof(cfg->hd_tex_dir), "data/hd_textures");
            }
        } else {
            const char *packs[2] = {"build/texturepack-tcg", "build/texturepack-tf1-tf3"};
            for (int i = 0; i < 2; i++) {
                char rel_ini[LAUNCHER_PATH_MAX];
                char full_ini[LAUNCHER_PATH_MAX];
                join_path2(rel_ini, sizeof(rel_ini), packs[i], "textures.ini");
                launcher_resolve_path(layout, rel_ini, full_ini, sizeof(full_ini));
                if (file_exists_any_size(full_ini)) {
                    copy_str(cfg->hd_tex_dir, sizeof(cfg->hd_tex_dir), packs[i]);
                    break;
                }
            }
        }
    }
}

void launcher_config_defaults(LauncherConfig *cfg, const LauncherLayout *layout) {
    if (!cfg) return;
    memset(cfg, 0, sizeof(*cfg));
    copy_str(cfg->scale, sizeof(cfg->scale), "2");
    copy_str(cfg->render_scale, sizeof(cfg->render_scale), "auto");
    copy_str(cfg->msaa, sizeof(cfg->msaa), "0");
    copy_str(cfg->anisotropy, sizeof(cfg->anisotropy), "0");
    copy_str(cfg->filter, sizeof(cfg->filter), "0");
    copy_str(cfg->post_filter, sizeof(cfg->post_filter), "0");
    copy_str(cfg->present, sizeof(cfg->present), "ged");
    copy_str(cfg->lang, sizeof(cfg->lang), "en");
    cfg->jp_voice = 0;

    if (layout && layout->is_portable) {
        copy_str(cfg->eboot, sizeof(cfg->eboot), "data/reloc/elf/eboot-reloc.elf");
        copy_str(cfg->flash0, sizeof(cfg->flash0), "data/flash0");
    } else {
        copy_str(cfg->eboot, sizeof(cfg->eboot), "build/reloc/elf/eboot-reloc.elf");
        copy_str(cfg->flash0, sizeof(cfg->flash0), "build/flash0");
    }

    if (layout) autodetect_paths(layout, cfg);
}

static int is_known_key(const char *k) {
    static const char *const keys[] = {
        "scale", "render_scale", "msaa", "anisotropy", "filter", "post_filter",
        "present", "lang", "jp_voice", "iso", "eboot", "flash0",
        "hd_tex_dir", "server", "nickname"
    };
    for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
        if (strcmp(k, keys[i]) == 0) return 1;
    }
    return 0;
}

static void set_extra_kv(LauncherConfig *cfg, const char *k, const char *v) {
    for (int i = 0; i < cfg->extra_count; i++) {
        if (strcmp(cfg->extras[i].key, k) == 0) {
            copy_str(cfg->extras[i].val, sizeof(cfg->extras[i].val), v);
            return;
        }
    }
    if (cfg->extra_count < LAUNCHER_MAX_EXTRAS) {
        copy_str(cfg->extras[cfg->extra_count].key, sizeof(cfg->extras[0].key), k);
        copy_str(cfg->extras[cfg->extra_count].val, sizeof(cfg->extras[0].val), v);
        cfg->extra_count++;
    }
}

int launcher_load_config(const LauncherLayout *layout, LauncherConfig *cfg) {
    if (!layout || !cfg) return -1;
    launcher_config_defaults(cfg, layout);

    FILE *f = fopen(layout->ini_path, "rb");
    if (!f) {
        autodetect_paths(layout, cfg);
        return 0;
    }

    char line[2048];
    int first_line = 1;
    while (fgets(line, sizeof(line), f)) {
        if (first_line) {
            first_line = 0;
            if ((unsigned char)line[0] == 0xEF &&
                (unsigned char)line[1] == 0xBB &&
                (unsigned char)line[2] == 0xBF) {
                memmove(line, line + 3, strlen(line + 3) + 1);
            }
        }
        trim_ws(line);
        if (!line[0] || line[0] == '#') continue;
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        char *k = line;
        char *v = eq + 1;
        trim_ws(k);
        trim_ws(v);
        if (!k[0]) continue;

        if (strcmp(k, "scale") == 0) copy_str(cfg->scale, sizeof(cfg->scale), v);
        else if (strcmp(k, "render_scale") == 0) copy_str(cfg->render_scale, sizeof(cfg->render_scale), v);
        else if (strcmp(k, "msaa") == 0) copy_str(cfg->msaa, sizeof(cfg->msaa), v);
        else if (strcmp(k, "anisotropy") == 0) copy_str(cfg->anisotropy, sizeof(cfg->anisotropy), v);
        else if (strcmp(k, "filter") == 0) copy_str(cfg->filter, sizeof(cfg->filter), v);
        else if (strcmp(k, "post_filter") == 0) copy_str(cfg->post_filter, sizeof(cfg->post_filter), v);
        else if (strcmp(k, "present") == 0) copy_str(cfg->present, sizeof(cfg->present), v);
        else if (strcmp(k, "lang") == 0) copy_str(cfg->lang, sizeof(cfg->lang), v);
        else if (strcmp(k, "jp_voice") == 0) cfg->jp_voice = (strcmp(v, "1") == 0 || ascii_ieq(v, "true")) ? 1 : 0;
        else if (strcmp(k, "iso") == 0) copy_str(cfg->iso, sizeof(cfg->iso), v);
        else if (strcmp(k, "eboot") == 0) copy_str(cfg->eboot, sizeof(cfg->eboot), v);
        else if (strcmp(k, "flash0") == 0) copy_str(cfg->flash0, sizeof(cfg->flash0), v);
        else if (strcmp(k, "hd_tex_dir") == 0) copy_str(cfg->hd_tex_dir, sizeof(cfg->hd_tex_dir), v);
        else if (strcmp(k, "server") == 0) copy_str(cfg->server, sizeof(cfg->server), v);
        else if (strcmp(k, "nickname") == 0) copy_str(cfg->nickname, sizeof(cfg->nickname), v);
        else if (!is_known_key(k)) set_extra_kv(cfg, k, v);
    }
    fclose(f);

    if (ascii_ieq(cfg->present, "gl") || ascii_ieq(cfg->present, "ge") || !cfg->present[0]) {
        copy_str(cfg->present, sizeof(cfg->present), "ged");
    }
    if (!cfg->eboot[0] ||
        strcmp(cfg->eboot, "build/s7-eboot-reloc.elf") == 0 ||
        strcmp(cfg->eboot, "build/eboot-reloc.elf") == 0) {
        copy_str(cfg->eboot, sizeof(cfg->eboot),
                 layout->is_portable ? "data/reloc/elf/eboot-reloc.elf"
                                     : "build/reloc/elf/eboot-reloc.elf");
    } else if (layout->is_portable) {
        char res[LAUNCHER_PATH_MAX];
        launcher_resolve_path(layout, cfg->eboot, res, sizeof(res));
        if (!file_exists_any_size(res)) {
            copy_str(cfg->eboot, sizeof(cfg->eboot), "data/reloc/elf/eboot-reloc.elf");
        }
    }

    if (!cfg->flash0[0]) {
        copy_str(cfg->flash0, sizeof(cfg->flash0),
                 layout->is_portable ? "data/flash0" : "build/flash0");
    } else if (layout->is_portable) {
        char res[LAUNCHER_PATH_MAX];
        launcher_resolve_path(layout, cfg->flash0, res, sizeof(res));
        if (!dir_exists(res)) {
            copy_str(cfg->flash0, sizeof(cfg->flash0), "data/flash0");
        }
    }

    if (!cfg->lang[0]) copy_str(cfg->lang, sizeof(cfg->lang), "en");
    autodetect_paths(layout, cfg);
    return 0;
}

int launcher_save_config(const LauncherLayout *layout, const LauncherConfig *cfg) {
    if (!layout || !cfg || !layout->ini_path[0]) return -1;
    FILE *f = fopen(layout->ini_path, "wb");
    if (!f) return -1;

    fprintf(f, "scale=%s\n", cfg->scale);
    fprintf(f, "render_scale=%s\n", cfg->render_scale);
    fprintf(f, "msaa=%s\n", cfg->msaa);
    fprintf(f, "anisotropy=%s\n", cfg->anisotropy);
    fprintf(f, "filter=%s\n", cfg->filter);
    fprintf(f, "post_filter=%s\n", cfg->post_filter);
    fprintf(f, "present=%s\n", cfg->present[0] ? cfg->present : "ged");
    fprintf(f, "lang=%s\n", cfg->lang[0] ? cfg->lang : "en");
    fprintf(f, "jp_voice=%d\n", cfg->jp_voice ? 1 : 0);
    fprintf(f, "iso=%s\n", cfg->iso);
    fprintf(f, "eboot=%s\n", cfg->eboot);
    fprintf(f, "flash0=%s\n", cfg->flash0);
    fprintf(f, "hd_tex_dir=%s\n", cfg->hd_tex_dir);
    fprintf(f, "server=%s\n", cfg->server);
    fprintf(f, "nickname=%s\n", cfg->nickname);
    for (int i = 0; i < cfg->extra_count; i++) {
        fprintf(f, "%s=%s\n", cfg->extras[i].key, cfg->extras[i].val);
    }

    if (fclose(f) != 0) return -1;
    return 0;
}

static void append_err(char *buf, size_t cap, size_t *pos, const char *msg) {
    if (!buf || cap == 0 || !msg) return;
    size_t cur = *pos;
    if (cur >= cap - 1) return;
    int n = snprintf(buf + cur, cap - cur, "%s%s", cur > 0 ? "\n" : "", msg);
    if (n > 0) {
        size_t add = (size_t)n;
        *pos = (cur + add < cap) ? (cur + add) : (cap - 1);
    }
}

int launcher_validate(const LauncherLayout *layout, const LauncherConfig *cfg,
                      char *err_buf, size_t err_cap) {
    if (err_buf && err_cap > 0) err_buf[0] = '\0';
    if (!layout || !cfg) {
        if (err_buf && err_cap > 0) copy_str(err_buf, err_cap, "Invalid launcher state.");
        return 0;
    }

    size_t pos = 0;
    int ok = 1;

    if (!layout->is_portable) {
        char incomplete[LAUNCHER_PATH_MAX];
        join_path2(incomplete, sizeof(incomplete), layout->base_dir, "build/.setup-incomplete");
        if (file_exists_any_size(incomplete)) {
            append_err(err_buf, err_cap, &pos, "Setup incomplete (build/.setup-incomplete present).");
            ok = 0;
        }
    }

    if (!file_exists(layout->engine_exe)) {
        char msg[LAUNCHER_PATH_MAX + 64];
        snprintf(msg, sizeof(msg), "Missing game binary: %s", layout->engine_exe);
        append_err(err_buf, err_cap, &pos, msg);
        ok = 0;
    }

    char eboot_path[LAUNCHER_PATH_MAX];
    launcher_resolve_path(layout, cfg->eboot, eboot_path, sizeof(eboot_path));
    if (!file_exists_any_size(eboot_path)) {
        join_path2(eboot_path, sizeof(eboot_path), layout->elf_dir, "eboot-reloc.elf");
    }
    if (!file_exists_any_size(eboot_path)) {
        char msg[LAUNCHER_PATH_MAX + 64];
        snprintf(msg, sizeof(msg), "Missing EBOOT: %s", eboot_path);
        append_err(err_buf, err_cap, &pos, msg);
        ok = 0;
    }

    for (size_t i = 0; i < sizeof(k_required_prxs) / sizeof(k_required_prxs[0]); i++) {
        char prx_path[LAUNCHER_PATH_MAX];
        join_path2(prx_path, sizeof(prx_path), layout->elf_dir, k_required_prxs[i]);
        if (!file_exists_any_size(prx_path)) {
            char msg[LAUNCHER_PATH_MAX + 64];
            snprintf(msg, sizeof(msg), "Missing PRX: %s", prx_path);
            append_err(err_buf, err_cap, &pos, msg);
            ok = 0;
        }
    }

    char flash0_path[LAUNCHER_PATH_MAX];
    launcher_resolve_path(layout, cfg->flash0, flash0_path, sizeof(flash0_path));
    char font_probe[LAUNCHER_PATH_MAX];
    join_path2(font_probe, sizeof(font_probe), flash0_path, "font/ltn0.pgf");
    if (!file_exists_any_size(font_probe)) {
        join_path2(font_probe, sizeof(font_probe), layout->flash0_dir, "font/ltn0.pgf");
    }
    if (!file_exists_any_size(font_probe)) {
        char msg[LAUNCHER_PATH_MAX + 64];
        snprintf(msg, sizeof(msg), "Missing flash0 font: %s", font_probe);
        append_err(err_buf, err_cap, &pos, msg);
        ok = 0;
    }

    char iso_path[LAUNCHER_PATH_MAX];
    launcher_resolve_path(layout, cfg->iso, iso_path, sizeof(iso_path));
    if (!cfg->iso[0] || !file_exists_any_size(iso_path)) {
        append_err(err_buf, err_cap, &pos, "Missing TF1.iso (select a valid ISO path).");
        ok = 0;
    }

    return ok;
}

static void set_env_kv(const char *k, const char *v) {
#ifdef _WIN32
    SetEnvironmentVariableA(k, v ? v : "");
#else
    if (v) setenv(k, v, 1);
    else unsetenv(k);
#endif
}

static void unset_env_k(const char *k) {
#ifdef _WIN32
    SetEnvironmentVariableA(k, NULL);
#else
    unsetenv(k);
#endif
}

static void clear_stale_seto_env(void) {
    static const char *const vars[] = {
        "SETO_MANUAL", "SETO_HOLD_WINDOW", "SETO_SCALE", "SETO_FILTER",
        "SETO_PRESENT", "SETO_POST_FILTER", "SETO_GE_GPU", "SETO_RENDERER",
        "SETO_RENDER_SCALE", "SETO_MSAA", "SETO_ANISOTROPY", "SETO_HD_TEX_DIR",
        "SETO_LANG", "SETO_LANG_DIR", "SETO_JP_VOICE", "SETO_SERVER",
        "SETO_NICKNAME", "SETO_IO_ROOT", "SETO_GX_DATA_DIR", "SETO_YUBEL_TRACE",
        "PSPRECOMP_FLASH0", "PSPRECOMP_TRACE_IO", "TF3_BRIDGE_TRACE"
    };
    for (size_t i = 0; i < sizeof(vars) / sizeof(vars[0]); i++) {
        unset_env_k(vars[i]);
    }
}

static void apply_launch_env(const LauncherLayout *layout, const LauncherConfig *cfg,
                             const char *flash0_resolved) {
    clear_stale_seto_env();

    set_env_kv("PSPRECOMP_FLASH0", flash0_resolved);
    set_env_kv("SETO_IO_ROOT", layout->io_root);
    if (dir_exists(layout->gx_data_dir)) {
        set_env_kv("SETO_GX_DATA_DIR", layout->gx_data_dir);
    }

    set_env_kv("SETO_MANUAL", "1");
    set_env_kv("SETO_HOLD_WINDOW", "1");
    set_env_kv("SETO_SCALE", cfg->scale[0] ? cfg->scale : "2");
    set_env_kv("SETO_FILTER", cfg->filter[0] ? cfg->filter : "0");

    if (cfg->present[0] == '\0' || ascii_ieq(cfg->present, "ged")) {
        set_env_kv("SETO_PRESENT", "gl");
        set_env_kv("SETO_POST_FILTER", cfg->post_filter[0] ? cfg->post_filter : "0");
        set_env_kv("SETO_GE_GPU", "draw");
        set_env_kv("SETO_RENDERER", "gl");
        set_env_kv("SETO_RENDER_SCALE", cfg->render_scale[0] ? cfg->render_scale : "auto");
        set_env_kv("SETO_MSAA", cfg->msaa[0] ? cfg->msaa : "0");
        set_env_kv("SETO_ANISOTROPY", cfg->anisotropy[0] ? cfg->anisotropy : "0");
        if (cfg->hd_tex_dir[0]) {
            char hd_resolved[LAUNCHER_PATH_MAX];
            launcher_resolve_path(layout, cfg->hd_tex_dir, hd_resolved, sizeof(hd_resolved));
            set_env_kv("SETO_HD_TEX_DIR", hd_resolved);
        }
    }

    if (cfg->jp_voice) {
        set_env_kv("SETO_JP_VOICE", "1");
    }

    if (ascii_ieq(cfg->lang, "pt-br")) {
        char lang_dir[LAUNCHER_PATH_MAX];
        join_path2(lang_dir, sizeof(lang_dir), layout->lang_root, "pt-br");
        set_env_kv("SETO_LANG", "pt-br");
        if (dir_exists(lang_dir)) {
            set_env_kv("SETO_LANG_DIR", lang_dir);
        }
    }

    if (cfg->server[0]) set_env_kv("SETO_SERVER", cfg->server);
    if (cfg->nickname[0]) set_env_kv("SETO_NICKNAME", cfg->nickname);

#ifdef _WIN32
    if (!layout->is_portable && dir_exists("C:\\msys64\\ucrt64\\bin")) {
        const char *old_path = getenv("PATH");
        if (!old_path || !strstr(old_path, "C:\\msys64\\ucrt64\\bin")) {
            size_t len = (old_path ? strlen(old_path) : 0) + 64;
            char *new_path = (char *)malloc(len);
            if (new_path) {
                snprintf(new_path, len, "%s%sC:\\msys64\\ucrt64\\bin",
                         old_path ? old_path : "", (old_path && old_path[0]) ? ";" : "");
                set_env_kv("PATH", new_path);
                free(new_path);
            }
        }
    }
#else
    if (layout->lib_dir[0] && dir_exists(layout->lib_dir)) {
        const char *old_ld = getenv("LD_LIBRARY_PATH");
        size_t len = strlen(layout->lib_dir) + (old_ld ? strlen(old_ld) : 0) + 8;
        char *new_ld = (char *)malloc(len);
        if (new_ld) {
            if (old_ld && old_ld[0]) {
                snprintf(new_ld, len, "%s:%s", layout->lib_dir, old_ld);
            } else {
                snprintf(new_ld, len, "%s", layout->lib_dir);
            }
            set_env_kv("LD_LIBRARY_PATH", new_ld);
            free(new_ld);
        }
    }
#endif
}

static void resolve_launch_paths(const LauncherLayout *layout, const LauncherConfig *cfg,
                                 char *eboot_out, char *iso_out, char *flash0_out,
                                 char prxs_out[14][LAUNCHER_PATH_MAX]) {
    launcher_resolve_path(layout, cfg->eboot, eboot_out, LAUNCHER_PATH_MAX);
    if (!file_exists_any_size(eboot_out)) {
        join_path2(eboot_out, LAUNCHER_PATH_MAX, layout->elf_dir, "eboot-reloc.elf");
    }
    launcher_resolve_path(layout, cfg->iso, iso_out, LAUNCHER_PATH_MAX);
    launcher_resolve_path(layout, cfg->flash0, flash0_out, LAUNCHER_PATH_MAX);
    char font_probe[LAUNCHER_PATH_MAX];
    join_path2(font_probe, sizeof(font_probe), flash0_out, "font/ltn0.pgf");
    if (!file_exists_any_size(font_probe)) {
        copy_str(flash0_out, LAUNCHER_PATH_MAX, layout->flash0_dir);
    }
    for (size_t i = 0; i < 14; i++) {
        join_path2(prxs_out[i], LAUNCHER_PATH_MAX, layout->elf_dir, k_required_prxs[i]);
    }
}

#ifdef _WIN32
static void append_quoted_win32(char *dst, size_t cap, size_t *pos, const char *arg) {
    size_t cur = *pos;
    if (cur + 4 >= cap) return;
    if (cur > 0) dst[cur++] = ' ';
    dst[cur++] = '"';
    for (size_t i = 0; arg[i] && cur + 2 < cap; i++) {
        if (arg[i] == '"') {
            if (cur + 3 >= cap) break;
            dst[cur++] = '\\';
        }
        dst[cur++] = arg[i];
    }
    if (cur + 1 < cap) dst[cur++] = '"';
    dst[cur] = '\0';
    *pos = cur;
}
#endif

int launcher_launch_game(const LauncherLayout *layout, const LauncherConfig *cfg,
                         char *err_buf, size_t err_cap) {
    if (err_buf && err_cap > 0) err_buf[0] = '\0';
    if (!launcher_validate(layout, cfg, err_buf, err_cap)) {
        return -1;
    }

    char eboot_path[LAUNCHER_PATH_MAX];
    char iso_path[LAUNCHER_PATH_MAX];
    char flash0_path[LAUNCHER_PATH_MAX];
    char prxs[14][LAUNCHER_PATH_MAX];
    resolve_launch_paths(layout, cfg, eboot_path, iso_path, flash0_path, prxs);

    apply_launch_env(layout, cfg, flash0_path);

#ifdef _WIN32
    char *cmdline = (char *)malloc(32768);
    if (!cmdline) {
        if (err_buf) copy_str(err_buf, err_cap, "Out of memory.");
        return -1;
    }
    cmdline[0] = '\0';
    size_t pos = 0;
    append_quoted_win32(cmdline, 32768, &pos, layout->engine_exe);
    append_quoted_win32(cmdline, 32768, &pos, eboot_path);
    append_quoted_win32(cmdline, 32768, &pos, iso_path);
    for (size_t i = 0; i < 14; i++) {
        append_quoted_win32(cmdline, 32768, &pos, prxs[i]);
    }

    SECURITY_ATTRIBUTES sa;
    memset(&sa, 0, sizeof(sa));
    sa.nLength = sizeof(sa);
    sa.bInheritHandle = TRUE;

    HANDLE h_in = CreateFileA("NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                              &sa, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    HANDLE h_out = CreateFileA("NUL", GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                               &sa, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);

    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si));
    memset(&pi, 0, sizeof(pi));
    si.cb = sizeof(si);
    if (h_in != INVALID_HANDLE_VALUE && h_out != INVALID_HANDLE_VALUE) {
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdInput = h_in;
        si.hStdOutput = h_out;
        si.hStdError = h_out;
    }

    BOOL ok = CreateProcessA(
        layout->engine_exe,
        cmdline,
        NULL,
        NULL,
        TRUE,
        CREATE_NO_WINDOW,
        NULL,
        layout->base_dir,
        &si,
        &pi);
    DWORD last_err = ok ? 0 : GetLastError();

    if (h_in != INVALID_HANDLE_VALUE) CloseHandle(h_in);
    if (h_out != INVALID_HANDLE_VALUE) CloseHandle(h_out);
    free(cmdline);

    if (!ok) {
        if (err_buf) {
            snprintf(err_buf, err_cap, "Failed to launch %s (Win32 error %lu).",
                     layout->engine_exe, (unsigned long)last_err);
        }
        return -1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
#else
    char *argv_exec[18];
    argv_exec[0] = (char *)layout->engine_exe;
    argv_exec[1] = eboot_path;
    argv_exec[2] = iso_path;
    for (size_t i = 0; i < 14; i++) {
        argv_exec[3 + i] = prxs[i];
    }
    argv_exec[17] = NULL;

    pid_t pid = fork();
    if (pid < 0) {
        if (err_buf) snprintf(err_buf, err_cap, "fork() failed: %s", strerror(errno));
        return -1;
    }
    if (pid == 0) {
        if (layout->base_dir[0] && chdir(layout->base_dir) != 0) {
            _exit(126);
        }
        execv(layout->engine_exe, argv_exec);
        _exit(127);
    }
    return 0;
#endif
}

int launcher_handle_cli(int argc, char **argv, const LauncherLayout *layout,
                        LauncherConfig *cfg, int *out_exit_code) {
    int do_check = 0;
    int do_play = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--check") == 0 || strcmp(argv[i], "--dry-run") == 0) {
            do_check = 1;
        } else if (strcmp(argv[i], "--play") == 0) {
            do_play = 1;
        }
    }

    if (!do_check && !do_play) return 0;

    char err[2048];
    if (do_check) {
        int valid = launcher_validate(layout, cfg, err, sizeof(err));
        printf("mode: %s\n", layout->is_portable ? "portable" : "repo");
        printf("exe_dir: %s\n", layout->exe_dir);
        printf("base_dir: %s\n", layout->base_dir);
        printf("ini_path: %s\n", layout->ini_path);
        printf("engine_exe: %s\n", layout->engine_exe);
        printf("elf_dir: %s\n", layout->elf_dir);
        printf("flash0_dir: %s\n", layout->flash0_dir);
        printf("gx_data_dir: %s\n", layout->gx_data_dir);
        printf("lang_root: %s\n", layout->lang_root);
        printf("io_root: %s\n", layout->io_root);
        if (layout->lib_dir[0]) printf("lib_dir: %s\n", layout->lib_dir);
        printf("config: scale=%s render_scale=%s msaa=%s anisotropy=%s filter=%s post_filter=%s lang=%s jp_voice=%d\n",
               cfg->scale, cfg->render_scale, cfg->msaa, cfg->anisotropy,
               cfg->filter, cfg->post_filter, cfg->lang, cfg->jp_voice);
        printf("iso: %s\n", cfg->iso[0] ? cfg->iso : "(none)");
        printf("hd_tex_dir: %s\n", cfg->hd_tex_dir[0] ? cfg->hd_tex_dir : "(none)");
        printf("server: %s | nickname: %s\n",
               cfg->server[0] ? cfg->server : "(none)",
               cfg->nickname[0] ? cfg->nickname : "(none)");
        if (valid) {
            printf("status: READY\n");
            *out_exit_code = 0;
        } else {
            printf("status: MISSING\n%s\n", err);
            *out_exit_code = 1;
        }
        return 1;
    }

    launcher_save_config(layout, cfg);
    if (launcher_launch_game(layout, cfg, err, sizeof(err)) != 0) {
        fprintf(stderr, "%s\n", err);
        *out_exit_code = 1;
    } else {
        *out_exit_code = 0;
    }
    return 1;
}
