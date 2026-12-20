#!/usr/bin/env python3
"""GeneKin 自包含桌面运行环境打包脚本（macOS arm64/x64 & Windows x64）。

将独立可移植 Python 3.12 运行时、后端依赖（含 pyhmmer）、精选核心生信二进制
（MAFFT / NCBI BLAST+ / DIAMOND / FastTree 2 / IQ-TREE）、示范数据集与
第三方开源许可证清单整理至 apps/desktop/src-tauri/resources/，并在打包前
完成 Mach-O 动态库相对路径修复、宿主机路径泄漏检查、ad-hoc 签名与双哈希登记。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "apps" / "desktop" / "src-tauri" / "resources"

# 跳过标准库测试与 GUI 模块，减少安装包体积且不影响无头后端/Matplotlib Agg
PYTHON_SKIP_TOP_SUBDIRS = {
    "include",
    "share",
}
PYTHON_STDLIB_SKIP_DIRS = {
    "test",
    "tests",
    "idlelib",
    "tkinter",
    "turtledemo",
    "ensurepip",
}

# Windows 官方原生二进制下载地址（供 windows-x64 自动化构建使用）
WINDOWS_TOOL_URLS: dict[str, str] = {
    "blast_plus": "https://ftp.ncbi.nlm.nih.gov/blast/executables/blast+/2.16.0/ncbi-blast-2.16.0+-x64-win64.tar.gz",
    "diamond": "https://github.com/bbuchfink/diamond/releases/download/v2.1.10/diamond-windows.zip",
    "fasttree": "https://morgannprice.github.io/fasttree/FastTree.exe",
    "iqtree": "https://github.com/iqtree/iqtree2/releases/download/v2.3.6/iqtree-2.3.6-Windows.zip",
    "mafft": "https://mafft.cbrc.jp/alignment/software/mafft-7.526-win64-signed.zip",
}

BLAST_CORE_TOOLS = ("makeblastdb", "blastp", "tblastn", "rpsblast")

MACOS_SEARCH_DIRS = (
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
    Path.home() / "miniforge3" / "envs" / "blast" / "bin",
    Path.home() / "miniforge3" / "envs" / "bioinftools" / "bin",
    Path.home() / "miniforge3" / "envs" / "biopytools" / "bin",
)

FORBIDDEN_MACHO_PREFIXES = (
    "/opt/homebrew/",
    "/usr/local/",
    "/Users/",
    "/home/",
)


def compute_hashes(path: Path) -> dict[str, str]:
    """计算单个文件的 MD5 与 SHA-256 双哈希。"""
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            md5.update(chunk)
            sha256.update(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def run_cmd(cmd: list[str], *, env: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    """运行外部命令并在失败时抛出清晰错误。"""
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def find_uv() -> str:
    """定位 uv 可执行文件。"""
    found = shutil.which("uv")
    if found:
        return found
    for cand in (Path.home() / ".local" / "bin" / "uv", Path("/opt/homebrew/bin/uv")):
        if cand.is_file():
            return str(cand)
    raise RuntimeError("uv executable not found; install uv before running prepare_bundle.py.")


def resolve_standalone_python_root(python_version: str) -> Path:
    """通过 uv 查找 python-build-standalone 独立 Python 安装根目录。"""
    uv = find_uv()
    proc = run_cmd([uv, "python", "find", "--managed-python", python_version], check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        run_cmd([uv, "python", "install", python_version])
        proc = run_cmd([uv, "python", "find", "--managed-python", python_version])
    py_exe = Path(proc.stdout.strip()).resolve()
    if os.name == "nt":
        # Windows: <root>/python.exe
        return py_exe.parent
    # macOS/Linux: <root>/bin/python3.12
    return py_exe.parent.parent


def copy_standalone_python(src_root: Path, dst_root: Path) -> Path:
    """复制独立 Python 运行时（剥离测试集与 GUI 冗余目录）并返回目标可执行路径。"""
    dst_root.mkdir(parents=True, exist_ok=True)
    for item in src_root.iterdir():
        if item.name in PYTHON_SKIP_TOP_SUBDIRS:
            continue
        target = dst_root / item.name
        if item.is_symlink():
            link_target = os.readlink(item)
            if os.path.isabs(link_target):
                resolved = item.resolve()
                if resolved.is_dir():
                    shutil.copytree(resolved, target, symlinks=True)
                else:
                    shutil.copy2(resolved, target)
            else:
                os.symlink(link_target, target)
        elif item.is_dir():
            if item.name == "lib":
                _copy_python_lib(item, target)
            else:
                shutil.copytree(item, target, symlinks=True)
        else:
            shutil.copy2(item, target)

    if os.name == "nt":
        py_bin = dst_root / "python.exe"
    else:
        candidates = (
            dst_root / "bin" / "python3.12",
            dst_root / "bin" / "python3",
            dst_root / "bin" / "python",
        )
        py_bin = next((c for c in candidates if c.is_file()), candidates[0])
    if not py_bin.is_file():
        raise RuntimeError(f"Bundled Python executable missing after copy: {py_bin}")
    return py_bin


def _copy_python_lib(src_lib: Path, dst_lib: Path) -> None:
    dst_lib.mkdir(parents=True, exist_ok=True)
    for item in src_lib.iterdir():
        if item.name.startswith(("tcl", "tk", "itcl", "tdbc", "thread")):
            continue
        target = dst_lib / item.name
        if item.is_symlink():
            link_target = os.readlink(item)
            if os.path.isabs(link_target):
                shutil.copy2(item.resolve(), target)
            else:
                os.symlink(link_target, target)
        elif item.is_dir() and item.name.startswith("python3."):
            def _ignore(dirpath: str, names: list[str]) -> set[str]:
                p = Path(dirpath)
                ignored: set[str] = set()
                if p == item:
                    ignored.update(n for n in names if n in PYTHON_STDLIB_SKIP_DIRS)
                    if "EXTERNALLY-MANAGED" in names:
                        ignored.add("EXTERNALLY-MANAGED")
                if "__pycache__" in names:
                    ignored.add("__pycache__")
                return ignored

            shutil.copytree(item, target, symlinks=True, ignore=_ignore)
        elif item.is_dir():
            shutil.copytree(item, target, symlinks=True)
        else:
            shutil.copy2(item, target)


def install_backend_into_python(py_bin: Path) -> None:
    """使用 uv pip 将 GeneKin 后端与全部依赖安装到独立 Python（非 editable）。"""
    uv = find_uv()
    backend_dir = REPO_ROOT / "backend"
    run_cmd(
        [
            uv,
            "pip",
            "install",
            "--python",
            str(py_bin),
            "--break-system-packages",
            "--reinstall-package",
            "genekin-backend",
            "--no-compile",
            str(backend_dir),
        ]
    )


def _locate_macos_tool(candidates: tuple[str, ...]) -> Path:
    for name in candidates:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()
        for d in MACOS_SEARCH_DIRS:
            cand = d / name
            if cand.is_file():
                return cand.resolve()
    raise RuntimeError(f"Required macOS binary not found on host: {candidates}")


def _is_macho(path: Path) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with path.open("rb") as fh:
            magic = fh.read(4)
    except OSError:
        return False
    return magic in (
        b"\xcf\xfa\xed\xfe",  # MH_MAGIC_64
        b"\xfe\xed\xfa\xcf",  # MH_CIGAM_64
        b"\xca\xfe\xba\xbe",  # FAT_MAGIC
        b"\xbe\xba\xfe\xca",  # FAT_CIGAM
    )


def _get_otool_deps(path: Path) -> list[str]:
    proc = run_cmd(["otool", "-L", str(path)])
    deps: list[str] = []
    for line in proc.stdout.splitlines()[1:]:
        m = re.match(r"^\s+(\S+)\s+\(", line)
        if m:
            deps.append(m.group(1))
    return deps


def _get_rpaths(path: Path) -> list[str]:
    proc = run_cmd(["otool", "-l", str(path)])
    lines = proc.stdout.splitlines()
    rpaths: list[str] = []
    for i, line in enumerate(lines):
        if "cmd LC_RPATH" in line:
            for j in range(i + 1, min(i + 5, len(lines))):
                m = re.match(r"^\s+path\s+(.+?)\s+\(offset", lines[j])
                if m:
                    rpaths.append(m.group(1))
                    break
    return rpaths


def _make_writable(path: Path) -> None:
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IWUSR)


def _codesign_adhoc(path: Path) -> None:
    run_cmd(["codesign", "--force", "--sign", "-", str(path)])


def _bundle_macos_macho_with_deps(
    src_bin: Path,
    dst_bin: Path,
    lib_dir: Path,
    *,
    relative_lib_ref: str = "@executable_path/../lib",
) -> None:
    """复制 Mach-O 二进制，自动收拢非系统动态库、剥离宿主机 rpath 并重做 ad-hoc 签名。"""
    shutil.copy2(src_bin, dst_bin)
    _make_writable(dst_bin)
    dst_bin.chmod(dst_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    src_lib_dir = src_bin.parent.parent / "lib"
    modified = False

    # 1. 清理指向宿主机绝对路径的 LC_RPATH
    rpaths = _get_rpaths(dst_bin)
    has_rel_rpath = False
    for rp in rpaths:
        if rp.startswith(("@loader_path", "@executable_path")):
            has_rel_rpath = True
        elif rp.startswith(FORBIDDEN_MACHO_PREFIXES):
            run_cmd(["install_name_tool", "-delete_rpath", rp, str(dst_bin)])
            modified = True

    # 2. 处理动态库依赖
    deps = _get_otool_deps(dst_bin)
    needs_rpath = False
    for dep in deps:
        if dep.startswith(("/usr/lib/", "/System/Library/")):
            continue
        if dep.startswith("@rpath/"):
            needs_rpath = True
            lib_name = dep.split("/", 1)[1]
            src_lib = src_lib_dir / lib_name
            if not src_lib.is_file():
                raise RuntimeError(f"Cannot locate @rpath dylib '{lib_name}' for {src_bin} in {src_lib_dir}")
            dst_lib = lib_dir / lib_name
            if not dst_lib.exists():
                _copy_and_fix_dylib(src_lib.resolve(), dst_lib, lib_name)
        elif dep.startswith(FORBIDDEN_MACHO_PREFIXES):
            src_lib = Path(dep).resolve()
            if not src_lib.is_file():
                raise RuntimeError(f"Referenced dylib missing: {dep} (for {src_bin})")
            lib_name = Path(dep).name
            dst_lib = lib_dir / lib_name
            if not dst_lib.exists():
                _copy_and_fix_dylib(src_lib, dst_lib, lib_name)
            run_cmd(
                [
                    "install_name_tool",
                    "-change",
                    dep,
                    f"{relative_lib_ref}/{lib_name}",
                    str(dst_bin),
                ]
            )
            modified = True

    if needs_rpath and not has_rel_rpath:
        run_cmd(["install_name_tool", "-add_rpath", "@loader_path/../lib", str(dst_bin)])
        modified = True

    if modified:
        _codesign_adhoc(dst_bin)


def _copy_and_fix_dylib(src_lib: Path, dst_lib: Path, install_basename: str) -> None:
    """复制单个动态库并重写其 install_name，保证零宿主机路径依赖。"""
    shutil.copy2(src_lib, dst_lib)
    _make_writable(dst_lib)
    run_cmd(["install_name_tool", "-id", f"@rpath/{install_basename}", str(dst_lib)])
    for dep in _get_otool_deps(dst_lib):
        if dep.startswith(("/usr/lib/", "/System/Library/", "@rpath/", "@loader_path/", "@executable_path/")):
            continue
        if dep.startswith(FORBIDDEN_MACHO_PREFIXES):
            nested_name = Path(dep).name
            nested_dst = dst_lib.parent / nested_name
            if not nested_dst.exists():
                _copy_and_fix_dylib(Path(dep).resolve(), nested_dst, nested_name)
            run_cmd(["install_name_tool", "-change", dep, f"@loader_path/{nested_name}", str(dst_lib)])
    _codesign_adhoc(dst_lib)


def _bundle_macos_mafft(src_mafft: Path, bin_dir: Path, libexec_dir: Path, lib_dir: Path) -> Path:
    """打包可重定位的 MAFFT（主脚本 + libexec/mafft 全部子二进制）。"""
    text = src_mafft.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^\s*prefix=(/[^\s\"']+)", text, flags=re.MULTILINE)
    if not m:
        raise RuntimeError(f"Could not locate absolute MAFFT prefix=/... line in {src_mafft}")
    raw_prefix = m.group(1).strip()
    src_libexec = Path(raw_prefix)
    if not src_libexec.is_dir():
        raise RuntimeError(f"MAFFT libexec directory not found: {src_libexec}")

    dst_libexec = libexec_dir / "mafft"
    dst_libexec.mkdir(parents=True, exist_ok=True)
    for item in src_libexec.iterdir():
        dst_item = dst_libexec / item.name
        if item.is_dir():
            shutil.copytree(item, dst_item, symlinks=True, dirs_exist_ok=True)
        elif _is_macho(item.resolve()):
            _bundle_macos_macho_with_deps(
                item.resolve(),
                dst_item,
                lib_dir,
                relative_lib_ref="@executable_path/../../lib",
            )
        else:
            shutil.copy2(item.resolve(), dst_item)

    patched_text = re.sub(
        r"^(\s*)prefix=/[^\s\"']+$",
        r'\1prefix="$(cd "$(dirname "$0")/.." && pwd)/libexec/mafft"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    dst_mafft = bin_dir / "mafft"
    dst_mafft.write_text(patched_text, encoding="utf-8", newline="\n")
    dst_mafft.chmod(0o755)
    return dst_mafft


def _sanitize_macos_python_macho(py_root: Path) -> None:
    """清理独立 Python 及第三方 wheel 中残留的宿主机/CI 构建机 install_name 与 rpath。"""
    for path in sorted(py_root.rglob("*")):
        if not _is_macho(path):
            continue
        modified = False
        if path.suffix == ".dylib":
            deps = _get_otool_deps(path)
            if deps and deps[0].startswith(FORBIDDEN_MACHO_PREFIXES):
                _make_writable(path)
                run_cmd(["install_name_tool", "-id", f"@rpath/{path.name}", str(path)])
                modified = True
        for rp in _get_rpaths(path):
            if rp.startswith(FORBIDDEN_MACHO_PREFIXES):
                _make_writable(path)
                run_cmd(["install_name_tool", "-delete_rpath", rp, str(path)])
                modified = True
        if modified:
            _codesign_adhoc(path)


def verify_macos_no_host_leaks(root: Path) -> list[str]:
    """全量扫描 Mach-O 文件，确认零宿主机绝对路径依赖或 rpath 泄漏。"""
    violations: list[str] = []
    for path in sorted(root.rglob("*")):
        if not _is_macho(path):
            continue
        for dep in _get_otool_deps(path):
            if dep.startswith(FORBIDDEN_MACHO_PREFIXES):
                violations.append(f"DEP LEAK: {path.relative_to(root)} -> {dep}")
        for rp in _get_rpaths(path):
            if rp.startswith(FORBIDDEN_MACHO_PREFIXES):
                violations.append(f"RPATH LEAK: {path.relative_to(root)} -> {rp}")
    return violations


def stage_macos_tools(output_dir: Path) -> list[dict[str, Any]]:
    """收集并修复 macOS 精选核心生信二进制。"""
    bin_dir = output_dir / "bin"
    lib_dir = output_dir / "lib"
    libexec_dir = output_dir / "libexec"
    bin_dir.mkdir(parents=True, exist_ok=True)
    lib_dir.mkdir(parents=True, exist_ok=True)
    libexec_dir.mkdir(parents=True, exist_ok=True)

    staged: list[dict[str, Any]] = []

    # 1. BLAST+ 核心 4 件套（绿区）
    for tool in BLAST_CORE_TOOLS:
        src = _locate_macos_tool((tool,))
        dst = bin_dir / tool
        _bundle_macos_macho_with_deps(src, dst, lib_dir)
        staged.append(
            {
                "tool_id": tool,
                "license_zone": "green",
                "spdx_license": "Public-Domain",
                "relative_path": str(dst.relative_to(output_dir)),
                "size_bytes": dst.stat().st_size,
                **compute_hashes(dst),
            }
        )

    # 2. MAFFT（绿区）
    src_mafft = _locate_macos_tool(("mafft",))
    dst_mafft = _bundle_macos_mafft(src_mafft, bin_dir, libexec_dir, lib_dir)
    staged.append(
        {
            "tool_id": "mafft",
            "license_zone": "green",
            "spdx_license": "BSD-3-Clause",
            "relative_path": str(dst_mafft.relative_to(output_dir)),
            "size_bytes": dst_mafft.stat().st_size,
            **compute_hashes(dst_mafft),
        }
    )

    # 3. DIAMOND（黄区 GPL-3.0，独立子进程调用）
    src_diamond = _locate_macos_tool(("diamond",))
    dst_diamond = bin_dir / "diamond"
    _bundle_macos_macho_with_deps(src_diamond, dst_diamond, lib_dir)
    staged.append(
        {
            "tool_id": "diamond",
            "license_zone": "yellow",
            "spdx_license": "GPL-3.0-or-later",
            "relative_path": str(dst_diamond.relative_to(output_dir)),
            "size_bytes": dst_diamond.stat().st_size,
            **compute_hashes(dst_diamond),
        }
    )

    # 4. FastTree 2（黄区 GPL-2.0，独立子进程调用）
    src_fasttree = _locate_macos_tool(("FastTree", "fasttree"))
    dst_fasttree = bin_dir / "FastTree"
    _bundle_macos_macho_with_deps(src_fasttree, dst_fasttree, lib_dir)
    staged.append(
        {
            "tool_id": "fasttree",
            "license_zone": "yellow",
            "spdx_license": "GPL-2.0-or-later",
            "relative_path": str(dst_fasttree.relative_to(output_dir)),
            "size_bytes": dst_fasttree.stat().st_size,
            **compute_hashes(dst_fasttree),
        }
    )

    # 5. IQ-TREE 2/3（黄区 GPL-2.0，独立子进程调用）
    src_iqtree = _locate_macos_tool(("iqtree3", "iqtree2", "iqtree"))
    dst_iqtree = bin_dir / src_iqtree.name
    _bundle_macos_macho_with_deps(src_iqtree, dst_iqtree, lib_dir)
    staged.append(
        {
            "tool_id": "iqtree",
            "license_zone": "yellow",
            "spdx_license": "GPL-2.0-or-later",
            "relative_path": str(dst_iqtree.relative_to(output_dir)),
            "size_bytes": dst_iqtree.stat().st_size,
            **compute_hashes(dst_iqtree),
        }
    )

    return staged


def _download_file(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.is_file():
        urllib.request.urlretrieve(url, dest)
    return dest


def stage_windows_tools(output_dir: Path, cache_dir: Path) -> list[dict[str, Any]]:
    """下载并整理 Windows x64 官方原生可执行文件（用于 GitHub Actions / Windows 构建机）。"""
    bin_dir = output_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    staged: list[dict[str, Any]] = []

    # 1. NCBI BLAST+ win64
    blast_tgz = _download_file(WINDOWS_TOOL_URLS["blast_plus"], cache_dir / "ncbi-blast-win64.tar.gz")
    with tarfile.open(blast_tgz, "r:gz") as tf:
        for member in tf.getmembers():
            base = Path(member.name).name
            if base.lower() in {f"{t}.exe" for t in BLAST_CORE_TOOLS} or base.lower().endswith(".dll"):
                extracted = tf.extractfile(member)
                if extracted is not None:
                    dst = bin_dir / base
                    dst.write_bytes(extracted.read())
    for tool in BLAST_CORE_TOOLS:
        dst = bin_dir / f"{tool}.exe"
        if not dst.is_file():
            raise RuntimeError(f"Expected Windows BLAST+ binary missing: {dst}")
        staged.append(
            {
                "tool_id": tool,
                "license_zone": "green",
                "spdx_license": "Public-Domain",
                "relative_path": str(dst.relative_to(output_dir)),
                "size_bytes": dst.stat().st_size,
                **compute_hashes(dst),
            }
        )

    # 2. DIAMOND win64
    diamond_zip = _download_file(WINDOWS_TOOL_URLS["diamond"], cache_dir / "diamond-windows.zip")
    with zipfile.ZipFile(diamond_zip) as zf:
        for name in zf.namelist():
            if name.lower().endswith("diamond.exe"):
                dst = bin_dir / "diamond.exe"
                dst.write_bytes(zf.read(name))
                staged.append(
                    {
                        "tool_id": "diamond",
                        "license_zone": "yellow",
                        "spdx_license": "GPL-3.0-or-later",
                        "relative_path": str(dst.relative_to(output_dir)),
                        "size_bytes": dst.stat().st_size,
                        **compute_hashes(dst),
                    }
                )
                break

    # 3. FastTree 2 win64
    ft_exe = _download_file(WINDOWS_TOOL_URLS["fasttree"], bin_dir / "FastTree.exe")
    staged.append(
        {
            "tool_id": "fasttree",
            "license_zone": "yellow",
            "spdx_license": "GPL-2.0-or-later",
            "relative_path": str(ft_exe.relative_to(output_dir)),
            "size_bytes": ft_exe.stat().st_size,
            **compute_hashes(ft_exe),
        }
    )

    # 4. IQ-TREE 2 win64
    iq_zip = _download_file(WINDOWS_TOOL_URLS["iqtree"], cache_dir / "iqtree-windows.zip")
    with zipfile.ZipFile(iq_zip) as zf:
        for name in zf.namelist():
            base = Path(name).name
            if base.lower() in ("iqtree2.exe", "iqtree3.exe", "iqtree.exe"):
                dst = bin_dir / base
                dst.write_bytes(zf.read(name))
                staged.append(
                    {
                        "tool_id": "iqtree",
                        "license_zone": "yellow",
                        "spdx_license": "GPL-2.0-or-later",
                        "relative_path": str(dst.relative_to(output_dir)),
                        "size_bytes": dst.stat().st_size,
                        **compute_hashes(dst),
                    }
                )
                break

    # 5. MAFFT win64
    mafft_zip = _download_file(WINDOWS_TOOL_URLS["mafft"], cache_dir / "mafft-win64.zip")
    mafft_root = output_dir / "libexec" / "mafft-win"
    mafft_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(mafft_zip) as zf:
        zf.extractall(mafft_root)
    mafft_bats = list(mafft_root.rglob("mafft.bat"))
    if not mafft_bats:
        raise RuntimeError("mafft.bat not found inside downloaded Windows MAFFT archive.")
    rel_bat = os.path.relpath(mafft_bats[0], bin_dir)
    wrapper_bat = bin_dir / "mafft.bat"
    wrapper_bat.write_text(f'@echo off\r\ncall "%~dp0{rel_bat}" %*\r\n', encoding="utf-8")
    staged.append(
        {
            "tool_id": "mafft",
            "license_zone": "green",
            "spdx_license": "BSD-3-Clause",
            "relative_path": str(wrapper_bat.relative_to(output_dir)),
            "size_bytes": wrapper_bat.stat().st_size,
            **compute_hashes(wrapper_bat),
        }
    )

    return staged


def stage_examples(output_dir: Path) -> None:
    """打包轻量级拟南芥 WRKY 示范集与 27 份泛基因组清单。"""
    dst_examples = output_dir / "examples"
    shutil.copytree(
        REPO_ROOT / "examples" / "atwrky_tair10",
        dst_examples / "atwrky_tair10",
        dirs_exist_ok=True,
    )
    pan_dst = dst_examples / "at_pangenome_27"
    pan_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        REPO_ROOT / "examples" / "at_pangenome_27" / "manifest_27_accessions.tsv",
        pan_dst / "manifest_27_accessions.tsv",
    )


def write_licenses_and_manifest(
    output_dir: Path,
    target_platform: str,
    python_version: str,
    staged_tools: list[dict[str, Any]],
) -> None:
    """生成第三方开源许可证合规文件与双哈希清单。"""
    lic_dir = output_dir / "THIRD_PARTY_LICENSES"
    lic_dir.mkdir(parents=True, exist_ok=True)

    notice = f"""# GeneKin Third-Party Software Licenses & Source Notice

