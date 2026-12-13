#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <commctrl.h>
#include <commdlg.h>
#include <objbase.h>
#include <shlobj.h>

#include "launcher_core.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum {
    ID_CB_SCALE = 101,
    ID_CB_RSCALE,
    ID_CB_MSAA,
    ID_CB_ANISO,
    ID_CB_FILTER,
    ID_CB_POST,
    ID_CB_LANG,
    ID_CHK_JPVOICE,
    ID_ED_ISO,
    ID_BTN_ISO,
    ID_ED_HDTEX,
    ID_BTN_HDTEX,
    ID_BTN_HDCLR,
    ID_ED_SERVER,
    ID_ED_NICK,
    ID_LBL_STATUS,
    ID_BTN_SAVE,
    ID_BTN_PLAY
};

typedef struct OptPair {
    const char *label;
    const char *value;
} OptPair;

static const OptPair k_scale_opts[] = {
    {"1x", "1"}, {"2x", "2"}, {"3x", "3"}, {"4x", "4"},
    {"5x", "5"}, {"6x", "6"}, {"7x", "7"}, {"8x", "8"}, {"Max", "max"}
};
static const OptPair k_rscale_opts[] = {
    {"Auto", "auto"}, {"1x", "1"}, {"2x", "2"}, {"3x", "3"},
    {"4x", "4"}, {"5x", "5"}, {"6x", "6"}, {"7x", "7"}, {"8x", "8"}
};
static const OptPair k_msaa_opts[] = {
    {"Off", "0"}, {"2x", "2"}, {"4x", "4"}, {"8x", "8"}
};
static const OptPair k_aniso_opts[] = {
    {"Off", "0"}, {"2x", "2"}, {"4x", "4"}, {"8x", "8"}, {"16x", "16"}
};
static const OptPair k_filter_opts[] = {
    {"Nearest", "0"}, {"Linear", "1"}, {"Lanczos", "2"}, {"Area", "3"}
};
static const OptPair k_post_opts[] = {
    {"Off", "0"}, {"Sharpen", "1"}, {"Subtle", "2"}
};
static const OptPair k_lang_opts[] = {
    {"English", "en"}, {"PT-BR", "pt-br"}
};

static LauncherLayout g_layout;
static LauncherConfig g_cfg;
static HFONT g_font_ui;
static HFONT g_font_title;
static HWND g_hwnd;

static void populate_combo(HWND cb, const OptPair *opts, int count, const char *cur_val) {
    int sel = 0;
    for (int i = 0; i < count; i++) {
        SendMessageA(cb, CB_ADDSTRING, 0, (LPARAM)opts[i].label);
        if (strcmp(opts[i].value, cur_val) == 0) sel = i;
    }
    SendMessageA(cb, CB_SETCURSEL, (WPARAM)sel, 0);
}

static void read_combo(HWND hwnd, int id, const OptPair *opts, int count, char *dst, size_t cap) {
    LRESULT idx = SendDlgItemMessageA(hwnd, id, CB_GETCURSEL, 0, 0);
    if (idx < 0 || idx >= count) idx = 0;
    snprintf(dst, cap, "%s", opts[idx].value);
}

static void sync_ui_to_cfg(HWND hwnd) {
    read_combo(hwnd, ID_CB_SCALE,  k_scale_opts,  9, g_cfg.scale,        sizeof(g_cfg.scale));
    read_combo(hwnd, ID_CB_RSCALE, k_rscale_opts, 9, g_cfg.render_scale, sizeof(g_cfg.render_scale));
    read_combo(hwnd, ID_CB_MSAA,   k_msaa_opts,   4, g_cfg.msaa,         sizeof(g_cfg.msaa));
    read_combo(hwnd, ID_CB_ANISO,  k_aniso_opts,  5, g_cfg.anisotropy,   sizeof(g_cfg.anisotropy));
    read_combo(hwnd, ID_CB_FILTER, k_filter_opts, 4, g_cfg.filter,       sizeof(g_cfg.filter));
    read_combo(hwnd, ID_CB_POST,   k_post_opts,   3, g_cfg.post_filter,  sizeof(g_cfg.post_filter));
    read_combo(hwnd, ID_CB_LANG,   k_lang_opts,   2, g_cfg.lang,         sizeof(g_cfg.lang));
    g_cfg.jp_voice = (SendDlgItemMessageA(hwnd, ID_CHK_JPVOICE, BM_GETCHECK, 0, 0) == BST_CHECKED) ? 1 : 0;

    GetDlgItemTextA(hwnd, ID_ED_ISO,    g_cfg.iso,        (int)sizeof(g_cfg.iso));
    GetDlgItemTextA(hwnd, ID_ED_HDTEX,  g_cfg.hd_tex_dir, (int)sizeof(g_cfg.hd_tex_dir));
    GetDlgItemTextA(hwnd, ID_ED_SERVER, g_cfg.server,     (int)sizeof(g_cfg.server));
    GetDlgItemTextA(hwnd, ID_ED_NICK,   g_cfg.nickname,   (int)sizeof(g_cfg.nickname));
}

