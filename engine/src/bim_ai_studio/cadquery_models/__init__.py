"""CadQuery SolidWorks-grade parametric industrial equipment generators."""

from __future__ import annotations

try:
    from .centrifugal_fan import (
        C10101_SPEC,
        CentrifugalFanSpec,
        build_centrifugal_fan_parts,
        export_centrifugal_fan,
    )
    __all__ = [
        "C10101_SPEC",
        "CentrifugalFanSpec",
        "build_centrifugal_fan_parts",
        "export_centrifugal_fan",
    ]
except ImportError:
    __all__ = []
