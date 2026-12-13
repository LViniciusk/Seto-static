#include "launcher_core.h"

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <direct.h>
#define MKDIR(p) _mkdir(p)
#define EXE_EXT ".exe"
#else
#include <sys/stat.h>
#include <unistd.h>
#define MKDIR(p) mkdir((p), 0755)
#define EXE_EXT ""
#endif

static const char *const k_prxs[14] = {
    "font-reloc.elf", "title-reloc.elf", "story-reloc.elf", "field-reloc.elf",
    "deck-reloc.elf", "decktut-reloc.elf", "duel-mgr-reloc.elf", "duel-eng-reloc.elf",
    "duel-draw-reloc.elf", "duel-swap-reloc.elf", "duel-tut-reloc.elf", "duel-rec-reloc.elf",
    "charalist-reloc.elf", "shop-reloc.elf"
};

static void make_dirs(const char *path) {
    char tmp[LAUNCHER_PATH_MAX];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/' || *p == '\\') {
            char saved = *p;
            *p = '\0';
            (void)MKDIR(tmp);
            *p = saved;
        }
    }
    (void)MKDIR(tmp);
}

static void touch_file(const char *path, const char *content) {
    FILE *f = fopen(path, "wb");
    assert(f != NULL);
    if (content) fputs(content, f);
    fclose(f);
}

static void join2(char *out, size_t cap, const char *a, const char *b) {
    size_t alen = strlen(a);
    size_t blen = strlen(b);
    assert(alen + 1 + blen < cap);
    memcpy(out, a, alen);
    out[alen] = '/';
    memcpy(out + alen + 1, b, blen + 1);
}

static void rm_tree(const char *root) {
#ifdef _WIN32
    char cmd[LAUNCHER_PATH_MAX + 32];
    snprintf(cmd, sizeof(cmd), "rmdir /s /q \"%s\"", root);
    int rc = system(cmd);
    (void)rc;
#else
    char cmd[LAUNCHER_PATH_MAX + 32];
    snprintf(cmd, sizeof(cmd), "rm -rf \"%s\"", root);
    int rc = system(cmd);
    (void)rc;
#endif
}

static void test_portable_layout_and_validation(const char *tmp_base) {
    char port_root[LAUNCHER_PATH_MAX];
    char p[LAUNCHER_PATH_MAX];
    join2(port_root, sizeof(port_root), tmp_base, "portable");
    rm_tree(port_root);

    join2(p, sizeof(p), port_root, "bin"); make_dirs(p);
    join2(p, sizeof(p), port_root, "lib"); make_dirs(p);
    join2(p, sizeof(p), port_root, "data/reloc/elf"); make_dirs(p);
    join2(p, sizeof(p), port_root, "data/flash0/font"); make_dirs(p);
    join2(p, sizeof(p), port_root, "data/gx_data"); make_dirs(p);
    join2(p, sizeof(p), port_root, "data/lang/pt-br"); make_dirs(p);

    join2(p, sizeof(p), port_root, "bin/Seto-static" EXE_EXT);
    touch_file(p, "dummy-engine");
    join2(p, sizeof(p), port_root, "data/reloc/elf/eboot-reloc.elf");
    touch_file(p, "elf");
    join2(p, sizeof(p), port_root, "data/flash0/font/ltn0.pgf");
    touch_file(p, "pgf");
    join2(p, sizeof(p), port_root, "data/TF1.iso");
    touch_file(p, "iso");

    for (size_t i = 0; i < 14; i++) {
        char rel[256];
        snprintf(rel, sizeof(rel), "data/reloc/elf/%s", k_prxs[i]);
        join2(p, sizeof(p), port_root, rel);
        touch_file(p, "prx");
    }

    LauncherLayout layout;
    assert(launcher_detect_layout(&layout, port_root) == 0);
    assert(layout.is_portable == 1);
    assert(strstr(layout.engine_exe, "Seto-static") != NULL);
    assert(layout.lib_dir[0] != '\0');

    LauncherConfig cfg;
    assert(launcher_load_config(&layout, &cfg) == 0);
    assert(strcmp(cfg.iso, "data/TF1.iso") == 0);
    assert(strcmp(cfg.eboot, "data/reloc/elf/eboot-reloc.elf") == 0);

    char err[1024];
    assert(launcher_validate(&layout, &cfg, err, sizeof(err)) == 1);

    /* Remove one PRX and verify validation catches it. */
    join2(p, sizeof(p), port_root, "data/reloc/elf/shop-reloc.elf");
    remove(p);
    assert(launcher_validate(&layout, &cfg, err, sizeof(err)) == 0);
    assert(strstr(err, "shop-reloc.elf") != NULL);

    rm_tree(port_root);
}

