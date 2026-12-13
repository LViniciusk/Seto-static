#!/usr/bin/env python3
"""Package a self-contained private portable bundle of Yu-Gi-Oh! GX Tag Force.

Output goes to dist/ (gitignored). Do not redistribute copyrighted game data
extracted from your ISOs publicly.
"""

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_PRXS = [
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
    "shop-reloc.elf",
]

LINUX_SYSTEM_SO_PREFIXES = (
    "linux-vdso.so",
    "ld-linux",
    "libc.so",
    "libm.so",
    "libdl.so",
    "librt.so",
    "libpthread.so",
    "libresolv.so",
    "libutil.so",
    "libgcc_s.so",
    "libstdc++.so",
    "libgl.so",
    "libglx.so",
    "libglvnd.so",
    "libgldispatch.so",
    "libopengl.so",
    "libegl.so",
    "libgbm.so",
    "libdrm",
    "libx11",
    "libxext",
    "libxau",
    "libxdmcp",
    "libxcb",
    "libxfixes",
    "libxcursor",
    "libxrender",
    "libxrandr",
    "libxi",
    "libxinerama",
    "libxxf86vm",
    "libxss",
    "libwayland",
    "libxkbcommon",
    "libasound",
    "libpulse",
    "libdbus",
    "libsystemd",
    "libselinux",
    "libcap",
    "libexpat",
    "libffi",
    "libglib-2.0",
    "libgobject-2.0",
    "libgio-2.0",
    "libz.so",
    "liblzma.so",
    "libzstd.so",
    "libbz2.so",
)

WIN_SYSTEM_DLLS = {
    "kernel32.dll", "user32.dll", "gdi32.dll", "winmm.dll", "ws2_32.dll",
    "gdiplus.dll", "opengl32.dll", "advapi32.dll", "shell32.dll", "ole32.dll",
    "oleaut32.dll", "comdlg32.dll", "comctl32.dll", "shlwapi.dll", "msvcrt.dll",
    "ucrtbase.dll", "bcrypt.dll", "crypt32.dll", "secur32.dll", "imm32.dll",
    "version.dll", "setupapi.dll", "cfgmgr32.dll", "rpcrt4.dll", "ntdll.dll",
    "psapi.dll", "userenv.dll", "iphlpapi.dll", "avrt.dll", "mfplat.dll",
    "mfuuid.dll", "dwmapi.dll", "uxtheme.dll", "dxgi.dll", "d3d11.dll",
}


def load_ini(path: Path) -> dict[str, str]:
    cfg: dict[str, str] = {}
    if not path.is_file():
        return cfg
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        cfg[k.strip()] = v.strip()
    return cfg


def resolve_repo_path(raw: str) -> Path | None:
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return p
    return ROOT / p


def detect_tf1_iso(cli_iso: str | None, ini_cfg: dict[str, str]) -> Path | None:
    cands: list[Path] = []
    if cli_iso:
        cands.append(Path(cli_iso))
    if ini_cfg.get("iso"):
        p = resolve_repo_path(ini_cfg["iso"])
        if p:
            cands.append(p)
    cands.extend([
        ROOT / "tagforce iso" / "TF1.iso",
        ROOT / "TF1.iso",
    ])
    for c in cands:
        if c.is_file():
            return c.resolve()
    return None


