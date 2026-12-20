"""RO-Crate v1.1 可复现溯源清单生成器（记录输入双哈希、真实工具版本、许可证层级与全部产物）。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from genekin import __version__
from genekin.contracts.pipeline import StepId, StepRunRecord
from genekin.contracts.workspace import ProjectMetadata
from genekin.engine.tool_detector import detect_all_tools


def export_ro_crate_metadata(
    project: ProjectMetadata,
    steps: dict[StepId, StepRunRecord],
    out_path: Path,
) -> Path:
    """生成符合 RO-Crate 1.1 JSON-LD 规范的科研溯源元数据文件。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat()
    tools = detect_all_tools()

    has_parts: list[dict[str, str]] = []
    graph: list[dict[str, Any]] = [
        {
            "@type": "CreativeWork",
            "@id": "ro-crate-metadata.json",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": project.name,
            "description": f"GeneKin {__version__} reproducible gene family analysis crate for {project.species_name} {project.family_name}",
            "datePublished": now_iso,
            "license": "MIT",
            "hasPart": has_parts,
        },
        {
            "@id": "#genekin-software",
            "@type": "SoftwareApplication",
            "name": "GeneKin",
            "version": __version__,
            "softwareHelp": "Local-first AI-driven gene family analysis workbench",
        },
    ]

    for idx, asset in enumerate(project.assets, start=1):
        aid = f"#input-{idx}-{asset.role}"
        has_parts.append({"@id": aid})
        entry: dict[str, Any] = {
            "@id": aid,
            "@type": "File",
            "name": Path(asset.path).name,
            "additionalType": asset.role,
            "contentUrl": asset.path,
        }
        if asset.checksum:
            entry["md5"] = asset.checksum.md5
            entry["sha256"] = asset.checksum.sha256
            entry["contentSize"] = asset.checksum.size_bytes
        graph.append(entry)

    for t in tools:
        graph.append(
            {
                "@id": f"#tool-{t.tool_id}",
                "@type": "SoftwareApplication",
                "name": t.display_name,
                "softwareVersion": t.version or "not-detected",
                "license": t.spdx_license,
                "additionalType": f"license_zone:{t.license_zone}",
                "availableOnHost": t.available,
            }
        )

    for step_id in StepId:
        rec = steps.get(step_id)
        if rec is None:
            continue
        graph.append(
            {
                "@id": f"#step-{step_id.value}",
                "@type": "CreateAction",
                "name": f"GeneKin Step {step_id.value}",
                "actionStatus": rec.status.value,
                "cacheKey": rec.cache_key,
                "durationSec": rec.duration_sec,
                "instrument": {"@id": "#genekin-software"},
                "guardrails": [g.model_dump() for g in rec.guardrails],
                "result": rec.artifacts,
            }
        )

    crate = {
        "@context": "https://w3id.org/ro/crate/1.1/context",
        "@graph": graph,
    }
    out_path.write_text(json.dumps(crate, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
