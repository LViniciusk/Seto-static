#ifndef SETO_LAUNCHER_CORE_H
#define SETO_LAUNCHER_CORE_H

#include <stddef.h>

#define LAUNCHER_PATH_MAX 1024
#define LAUNCHER_MAX_EXTRAS 32

typedef struct LauncherExtraKV {
    char key[64];
    char val[LAUNCHER_PATH_MAX];
} LauncherExtraKV;

typedef struct LauncherConfig {
    char scale[32];
    char render_scale[32];
    char msaa[32];
    char anisotropy[32];
    char filter[32];
    char post_filter[32];
    char present[32];
    char lang[32];
    int jp_voice;
    char iso[LAUNCHER_PATH_MAX];
    char eboot[LAUNCHER_PATH_MAX];
    char flash0[LAUNCHER_PATH_MAX];
    char hd_tex_dir[LAUNCHER_PATH_MAX];
    char server[256];
    char nickname[128];

    LauncherExtraKV extras[LAUNCHER_MAX_EXTRAS];
    int extra_count;
} LauncherConfig;

typedef struct LauncherLayout {
    int is_portable;
    char exe_dir[LAUNCHER_PATH_MAX];
    char base_dir[LAUNCHER_PATH_MAX];
    char ini_path[LAUNCHER_PATH_MAX];
    char engine_exe[LAUNCHER_PATH_MAX];
    char elf_dir[LAUNCHER_PATH_MAX];
    char flash0_dir[LAUNCHER_PATH_MAX];
    char gx_data_dir[LAUNCHER_PATH_MAX];
    char lang_root[LAUNCHER_PATH_MAX];
    char io_root[LAUNCHER_PATH_MAX];
    char lib_dir[LAUNCHER_PATH_MAX];
} LauncherLayout;

/* Detect portable vs repo layout from the running executable path.
 * If exe_dir_override is non-NULL, use it instead of probing /proc/self/exe
 * or GetModuleFileNameA (used by unit tests). */
int launcher_detect_layout(LauncherLayout *out, const char *exe_dir_override);

/* Initialize config with defaults matching layout (portable vs repo). */
void launcher_config_defaults(LauncherConfig *cfg, const LauncherLayout *layout);

/* Load launcher.ini from layout->ini_path, preserving unknown keys. */
int launcher_load_config(const LauncherLayout *layout, LauncherConfig *cfg);

/* Save launcher.ini to layout->ini_path, preserving unknown keys. */
int launcher_save_config(const LauncherLayout *layout, const LauncherConfig *cfg);

/* Resolve path relative to layout->base_dir if not already rooted. */
void launcher_resolve_path(const LauncherLayout *layout, const char *path, char *out, size_t cap);

/* Validate that engine binary, eboot, all 14 required PRXs, flash0, and iso exist.
 * Returns 1 if valid, 0 if invalid (with human-readable details in err_buf). */
int launcher_validate(const LauncherLayout *layout, const LauncherConfig *cfg,
                      char *err_buf, size_t err_cap);

/* Launch Seto-static with the configured environment and arguments.
 * Returns 0 on success, -1 on error (with reason in err_buf). */
int launcher_launch_game(const LauncherLayout *layout, const LauncherConfig *cfg,
                         char *err_buf, size_t err_cap);

/* Handle --check / --dry-run / --play CLI flags before initializing a GUI.
 * Sets *out_exit_code and returns 1 if the CLI handled the invocation and the
 * process should exit immediately, or 0 to proceed to GUI startup. */
int launcher_handle_cli(int argc, char **argv, const LauncherLayout *layout,
                        LauncherConfig *cfg, int *out_exit_code);

#endif /* SETO_LAUNCHER_CORE_H */