def bundle_windows_dlls(binaries: list[Path], out_bin_dir: Path) -> list[str]:
    objdump = shutil.which("objdump")
    if not objdump:
        return []
    search_dirs = [b.parent for b in binaries]
    ucrt = Path(r"C:\msys64\ucrt64\bin")
    if ucrt.is_dir():
        search_dirs.append(ucrt)
    for p in os.environ.get("PATH", "").split(os.pathsep):
        if p:
            dp = Path(p)
            if dp.is_dir():
                search_dirs.append(dp)

    queue = list(binaries)
    seen_bins: set[Path] = set()
    copied: list[str] = []
    copied_names: set[str] = set()

    while queue:
        cur = queue.pop(0)
        if cur in seen_bins or not cur.is_file():
            continue
        seen_bins.add(cur)
        proc = subprocess.run([objdump, "-p", str(cur)], capture_output=True, text=True)
        if proc.returncode != 0:
            continue
        for m in re.finditer(r"DLL Name:\s+(\S+)", proc.stdout):
            dll = m.group(1)
            low = dll.lower()
            if low in WIN_SYSTEM_DLLS or low.startswith("api-ms-win-") or low.startswith("ext-ms-win-"):
                continue
            if low in copied_names:
                continue
            for sd in search_dirs:
                cand = sd / dll
                if cand.is_file():
                    shutil.copy2(cand, out_bin_dir / cand.name)
                    copied_names.add(low)
                    copied.append(cand.name)
                    queue.append(cand)
                    break
    return copied


def is_linux_system_so(name: str) -> bool:
    low = name.lower()
    return any(low.startswith(pref) for pref in LINUX_SYSTEM_SO_PREFIXES)


def bundle_linux_libs(binaries: list[Path], out_lib_dir: Path, extra_env: dict[str, str] | None = None) -> list[str]:
    ldd = shutil.which("ldd")
    if not ldd:
        return []
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)

    copied: list[str] = []
    copied_names: set[str] = set()
    for bin_path in binaries:
        if not bin_path.is_file():
            continue
        proc = subprocess.run([ldd, str(bin_path)], capture_output=True, text=True, env=env)
        if proc.returncode != 0:
            continue
        for line in proc.stdout.splitlines():
            m = re.match(r"^\s*(\S+)\s+=>\s+(\S+)\s+\(0x", line)
            if not m:
                continue
            soname, target = m.group(1), m.group(2)
            if target == "not" or is_linux_system_so(soname):
                continue
            src = Path(target)
            if not src.is_file():
                continue
            if soname not in copied_names:
                out_lib_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out_lib_dir / soname, follow_symlinks=True)
                copied_names.add(soname)
                copied.append(soname)

    patchelf = shutil.which("patchelf")
    if patchelf and copied:
        for bin_path in binaries:
            if bin_path.is_file():
                rpath = "$ORIGIN/lib" if bin_path.parent != out_lib_dir.parent / "bin" else "$ORIGIN/../lib:$ORIGIN/lib"
                subprocess.run([patchelf, "--set-rpath", rpath, str(bin_path)], capture_output=True)
        for lib_file in out_lib_dir.glob("*.so*"):
            subprocess.run([patchelf, "--set-rpath", "$ORIGIN", str(lib_file)], capture_output=True)

    return copied


def copy_tree_filtered(src: Path, dst: Path, skip_names: set[str] | None = None,
                       skip_suffixes: tuple[str, ...] = ()) -> int:
    count = 0
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        if item.is_dir():
            (dst / rel).mkdir(parents=True, exist_ok=True)
            continue
        if skip_names and item.name in skip_names:
            continue
        if skip_suffixes and item.name.endswith(skip_suffixes):
            continue
        out_file = dst / rel
        out_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, out_file)
        count += 1
    return count


