"""Plotting the model (ADR 0074 D5): the scales it is plotted at, said as
ADR 0073 says them, and which of them fits a paper. Nothing is shown here."""

from collections.abc import Sequence

from arqstudiocad.core import CadDocument

#: How near two scales, or two lengths, are the same.
SAME = 1e-6


def model_scales(document: CadDocument) -> list[tuple[str, float]]:
    """Those offered, by name: millimeters of paper for each of the model,
    the largest first."""
    offered = [(name, 1.0 / reduction) for name, reduction in document.usual_scales()]
    return sorted(offered, key=lambda each: -each[1])


def model_scale_text(document: CadDocument, scale: float) -> str:
    """``scale`` as it is said in the drawing: ``1:100``."""
    return document.scale_name(1.0 / scale)


def fitting(
    scales: Sequence[tuple[str, float]], size: tuple[float, float], room: tuple[float, float]
) -> tuple[str, float] | None:
    """The first of ``scales`` at which ``size`` fits in ``room``, both in
    millimeters; None when it does at none."""
    return next(
        (
            (name, scale)
            for name, scale in scales
            if all(
                side * scale <= free * (1.0 + SAME) for side, free in zip(size, room, strict=True)
            )
        ),
        None,
    )


__all__ = ["fitting", "model_scale_text", "model_scales"]
