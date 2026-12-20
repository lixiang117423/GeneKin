"""GeneKin 四大核心数据契约。"""

from genekin.contracts.ai import (
    AIGroundedContext,
    AIInterpretRequest,
    AIInterpretResponse,
    AIProviderConfig,
    EvidenceCitation,
    PrivacyPolicy,
)
from genekin.contracts.pipeline import (
    DAGRunStatus,
    GuardrailLevel,
    GuardrailReport,
    PipelineEvent,
    StepId,
    StepRunRecord,
    StepSpec,
    StepStatus,
)
from genekin.contracts.plot import (
    CanvasSpec,
    FigureType,
    PlotSpec,
    TrackSpec,
    TypographySpec,
)
from genekin.contracts.workspace import (
    AnalysisMode,
    FileChecksum,
    InputAsset,
    ProjectCreateRequest,
    ProjectMetadata,
    ProjectSummary,
)

__all__ = [
    "AIGroundedContext",
    "AIInterpretRequest",
    "AIInterpretResponse",
    "AIProviderConfig",
    "AnalysisMode",
    "CanvasSpec",
    "DAGRunStatus",
    "EvidenceCitation",
    "FigureType",
    "FileChecksum",
    "GuardrailLevel",
    "GuardrailReport",
    "InputAsset",
    "PipelineEvent",
    "PlotSpec",
    "PrivacyPolicy",
    "ProjectCreateRequest",
    "ProjectMetadata",
    "ProjectSummary",
    "StepId",
    "StepRunRecord",
    "StepSpec",
    "StepStatus",
    "TrackSpec",
    "TypographySpec",
]
