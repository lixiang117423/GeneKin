"""AI 零幻觉科研解读与隐私脱敏网关模块。"""

from genekin.ai.client import (
    AIPrivacyViolationError,
    OpenAICompatibleClient,
    assemble_grounded_context,
    assert_no_raw_sequences,
    interpret_with_ai,
)

__all__ = [
    "AIPrivacyViolationError",
    "OpenAICompatibleClient",
    "assemble_grounded_context",
    "assert_no_raw_sequences",
    "interpret_with_ai",
]
