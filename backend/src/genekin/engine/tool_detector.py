"""生信工具探测、真实版本采集与许可证三层合规登记。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

LicenseZone = Literal["green", "yellow", "red_byob"]
ToolSource = Literal["bundled", "system", "missing"]


class ToolInfo(BaseModel):
    """外部或内置工具探测结果。"""

    tool_id: str
    display_name: str
    license_zone: LicenseZone
    spdx_license: str
    invocation_mode: str
    available: bool
    executable: str | None = None
    version: str | None = None
    fallback_note: str = ""
    source: ToolSource = "missing"


@dataclass(frozen=True, slots=True)
class _ToolProbe:
    tool_id: str
    display_name: str
    candidates: tuple[str, ...]
    version_args: tuple[str, ...]
    license_zone: LicenseZone
    spdx_license: str
    invocation_mode: str
    fallback_note: str = ""


_EXTRA_SEARCH_DIRS: tuple[Path, ...] = (
    Path("/opt/homebrew/bin"),
    Path("/usr/local/bin"),
    Path.home() / "miniforge3" / "envs" / "blast" / "bin",
    Path.home() / "miniforge3" / "envs" / "bioinftools" / "bin",
    Path.home() / "miniforge3" / "envs" / "biopytools" / "bin",
)

_PROBES: tuple[_ToolProbe, ...] = (
    _ToolProbe(
        tool_id="hmmsearch",
        display_name="HMMER3 / pyhmmer",
        candidates=("hmmsearch",),
        version_args=("-h",),
        license_zone="green",
        spdx_license="BSD-3-Clause",
        invocation_mode="in_process_or_cli",
        fallback_note="Bundled in-process pyhmmer Cython engine (zero CLI required)",
    ),
    _ToolProbe(
        tool_id="diamond",
        display_name="DIAMOND",
        candidates=("diamond",),
        version_args=("version",),
        license_zone="yellow",
        spdx_license="GPL-3.0-or-later",
        invocation_mode="isolated_subprocess",
    ),
    _ToolProbe(
        tool_id="makeblastdb",
        display_name="NCBI BLAST+ (makeblastdb)",
        candidates=("makeblastdb",),
        version_args=("-version",),
        license_zone="green",
        spdx_license="Public-Domain",
        invocation_mode="cli",
    ),
    _ToolProbe(
        tool_id="blastp",
        display_name="NCBI BLAST+ (blastp)",
        candidates=("blastp",),
        version_args=("-version",),
        license_zone="green",
        spdx_license="Public-Domain",
        invocation_mode="cli",
    ),
    _ToolProbe(
        tool_id="tblastn",
        display_name="NCBI BLAST+ (tblastn)",
        candidates=("tblastn",),
        version_args=("-version",),
        license_zone="green",
        spdx_license="Public-Domain",
        invocation_mode="cli",
    ),
    _ToolProbe(
        tool_id="rpsblast",
        display_name="NCBI CDD (rpsblast+)",
        candidates=("rpsblast", "rpsblast+"),
        version_args=("-version",),
        license_zone="green",
        spdx_license="Public-Domain",
        invocation_mode="cli",
    ),
    _ToolProbe(
        tool_id="mafft",
        display_name="MAFFT",
        candidates=("mafft",),
        version_args=("--version",),
        license_zone="green",
        spdx_license="BSD-3-Clause",
        invocation_mode="cli",
    ),
    _ToolProbe(
        tool_id="trimal",
        display_name="trimAl",
        candidates=("trimal",),
        version_args=("--version",),
        license_zone="yellow",
        spdx_license="GPL-3.0-or-later",
        invocation_mode="isolated_subprocess",
        fallback_note="Built-in pure-Python gap/entropy trimmer used when trimAl is absent",
    ),
    _ToolProbe(
        tool_id="iqtree",
        display_name="IQ-TREE 2/3",
        candidates=("iqtree3", "iqtree2", "iqtree"),
        version_args=("--version",),
        license_zone="yellow",
        spdx_license="GPL-2.0-or-later",
        invocation_mode="isolated_subprocess",
    ),
    _ToolProbe(
        tool_id="fasttree",
        display_name="FastTree 2",
        candidates=("FastTree", "fasttree"),
        version_args=("-expert",),
        license_zone="yellow",
        spdx_license="GPL-2.0-or-later",
        invocation_mode="isolated_subprocess",
    ),
    _ToolProbe(
        tool_id="gffread",
        display_name="gffread",
        candidates=("gffread",),
        version_args=("--version",),
        license_zone="green",
        spdx_license="MIT",
        invocation_mode="cli",
        fallback_note="Built-in pure-Python canonical GFF3 parser available",
    ),
)


def get_bundled_bin_dir() -> Path | None:
    """定位随桌面安装包内置的生信工具二进制目录。"""
    env_dir = os.environ.get("GENEKIN_BUNDLED_BIN")
    if env_dir:
        p = Path(env_dir).expanduser()
        if p.is_dir():
            return p
    # 若以打包内置 Python 运行，自动探测 runtime/python 旁的 bin/
    exe = Path(sys.executable).resolve()
    for parent in exe.parents[:4]:
        cand = parent / "bin"
        if (parent / "runtime").is_dir() and cand.is_dir():
            return cand
    return None


def _candidate_filenames(name: str) -> tuple[str, ...]:
    if os.name == "nt":
        if name.lower().endswith((".exe", ".bat", ".cmd")):
            return (name,)
        return (f"{name}.exe", f"{name}.bat", f"{name}.cmd", name)
    return (name,)


def resolve_executable(candidates: tuple[str, ...]) -> tuple[str | None, ToolSource]:
    """按“内置二进制 → PATH → 常见生信目录”优先级查找可执行文件。"""
    bundled_dir = get_bundled_bin_dir()
    if bundled_dir is not None:
        for name in candidates:
            for fname in _candidate_filenames(name):
                cand = bundled_dir / fname
                if cand.is_file():
                    return str(cand), "bundled"
    for name in candidates:
        found = shutil.which(name)
        if found:
            if bundled_dir is not None:
                try:
                    Path(found).resolve().relative_to(bundled_dir.resolve())
                    return found, "bundled"
                except ValueError:
                    pass
            return found, "system"
        for extra_dir in _EXTRA_SEARCH_DIRS:
            for fname in _candidate_filenames(name):
                cand = extra_dir / fname
                if cand.is_file():
                    return str(cand), "system"
    return None, "missing"


def _find_executable(candidates: tuple[str, ...]) -> str | None:
    exe, _ = resolve_executable(candidates)
    return exe


def _read_version(executable: str, args: tuple[str, ...]) -> str | None:
    try:
        proc = subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# HMMER") or "version" in stripped.lower() or "iq-tree" in stripped.lower() or "fasttree" in stripped.lower() or stripped[0].isdigit():
            return stripped[:120]
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:120]
    return None


def detect_all_tools() -> list[ToolInfo]:
    """扫描所有登记工具的可用性、绝对路径、来源（内置/系统）与真实版本。"""
    infos: list[ToolInfo] = []
    for probe in _PROBES:
        exe: str | None = None
        source: ToolSource = "missing"
        version: str | None = None
        # M2 与泛基因组引擎优先使用进程内 pyhmmer，直接如实登记内置引擎与版本
        if probe.tool_id == "hmmsearch":
            try:
                import pyhmmer  # noqa: PLC0415

                exe = "in-process:pyhmmer"
                version = f"pyhmmer {getattr(pyhmmer, '__version__', 'installed')}"
                source = "bundled"
            except ImportError:
                exe, source = resolve_executable(probe.candidates)
                version = _read_version(exe, probe.version_args) if exe else None
        else:
            exe, source = resolve_executable(probe.candidates)
            version = _read_version(exe, probe.version_args) if exe else None
        infos.append(
            ToolInfo(
                tool_id=probe.tool_id,
                display_name=probe.display_name,
                license_zone=probe.license_zone,
                spdx_license=probe.spdx_license,
                invocation_mode=probe.invocation_mode,
                available=exe is not None,
                executable=exe,
                version=version,
                fallback_note=probe.fallback_note,
                source=source,
            )
        )
    return infos
