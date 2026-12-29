"""The CAD core's Python API (ADR 0012).

Application code imports from here, never from the native module
``arqstudiocad._core``. Angles are radians; degrees exist only in the
interface. Points are returned as ``(x, y)`` tuples and accepted as any two
numbers (tuple, list, NumPy array).
"""

from typing import Literal, Protocol, SupportsFloat

from arqstudiocad._core import (
    CadAnnotations,
    CadAnnotationScale,
    CadApplication,
    CadArc,
    CadAreaFinder,
    CadBlockData,
    CadBlockInfo,
    CadBlockTable,
    CadBounds2,
    CadCellClip,
    CadCellsLook,
    CadCellSums,
    CadChangeSet,
    CadCircle,
    CadColor,
    CadCurrency,
    CadDimension,
    CadDocument,
    CadEllipse,
    CadEntityInfo,
    CadError,
    CadGridSnap,
    CadGrip,
    CadGroup,
    CadHatchArea,
    CadHatchLook,
    CadIoError,
    CadLayerInfo,
    CadLayout,
    CadLayoutViewport,
    CadLine,
    CadListValue,
    CadMassProperties,
    CadNumberFormat,
    CadObjectScales,
    CadOtherPlaces,
    CadPage,
    CadPlacesReset,
    CadPlotPreview,
    CadPlotStyle,
    CadPlotStyles,
    CadPlottedSheet,
    CadPlotter,
    CadRectangle,
    CadScale,
    CadScaleList,
    CadScalesChange,
    CadScalesThrough,
    CadSnap,
    CadSolidMeasures,
    CadSpline,
    CadTableCell,
    CadTableGrid,
    CadTableSheet,
    CadText,
    CadTextList,
    CadTextStyle,
    CadUnits,
    CadValueList,
    CadView,
    DamagedFileError,
    DocumentNotFoundError,
    EntityNotFoundError,
    InvalidGeometryError,
    InvalidOperationError,
    LayerNotFoundError,
    LossyConversionError,
    OverwritesDamagedError,
    SaveNotVerifiedError,
    UnsupportedFormatError,
    __version__,
    distinct_hatch_areas,
    gradient_shades,
    sample_scale,
    set_writer,
    unit_millimetres,
    usual_scales_in,
)
from arqstudiocad.product import APP_NAME

# Every DWG saved names this program in its AppInfo section, so a drawing
# saved here is known as ours when read again (ADR 0045 D1).
set_writer(APP_NAME, __version__)

type Point = tuple[float, float]
"""A point or vector as the core returns it."""


#: The drawing's length types, in LUNITS's order (1 to 5), and its angle
#: types, in AUNITS's (0 to 4), as :class:`CadUnits` names them (ADR 0053).
type LengthType = Literal["scientific", "decimal", "engineering", "architectural", "fractional"]
type AngleType = Literal["decimal_degrees", "deg_min_sec", "grads", "radians", "surveyor"]
#: LIGHTINGUNITS's units for the intensity of lighting.
type LightingUnits = Literal["international", "american"]


class PointLike(Protocol):
    """A point or vector as the core accepts it: any two numbers, such as a
    tuple, a list or a NumPy array of shape (2,)."""

    def __len__(self) -> int: ...
    def __getitem__(self, index: int, /) -> SupportsFloat: ...


__all__ = [
    "AngleType",
    "CadAnnotationScale",
    "CadAnnotations",
    "CadApplication",
    "CadArc",
    "CadAreaFinder",
    "CadBlockData",
    "CadBlockInfo",
    "CadBlockTable",
    "CadBounds2",
    "CadCellClip",
    "CadCellSums",
    "CadCellsLook",
    "CadChangeSet",
    "CadCircle",
    "CadColor",
    "CadCurrency",
    "CadDimension",
    "CadDocument",
    "CadEllipse",
    "CadEntityInfo",
    "CadError",
    "CadGridSnap",
    "CadGrip",
    "CadGroup",
    "CadHatchArea",
    "CadHatchLook",
    "CadIoError",
    "CadLayerInfo",
    "CadLayout",
    "CadLayoutViewport",
    "CadLine",
    "CadListValue",
    "CadMassProperties",
    "CadNumberFormat",
    "CadObjectScales",
    "CadOtherPlaces",
    "CadPage",
    "CadPlacesReset",
    "CadPlotPreview",
    "CadPlotStyle",
    "CadPlotStyles",
    "CadPlottedSheet",
    "CadPlotter",
    "CadRectangle",
    "CadScale",
    "CadScaleList",
    "CadScalesChange",
    "CadScalesThrough",
    "CadSnap",
    "CadSolidMeasures",
    "CadSpline",
    "CadTableCell",
    "CadTableGrid",
    "CadTableSheet",
    "CadText",
    "CadTextList",
    "CadTextStyle",
    "CadUnits",
    "CadValueList",
    "CadView",
    "DamagedFileError",
    "DocumentNotFoundError",
    "EntityNotFoundError",
    "InvalidGeometryError",
    "InvalidOperationError",
    "LayerNotFoundError",
    "LengthType",
    "LightingUnits",
    "LossyConversionError",
    "OverwritesDamagedError",
    "Point",
    "PointLike",
    "SaveNotVerifiedError",
    "UnsupportedFormatError",
    "distinct_hatch_areas",
    "gradient_shades",
    "sample_scale",
    "unit_millimetres",
    "usual_scales_in",
]