def main() -> int:
    is_win = platform.system() == "Windows"
    exe_ext = ".exe" if is_win else ""
    arch = platform.machine().lower()
    os_slug = "win" if is_win else "linux"

    ap = argparse.ArgumentParser(description="Package a private portable Seto-static / Tagforce distribution.")
    ap.add_argument("--tf1-iso", help="Path to TF1.iso (auto-detected if omitted)")
    ap.add_argument("--no-iso", action="store_true", help="Do not copy TF1.iso into the portable package")
    ap.add_argument("--hd-tex-dir", help="Optional HD texture pack folder to copy into data/hd_textures")
    ap.add_argument("--build-dir", default=str(ROOT / "build"), help="Build directory containing reloc/flash0/gx_data/lang")
    ap.add_argument("--bin-dir", help="Directory containing Tagforce and Seto-static binaries (default: <build-dir>/out)")
    ap.add_argument("--out-dir", help="Destination folder (default: dist/Tagforce-portable-<os>-<arch>)")
    ap.add_argument("--archive", action="store_true", help="Also create a .zip (Windows) or .tar.gz (Linux) archive")
    ap.add_argument("--include-saves", action="store_true", help="Copy existing <build-dir>/ms saves into ms/")
    ap.add_argument("--lang", choices=["en", "pt-br"], help="Default language in portable launcher.ini")
    args = ap.parse_args()

    build_dir = Path(args.build_dir).resolve()
    bin_dir = Path(args.bin_dir).resolve() if args.bin_dir else (build_dir / "out")
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (ROOT / "dist" / f"Tagforce-portable-{os_slug}-{arch}")

    ini_cfg = load_ini(ROOT / "launcher.ini")

    launcher_bin = bin_dir / f"Tagforce{exe_ext}"
    engine_bin = bin_dir / f"Seto-static{exe_ext}"
    if not launcher_bin.is_file():
        raise FileNotFoundError(f"Missing launcher binary: {launcher_bin}")
    if not engine_bin.is_file():
        raise FileNotFoundError(f"Missing engine binary: {engine_bin}")

    elf_src = build_dir / "reloc" / "elf"
    flash0_src = build_dir / "flash0"
    gx_src = build_dir / "gx_data"
    lang_src = build_dir / "lang" / "pt-br"

    if not (elf_src / "eboot-reloc.elf").is_file():
        raise FileNotFoundError(f"Missing {elf_src / 'eboot-reloc.elf'}")
    for prx in REQUIRED_PRXS:
        if not (elf_src / prx).is_file():
            raise FileNotFoundError(f"Missing required PRX: {elf_src / prx}")
    if not (flash0_src / "font" / "ltn0.pgf").is_file():
        raise FileNotFoundError(f"Missing flash0 fonts under {flash0_src}")

    iso_src: Path | None = None
    if not args.no_iso:
        iso_src = detect_tf1_iso(args.tf1_iso, ini_cfg)
        if not iso_src:
            raise FileNotFoundError("TF1.iso not found. Pass --tf1-iso <path> or --no-iso.")

    hd_src: Path | None = None
    if args.hd_tex_dir:
        hd_src = Path(args.hd_tex_dir).resolve()
        if not hd_src.is_dir():
            raise FileNotFoundError(f"HD texture folder not found: {hd_src}")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_bin = out_dir / "bin"
    out_bin.mkdir(parents=True, exist_ok=True)
    out_data = out_dir / "data"
    out_data.mkdir(parents=True, exist_ok=True)

    dst_launcher = out_dir / launcher_bin.name
    dst_engine = out_bin / engine_bin.name
    shutil.copy2(launcher_bin, dst_launcher)
    shutil.copy2(engine_bin, dst_engine)

    if is_win:
        dlls = bundle_windows_dlls([dst_launcher, dst_engine], out_bin)
        print(f"Bundled Windows DLLs ({len(dlls)}): {', '.join(dlls) if dlls else 'none'}")
    else:
        extra_env: dict[str, str] = {}
        sysroot_lib = ROOT / "build" / "linux-arm64" / "sysroot" / "usr" / "lib" / "aarch64-linux-gnu"
        if sysroot_lib.is_dir():
            cur_ld = os.environ.get("LD_LIBRARY_PATH", "")
            extra_env["LD_LIBRARY_PATH"] = f"{sysroot_lib}:{sysroot_lib / 'pulseaudio'}:{cur_ld}".rstrip(":")
        sos = bundle_linux_libs([dst_launcher, dst_engine], out_dir / "lib", extra_env=extra_env)
        print(f"Bundled Linux shared libs ({len(sos)}): {', '.join(sos) if sos else 'none'}")

    n_elf = copy_tree_filtered(elf_src, out_data / "reloc" / "elf")
    n_flash = copy_tree_filtered(flash0_src, out_data / "flash0")
    n_gx = copy_tree_filtered(
        gx_src,
        out_data / "gx_data",
        skip_names={"tf3_BOOT.BIN"},
        skip_suffixes=(".h",),
    ) if gx_src.is_dir() else 0
    n_lang = copy_tree_filtered(
        lang_src,
        out_data / "lang" / "pt-br",
        skip_names={".complete.json"},
    ) if lang_src.is_dir() else 0

    print(f"Copied data: {n_elf} elfs, {n_flash} flash0 files, {n_gx} gx_data files, {n_lang} pt-br files")

    if iso_src:
        print(f"Copying ISO: {iso_src} -> {out_data / 'TF1.iso'}")
        shutil.copy2(iso_src, out_data / "TF1.iso")

    if hd_src:
        n_hd = copy_tree_filtered(hd_src, out_data / "hd_textures")
        print(f"Copied HD textures: {n_hd} files")

    ms_dst = out_dir / "ms"
    ms_src = build_dir / "ms"
    if args.include_saves and ms_src.is_dir():
        copy_tree_filtered(ms_src, ms_dst)
    else:
        ms_dst.mkdir(parents=True, exist_ok=True)

    default_lang = args.lang or ini_cfg.get("lang") or ("pt-br" if n_lang > 0 else "en")
    if default_lang == "pt-br" and n_lang == 0:
        default_lang = "en"

    portable_ini = [
        f"scale={ini_cfg.get('scale', '2')}",
        f"render_scale={ini_cfg.get('render_scale', 'auto')}",
        f"msaa={ini_cfg.get('msaa', '0')}",
        f"anisotropy={ini_cfg.get('anisotropy', '0')}",
        f"filter={ini_cfg.get('filter', '0')}",
        f"post_filter={ini_cfg.get('post_filter', '0')}",
        "present=ged",
        f"lang={default_lang}",
        f"jp_voice={ini_cfg.get('jp_voice', '0')}",
        f"iso={'data/TF1.iso' if iso_src else ''}",
        "eboot=data/reloc/elf/eboot-reloc.elf",
        "flash0=data/flash0",
        f"hd_tex_dir={'data/hd_textures' if hd_src else ''}",
        f"server={ini_cfg.get('server', '')}",
        f"nickname={ini_cfg.get('nickname', '')}",
    ]
    (out_dir / "launcher.ini").write_text("\n".join(portable_ini) + "\n", encoding="utf-8")

    check_env = os.environ.copy()
    lib_dir = out_dir / "lib"
    if not is_win and lib_dir.is_dir():
        cur_ld = check_env.get("LD_LIBRARY_PATH", "")
        check_env["LD_LIBRARY_PATH"] = f"{lib_dir}:{cur_ld}".rstrip(":")
    proc = subprocess.run([str(dst_launcher), "--check"], capture_output=True, text=True, env=check_env)
    print("--- Tagforce --check ---")
    print(proc.stdout.strip())
    if proc.stderr.strip():
        print(proc.stderr.strip(), file=sys.stderr)
    if iso_src and proc.returncode != 0:
        raise RuntimeError(f"{dst_launcher} --check failed with exit code {proc.returncode}")

    if args.archive:
        if is_win:
            arc_path = out_dir.with_suffix(".zip")
            with zipfile.ZipFile(arc_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for item in out_dir.rglob("*"):
                    if item.is_file():
                        zf.write(item, item.relative_to(out_dir.parent))
            print(f"Archive created: {arc_path}")
        else:
            arc_path = Path(str(out_dir) + ".tar.gz")
            with tarfile.open(arc_path, "w:gz") as tf:
                tf.add(out_dir, arcname=out_dir.name)
            print(f"Archive created: {arc_path}")

    print(f"Portable package ready at: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