static void refresh_status(HWND hwnd) {
    sync_ui_to_cfg(hwnd);
    char msg[1024];
    if (launcher_validate(&g_layout, &g_cfg, msg, sizeof(msg))) {
        SetDlgItemTextA(hwnd, ID_LBL_STATUS, "Ready to launch.");
    } else {
        SetDlgItemTextA(hwnd, ID_LBL_STATUS, msg);
    }
}

static HWND add_label(HWND parent, const char *text, int x, int y, int w, int h, int id) {
    HWND wnd = CreateWindowExA(0, "STATIC", text, WS_CHILD | WS_VISIBLE,
                               x, y, w, h, parent, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageA(wnd, WM_SETFONT, (WPARAM)g_font_ui, TRUE);
    return wnd;
}

static HWND add_combo(HWND parent, int x, int y, int w, int id,
                      const OptPair *opts, int count, const char *cur_val) {
    HWND wnd = CreateWindowExA(0, "COMBOBOX", "",
                               WS_CHILD | WS_VISIBLE | WS_TABSTOP | CBS_DROPDOWNLIST | WS_VSCROLL,
                               x, y, w, 200, parent, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageA(wnd, WM_SETFONT, (WPARAM)g_font_ui, TRUE);
    populate_combo(wnd, opts, count, cur_val);
    return wnd;
}

static HWND add_edit(HWND parent, int x, int y, int w, int h, int id, const char *val) {
    HWND wnd = CreateWindowExA(WS_EX_CLIENTEDGE, "EDIT", val ? val : "",
                               WS_CHILD | WS_VISIBLE | WS_TABSTOP | ES_AUTOHSCROLL,
                               x, y, w, h, parent, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageA(wnd, WM_SETFONT, (WPARAM)g_font_ui, TRUE);
    return wnd;
}

static HWND add_button(HWND parent, const char *text, int x, int y, int w, int h, int id, int def_btn) {
    DWORD style = WS_CHILD | WS_VISIBLE | WS_TABSTOP | (def_btn ? BS_DEFPUSHBUTTON : BS_PUSHBUTTON);
    HWND wnd = CreateWindowExA(0, "BUTTON", text, style,
                               x, y, w, h, parent, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageA(wnd, WM_SETFONT, (WPARAM)g_font_ui, TRUE);
    return wnd;
}

static int pick_iso_win32(HWND owner, char *out, size_t cap) {
    char file_buf[LAUNCHER_PATH_MAX] = "";
    if (out[0]) snprintf(file_buf, sizeof(file_buf), "%s", out);
    OPENFILENAMEA ofn;
    memset(&ofn, 0, sizeof(ofn));
    ofn.lStructSize = sizeof(ofn);
    ofn.hwndOwner = owner;
    ofn.lpstrFilter = "ISO Images (*.iso)\0*.iso\0All Files (*.*)\0*.*\0";
    ofn.lpstrFile = file_buf;
    ofn.nMaxFile = (DWORD)sizeof(file_buf);
    ofn.lpstrTitle = "Select TF1.iso";
    ofn.Flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR;
    if (!GetOpenFileNameA(&ofn)) return 0;
    snprintf(out, cap, "%s", file_buf);
    return 1;
}

static int pick_folder_win32(HWND owner, char *out, size_t cap) {
    BROWSEINFOA bi;
    memset(&bi, 0, sizeof(bi));
    bi.hwndOwner = owner;
    bi.lpszTitle = "Select HD Textures Folder";
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE;
    PIDLIST_ABSOLUTE pidl = SHBrowseForFolderA(&bi);
    if (!pidl) return 0;
    char path[LAUNCHER_PATH_MAX] = "";
    BOOL ok = SHGetPathFromIDListA(pidl, path);
    CoTaskMemFree(pidl);
    if (!ok || !path[0]) return 0;
    snprintf(out, cap, "%s", path);
    return 1;
}

static LRESULT CALLBACK wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_CREATE: {
        HWND title = add_label(hwnd, "Yu-Gi-Oh! GX Tag Force", 20, 14, 380, 26, 0);
        SendMessageA(title, WM_SETFONT, (WPARAM)g_font_title, TRUE);
        add_label(hwnd, g_layout.is_portable ? "Mode: Portable" : "Mode: Dev Build",
                  470, 18, 160, 20, 0);

        add_label(hwnd, "Window Scale", 20, 54, 140, 18, 0);
        add_combo(hwnd, 20, 74, 190, ID_CB_SCALE, k_scale_opts, 9, g_cfg.scale);

        add_label(hwnd, "Render Scale", 225, 54, 140, 18, 0);
        add_combo(hwnd, 225, 74, 190, ID_CB_RSCALE, k_rscale_opts, 9, g_cfg.render_scale);

        add_label(hwnd, "MSAA", 430, 54, 140, 18, 0);
        add_combo(hwnd, 430, 74, 190, ID_CB_MSAA, k_msaa_opts, 4, g_cfg.msaa);

        add_label(hwnd, "Anisotropy", 20, 110, 140, 18, 0);
        add_combo(hwnd, 20, 130, 190, ID_CB_ANISO, k_aniso_opts, 5, g_cfg.anisotropy);

        add_label(hwnd, "Upscale Filter", 225, 110, 140, 18, 0);
        add_combo(hwnd, 225, 130, 190, ID_CB_FILTER, k_filter_opts, 4, g_cfg.filter);

        add_label(hwnd, "Post Filter", 430, 110, 140, 18, 0);
        add_combo(hwnd, 430, 130, 190, ID_CB_POST, k_post_opts, 3, g_cfg.post_filter);

        add_label(hwnd, "Language", 20, 166, 140, 18, 0);
        add_combo(hwnd, 20, 186, 190, ID_CB_LANG, k_lang_opts, 2, g_cfg.lang);

        HWND chk = CreateWindowExA(0, "BUTTON", "Japanese Voices",
                                   WS_CHILD | WS_VISIBLE | WS_TABSTOP | BS_AUTOCHECKBOX,
                                   225, 188, 190, 22, hwnd, (HMENU)(INT_PTR)ID_CHK_JPVOICE, NULL, NULL);
        SendMessageA(chk, WM_SETFONT, (WPARAM)g_font_ui, TRUE);
        SendMessageA(chk, BM_SETCHECK, g_cfg.jp_voice ? BST_CHECKED : BST_UNCHECKED, 0);

        add_label(hwnd, "TF1.iso", 20, 224, 140, 18, 0);
        add_edit(hwnd, 20, 244, 510, 24, ID_ED_ISO, g_cfg.iso);
        add_button(hwnd, "Browse...", 540, 243, 80, 26, ID_BTN_ISO, 0);

        add_label(hwnd, "HD Textures (optional)", 20, 280, 200, 18, 0);
        add_edit(hwnd, 20, 300, 425, 24, ID_ED_HDTEX, g_cfg.hd_tex_dir);
        add_button(hwnd, "Browse...", 455, 299, 80, 26, ID_BTN_HDTEX, 0);
        add_button(hwnd, "Clear", 545, 299, 75, 26, ID_BTN_HDCLR, 0);

        add_label(hwnd, "Online Server", 20, 336, 160, 18, 0);
        add_edit(hwnd, 20, 356, 290, 24, ID_ED_SERVER, g_cfg.server);

        add_label(hwnd, "Nickname", 330, 336, 160, 18, 0);
        add_edit(hwnd, 330, 356, 290, 24, ID_ED_NICK, g_cfg.nickname);

        add_label(hwnd, "", 20, 396, 600, 56, ID_LBL_STATUS);

        add_button(hwnd, "Save", 360, 464, 110, 34, ID_BTN_SAVE, 0);
        add_button(hwnd, "Play", 480, 464, 140, 34, ID_BTN_PLAY, 1);

        refresh_status(hwnd);
        return 0;
    }
    case WM_COMMAND: {
        int id = LOWORD(wp);
        int code = HIWORD(wp);
        if (id == ID_ED_ISO && code == EN_CHANGE) {
            refresh_status(hwnd);
        } else if (id == ID_BTN_ISO) {
            char buf[LAUNCHER_PATH_MAX];
            GetDlgItemTextA(hwnd, ID_ED_ISO, buf, (int)sizeof(buf));
            if (pick_iso_win32(hwnd, buf, sizeof(buf))) {
                SetDlgItemTextA(hwnd, ID_ED_ISO, buf);
                refresh_status(hwnd);
            }
        } else if (id == ID_BTN_HDTEX) {
            char buf[LAUNCHER_PATH_MAX];
            GetDlgItemTextA(hwnd, ID_ED_HDTEX, buf, (int)sizeof(buf));
            if (pick_folder_win32(hwnd, buf, sizeof(buf))) {
                SetDlgItemTextA(hwnd, ID_ED_HDTEX, buf);
            }
        } else if (id == ID_BTN_HDCLR) {
            SetDlgItemTextA(hwnd, ID_ED_HDTEX, "");
        } else if (id == ID_BTN_SAVE) {
            sync_ui_to_cfg(hwnd);
            if (launcher_save_config(&g_layout, &g_cfg) == 0) {
                refresh_status(hwnd);
            } else {
                SetDlgItemTextA(hwnd, ID_LBL_STATUS, "Failed saving launcher.ini.");
            }
        } else if (id == ID_BTN_PLAY) {
            sync_ui_to_cfg(hwnd);
            launcher_save_config(&g_layout, &g_cfg);
            char err[1024];
            if (launcher_launch_game(&g_layout, &g_cfg, err, sizeof(err)) == 0) {
                DestroyWindow(hwnd);
            } else {
                SetDlgItemTextA(hwnd, ID_LBL_STATUS, err);
                MessageBoxA(hwnd, err, "Cannot Start Tag Force", MB_OK | MB_ICONERROR);
            }
        }
        return 0;
    }
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcA(hwnd, msg, wp, lp);
    }
}

static void attach_parent_console_if_cli(int argc, char **argv) {
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--check") == 0 ||
            strcmp(argv[i], "--dry-run") == 0 ||
            strcmp(argv[i], "--play") == 0) {
            if (AttachConsole(ATTACH_PARENT_PROCESS)) {
                (void)freopen("CONOUT$", "w", stdout);
                (void)freopen("CONOUT$", "w", stderr);
            }
            return;
        }
    }
}