Generated: {datetime.now().strftime("%Y-%m-%d %H:%M")}
Target Platform: {target_platform}
Bundled Python: {python_version} (python-build-standalone, PSF-2.0)

GeneKin enforces a strict 3-tier open-source license isolation boundary:

## 1. Green Zone (Permissive / Public Domain — Bundled)
- **pyhmmer** (BSD-3-Clause): https://github.com/althonos/pyhmmer
- **Biopython** (Biopython License / BSD-3-Clause): https://github.com/biopython/biopython
- **FastAPI / Uvicorn / Pydantic / Matplotlib / OpenPyXL** (MIT / BSD / PSF): PyPI official releases
- **NCBI BLAST+ (`makeblastdb`, `blastp`, `tblastn`, `rpsblast`)** (Public Domain): https://ftp.ncbi.nlm.nih.gov/blast/executables/blast+/
- **MAFFT** (BSD-3-Clause): https://mafft.cbrc.jp/alignment/software/

## 2. Yellow Zone (GPL Copyleft — Isolated Independent Subprocess CLI Only)
These tools are NEVER statically linked or imported in-process. GeneKin invokes their unmodified standalone executables strictly as isolated external subprocesses via standard CLI arguments and file I/O:
- **DIAMOND** (GPL-3.0-or-later): https://github.com/bbuchfink/diamond
- **FastTree 2** (GPL-2.0-or-later): https://morgannprice.github.io/fasttree/
- **IQ-TREE 2/3** (GPL-2.0-or-later): https://github.com/iqtree/iqtree2

