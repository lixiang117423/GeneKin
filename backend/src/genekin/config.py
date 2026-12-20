"""GeneKin 运行时配置与路径管理。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class Settings:
    """GeneKin 服务运行时配置。"""

    host: str = field(default_factory=lambda: os.environ.get("GENEKIN_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("GENEKIN_PORT", "18421")))
    data_dir: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "GENEKIN_DATA_DIR",
                str(Path.home() / ".genekin"),
            )
        ).expanduser()
    )
    cors_origins: tuple[str, ...] = (
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
    )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "genekin.sqlite3"

    @property
    def projects_root(self) -> Path:
        return self.data_dir / "projects"

    @property
    def databases_root(self) -> Path:
        return self.data_dir / "databases"

    def ensure_dirs(self) -> None:
        """确保应用数据目录存在。"""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.projects_root.mkdir(parents=True, exist_ok=True)
        self.databases_root.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    """构建当前生效配置。"""
    settings = Settings()
    settings.ensure_dirs()
    return settings