int WINAPI WinMain(HINSTANCE hInst, HINSTANCE hPrev, LPSTR lpCmd, int nShow) {
    (void)hPrev;
    (void)lpCmd;

    int argc = __argc;
    char **argv = __argv;
    attach_parent_console_if_cli(argc, argv);

    launcher_detect_layout(&g_layout, NULL);
    launcher_load_config(&g_layout, &g_cfg);

    int cli_rc = 0;
    if (launcher_handle_cli(argc, argv, &g_layout, &g_cfg, &cli_rc)) {
        return cli_rc;
    }

    (void)CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    INITCOMMONCONTROLSEX icc = {sizeof(icc), ICC_STANDARD_CLASSES};
    InitCommonControlsEx(&icc);

    g_font_ui = CreateFontA(-14, 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE,
                            DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                            CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_SWISS, "Segoe UI");
    g_font_title = CreateFontA(-20, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE,
                               DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
                               CLEARTYPE_QUALITY, DEFAULT_PITCH | FF_SWISS, "Segoe UI");

    WNDCLASSA wc;
    memset(&wc, 0, sizeof(wc));
    wc.lpfnWndProc = wnd_proc;
    wc.hInstance = hInst;
    wc.hCursor = LoadCursorA(NULL, IDC_ARROW);
    wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.lpszClassName = "TagforceLauncherWnd";
    RegisterClassA(&wc);

    RECT wr = {0, 0, 640, 515};
    DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    AdjustWindowRect(&wr, style, FALSE);

    g_hwnd = CreateWindowExA(0, wc.lpszClassName, "Yu-Gi-Oh! GX Tag Force - Launcher",
                             style, CW_USEDEFAULT, CW_USEDEFAULT,
                             wr.right - wr.left, wr.bottom - wr.top,
                             NULL, NULL, hInst, NULL);
    if (!g_hwnd) return 1;

    ShowWindow(g_hwnd, nShow ? nShow : SW_SHOW);
    UpdateWindow(g_hwnd);

    MSG msg;
    while (GetMessageA(&msg, NULL, 0, 0) > 0) {
        if (!IsDialogMessageA(g_hwnd, &msg)) {
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }
    }

    if (g_font_ui) DeleteObject(g_font_ui);
    if (g_font_title) DeleteObject(g_font_title);
    CoUninitialize();
    return 0;
}

#endif /* _WIN32 */