static void test_repo_layout_and_ini_roundtrip(const char *tmp_base) {
    char repo_root[LAUNCHER_PATH_MAX];
    char exe_dir[LAUNCHER_PATH_MAX];
    char p[LAUNCHER_PATH_MAX];
    join2(repo_root, sizeof(repo_root), tmp_base, "repo");
    rm_tree(repo_root);

    join2(exe_dir, sizeof(exe_dir), repo_root, "build/out");
    make_dirs(exe_dir);
    join2(p, sizeof(p), repo_root, "build/reloc/elf"); make_dirs(p);
    join2(p, sizeof(p), repo_root, "build/flash0/font"); make_dirs(p);

    join2(p, sizeof(p), repo_root, "CMakeLists.txt");
    touch_file(p, "# dummy");
    join2(p, sizeof(p), repo_root, "build/reloc/elf/eboot-reloc.elf");
    touch_file(p, "elf");

    join2(p, sizeof(p), repo_root, "launcher.ini");
    touch_file(p, "\xEF\xBB\xBFscale=4\r\npresent=gl\r\nlang=pt-br\r\njp_voice=1\r\ntf3_iso=C:/ISOs/TF3.iso\r\nserver=alluka:27315\r\n");

    LauncherLayout layout;
    assert(launcher_detect_layout(&layout, exe_dir) == 0);
    assert(layout.is_portable == 0);
    assert(strcmp(layout.base_dir, repo_root) == 0);

    LauncherConfig cfg;
    assert(launcher_load_config(&layout, &cfg) == 0);
    assert(strcmp(cfg.scale, "4") == 0);
    assert(strcmp(cfg.present, "ged") == 0);
    assert(strcmp(cfg.lang, "pt-br") == 0);
    assert(cfg.jp_voice == 1);
    assert(strcmp(cfg.server, "alluka:27315") == 0);
    assert(cfg.extra_count == 1);
    assert(strcmp(cfg.extras[0].key, "tf3_iso") == 0);

    snprintf(cfg.nickname, sizeof(cfg.nickname), "Jaden");
    assert(launcher_save_config(&layout, &cfg) == 0);

    LauncherConfig cfg2;
    assert(launcher_load_config(&layout, &cfg2) == 0);
    assert(strcmp(cfg2.nickname, "Jaden") == 0);
    assert(cfg2.extra_count == 1);
    assert(strcmp(cfg2.extras[0].key, "tf3_iso") == 0);
    assert(strcmp(cfg2.extras[0].val, "C:/ISOs/TF3.iso") == 0);

    rm_tree(repo_root);
}

int main(void) {
#ifdef _WIN32
    const char *tmp = getenv("TEMP");
    if (!tmp) tmp = ".";
#else
    const char *tmp = "/tmp";
#endif
    char base[LAUNCHER_PATH_MAX];
    snprintf(base, sizeof(base), "%s/seto_launcher_test", tmp);
    make_dirs(base);

    test_portable_layout_and_validation(base);
    test_repo_layout_and_ini_roundtrip(base);
    rm_tree(base);

    printf("launcher_core_test: ALL PASSED\n");
    return 0;
}