## 3. Red Zone (Excluded — Never Bundled)
`MEME Suite`, `KaKs_Calculator 3.0`, `PlantCARE`, `WoLF PSORT`, `TargetP 2.0`, and `psRNATarget` are NOT bundled in GeneKin installers.
"""
    (lic_dir / "NOTICE.md").write_text(notice, encoding="utf-8", newline="\n")

    manifest = {
        "schema_version": "1.0",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "platform": target_platform,
        "python_version": python_version,
        "bundled_tools": staged_tools,
    }
    (output_dir / "BUNDLE_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def run_clean_path_smoke_test(output_dir: Path, py_bin: Path) -> None:
    """在剥离宿主机 PATH 的极简环境下实测内置 Python 与全部内置生信工具。"""
    clean_env = {
        "HOME": os.environ.get("HOME", str(Path.home())),
        "USERPROFILE": os.environ.get("USERPROFILE", str(Path.home())),
        "PATH": "/usr/bin:/bin" if os.name != "nt" else r"C:\Windows\System32;C:\Windows",
        "GENEKIN_BUNDLED_BIN": str(output_dir / "bin"),
        "GENEKIN_EXAMPLES_DIR": str(output_dir / "examples"),
        "GENEKIN_RUNTIME_MODE": "bundled",
        "PYTHONNOUSERSITE": "1",
        "MPLBACKEND": "Agg",
    }
    if os.name == "nt":
        clean_env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")

    probe_code = (
        "import json, genekin, pyhmmer, matplotlib; "
        "from genekin.engine.tool_detector import detect_all_tools; "
        "tools = {t.tool_id: {'available': t.available, 'source': t.source, 'version': t.version} for t in detect_all_tools()}; "
        "required = ['hmmsearch', 'mafft', 'makeblastdb', 'blastp', 'tblastn', 'rpsblast', 'diamond', 'fasttree', 'iqtree']; "
        "missing = [k for k in required if not (tools.get(k, {}).get('available') and tools.get(k, {}).get('source') == 'bundled')]; "
        "print(json.dumps({'version': genekin.__version__, 'tools': tools, 'missing': missing}, ensure_ascii=False)); "
        "assert not missing, f'Missing bundled tools: {missing}'"
    )
    proc = run_cmd([str(py_bin), "-c", probe_code], env=clean_env)
    print("Clean-PATH bundled runtime smoke test PASSED:")
    print(proc.stdout.strip())


def parse_args() -> argparse.Namespace:
    default_plat = (
        "windows-x64"
        if sys.platform.startswith("win")
        else f"macos-{'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'}"
    )
    parser = argparse.ArgumentParser(description="Stage self-contained GeneKin desktop runtime resources.")
    parser.add_argument(
        "--platform",
        choices=("macos-arm64", "macos-x64", "windows-x64"),
        default=default_plat,
        help="Target desktop platform.",
    )
    parser.add_argument(
        "--python-version",
        default="3.12",
        help="Standalone Python version to bundle (default: 3.12).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Target Tauri resources directory.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=REPO_ROOT / "tmp" / "bundle_cache",
        help="Download cache directory for Windows official binaries.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse an already-copied runtime/python directory instead of failing if present.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir: Path = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    # 防止在未确认的情况下静默覆盖已有打包产物
    existing_subdirs = [
        name
        for name in ("runtime", "bin", "lib", "libexec", "examples")
        if (output_dir / name).exists()
    ]
    if existing_subdirs and not args.resume:
        raise RuntimeError(
            f"Target output dir {output_dir} already contains staged directories: {existing_subdirs}. "
            "Use a fresh --output-dir, pass --resume, or clean the previous staging folder manually."
        )

    print(f"[1/6] Locating standalone Python {args.python_version}...")
    py_src_root = resolve_standalone_python_root(args.python_version)
    print(f"      Source: {py_src_root}")

    dst_py_root = output_dir / "runtime" / "python"
    if args.resume and dst_py_root.is_dir():
        print("[2/6] Reusing existing relocatable Python runtime...")
        if os.name == "nt":
            py_bin = dst_py_root / "python.exe"
        else:
            py_bin = next(
                (
                    c
                    for c in (
                        dst_py_root / "bin" / "python3.12",
                        dst_py_root / "bin" / "python3",
                        dst_py_root / "bin" / "python",
                    )
                    if c.is_file()
                ),
                dst_py_root / "bin" / "python3.12",
            )
    else:
        print("[2/6] Copying relocatable Python runtime...")
        py_bin = copy_standalone_python(py_src_root, dst_py_root)
    print(f"      Bundled Python: {py_bin}")

    print("[3/6] Installing GeneKin backend & Python dependencies into bundled runtime...")
    install_backend_into_python(py_bin)

    print(f"[4/6] Staging core bioinformatics binaries for {args.platform}...")
    if args.platform.startswith("macos"):
        staged_tools = stage_macos_tools(output_dir)
        _sanitize_macos_python_macho(dst_py_root)
        leaks = verify_macos_no_host_leaks(output_dir)
        if leaks:
            raise RuntimeError("Mach-O host dependency leak detected:\n" + "\n".join(leaks))
        print("      Mach-O audit PASSED: 0 host-path leaks.")
    else:
        staged_tools = stage_windows_tools(output_dir, args.cache_dir.resolve())

    print("[5/6] Staging demo examples and third-party license manifest...")
    stage_examples(output_dir)
    write_licenses_and_manifest(output_dir, args.platform, args.python_version, staged_tools)

    print("[6/6] Running isolated clean-PATH smoke test...")
    run_clean_path_smoke_test(output_dir, py_bin)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
