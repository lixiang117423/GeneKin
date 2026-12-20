"""生信工具探测、真实版本采集与许可证三层合规登记。"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

LicenseZone = Literal["green", "yellow", "red_byob"]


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
        display_name="HMMER3 (hmmsearch)",
        candidates=("hmmsearch",),
        version_args=("-h",),
        license_zone="green",
        spdx_license="BSD-3-Clause",
        invocation_mode="in_process_or_cli",
        fallback_note="Planned pyhmmer in-memory Cython engine in Milestone 1",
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
        tool_id="blastp",
        display_name="NCBI BLAST+ (blastp)",
        candidates=("blastp",),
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


def _find_executable(candidates: tuple[str, ...]) -> str | None:
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
        for extra_dir in _EXTRA_SEARCH_DIRS:
            candidate = extra_dir / name
            if candidate.is_file():
                return str(candidate)
    return None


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
    """扫描所有登记工具的可用性、绝对路径与真实版本。"""
    infos: list[ToolInfo] = []
    for probe in _PROBES:
        exe = _find_executable(probe.candidates)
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
            )
        )
    return infos
