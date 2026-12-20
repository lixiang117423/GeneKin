"""GeneKin 后端 CLI 启动入口：`python -m genekin`。"""

from __future__ import annotations

import uvicorn

from genekin.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "genekin.api.app:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
