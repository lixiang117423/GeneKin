"""契约 1：Workspace / Project 元数据与输入资产模型。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class AnalysisMode(StrEnum):
    """分析学科模式（MVP 默认植物单基因组，预留 V2 跨界模式）。"""

    PLANT = "plant"
    ANIMAL = "animal"
    MICROBIAL = "microbial"


class FileChecksum(BaseModel):
    """双哈希校验信息（MD5 + SHA-256）。"""

    md5: str
    sha256: str
    size_bytes: int = Field(ge=0)


class InputAsset(BaseModel):
    """输入文件引用（原始文件保持只读，不复制大文件）。"""

    role: str = Field(description="资产角色，如 genome_fasta / gff3 / seed_protein / expression_matrix")
    path: str = Field(description="文件绝对路径")
    checksum: FileChecksum | None = None


class ProjectCreateRequest(BaseModel):
    """创建新分析项目的请求体。"""

    name: str = Field(min_length=1, max_length=120)
    species_name: str = Field(default="Arabidopsis thaliana", max_length=120)
    family_name: str = Field(default="WRKY", max_length=60)
    pfam_ids: list[str] = Field(default_factory=list, description="目标 Pfam ID 列表，例如 ['PF03106']")
    mode: AnalysisMode = AnalysisMode.PLANT
    assets: list[InputAsset] = Field(default_factory=list)
    use_demo_dataset: bool = False


class ProjectMetadata(BaseModel):
    """持久化项目元数据。"""

    project_id: str
    name: str
    species_name: str
    family_name: str
    pfam_ids: list[str] = Field(default_factory=list)
    mode: AnalysisMode = AnalysisMode.PLANT
    workspace_dir: str
    assets: list[InputAsset] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    extra: dict[str, Any] = Field(default_factory=dict)


class ProjectSummary(BaseModel):
    """项目列表精简摘要。"""

    project_id: str
    name: str
    species_name: str
    family_name: str
    mode: AnalysisMode
    completed_steps: int = 0
    total_steps: int = 9
    updated_at: datetime
