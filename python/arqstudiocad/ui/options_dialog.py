"""The Options dialog (ADR 0029 D3, D4): the application's settings in
sections chosen from a sidebar, each subsection a titled group box, with
Reset section, OK, Apply and Cancel. Modal; it remembers its size and the
last section shown. Only settings whose feature exists are shown: this
version holds General (language and theme), Display (the crosshair, the
snap markers' and command line's colors, the block editor's background, the
lineweights' default and display scale, the renderer and its antialiasing),
Font (the interface's family and size, seen at once: ADR 0068), User
preferences (the wheel's zoom, what a right-click in model space
does), Drafting (AutoSnap's marker, magnet, tooltip and aperture) and
Selection (the pick box's size).
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields, replace
from functools import partial
from typing import Any, Literal

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import available_languages, tr
from arqstudiocad.renderer import (
    AUTOMATIC,
    CPU,
    CardState,
    Choice,
    card_kind,
    not_offered,
    renderer_settings,
    renderer_title,
)
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.crosshair import (
    CROSSHAIR_TYPES,
    SIZES,
    Crosshair,
    CrosshairType,
    crosshair_color,
)
from arqstudiocad.ui.font_sections import (
    FoldButton,
    FontSections,
    SizeBox,
    choose_family,
    font_families,
)
from arqstudiocad.ui.interface_font import (
    FONT_SECTIONS,
    FONT_SIZES,
    InterfaceFont,
    SectionFont,
    fix_width,
    points,
    relative,
)
from arqstudiocad.ui.layout_paper import DESK_COLOR, PAPER, PAPERS
from arqstudiocad.ui.number_format import with_cad_numbers
from arqstudiocad.ui.options_widgets import ColorField, CrosshairPreview, color_value
from arqstudiocad.ui.theme import THEMES, Theme, theme_title
from arqstudiocad.ui.viewport import (
    APERTURES,
    BLOCK_EDITOR_BACKGROUND,
    LINEWEIGHT_DEFAULT_MM,
    LINEWEIGHT_SCALE,
    LINEWEIGHT_SCALES,
    LINEWEIGHTS_MM,
    MARKER,
    MARKER_SIZES,
    MODEL_SPACE_BACKGROUND,
    PICK_PIXELS,
    PICKBOXES,
    WHEEL_PERCENT,
    WHEEL_PERCENTS,
    AutoSnap,
)

#: The primary color: the current section and OK, white text on it at
#: about 5.5:1 (the brief's choice, as the Blocks palette's).
PRIMARY = "#0b6fa6"
#: The width of a row's label.
LABEL_WIDTH = 200
#: The dialog's first size.
SIZE = QSize(900, 640)
#: Where the dialog keeps its size and its last section.
SIZE_SETTING = "options/size"
SECTION_SETTING = "options/section"
#: What a right-click in model space does with nothing selected.
RIGHT_CLICK_SETTING = "options/right_click"

#: A right-click with nothing selected and no command running: the context
#: menu, or the last command repeated at once (ADR 0029 D4).
type RightClick = Literal["menu", "repeat"]
RIGHT_CLICKS: tuple[RightClick, ...] = ("menu", "repeat")

#: A right-click during a command, as AutoCAD's Command Mode (ADR 0029 D2,
#: amended 2026-12-14): Enter; the command's menu always; or the menu when
#: what the command asks for has options, Enter otherwise (AutoCAD's
#: default).
type RightClickCommand = Literal["enter", "menu", "options"]
RIGHT_CLICK_COMMANDS: tuple[RightClickCommand, ...] = ("enter", "menu", "options")


@dataclass(frozen=True)
class Options:
    """What the dialog edits. ``language`` is a language's code, or empty
    for the system's language."""

    language: str = ""
    theme: Theme = THEMES[0]
    right_click: RightClick = RIGHT_CLICKS[0]
    right_click_command: RightClickCommand = "options"
    #: The wheel: forward zooms out when reversed (ZOOMWHEEL), and each
    #: notch zooms by ``zoom_factor`` percent.
    zoom_wheel_reversed: bool = False
    zoom_factor: int = WHEEL_PERCENT
    #: The crosshair (ADR 0029 D6): size in percent, type, ``#rrggbb`` or
    #: empty for automatic contrast.
    crosshair_size: int = 5
    crosshair_type: CrosshairType = CROSSHAIR_TYPES[0]
    crosshair_color: str = ""
    #: ``#rrggbb``, or empty: AutoCAD's yellow, the theme's text color.
    marker_color: str = ""
    command_line_color: str = ""
    #: Always a color.
    block_editor_background: str = QColor(*BLOCK_EDITOR_BACKGROUND).name()
    #: Lineweights (ADR 0047 D2): LWDEFAULT, the width of ``Default``, in
    #: millimetres, one of AutoCAD's; and the display scale in model space,
    #: in percent. Shown while a drawing's LWDISPLAY is on.
    lineweight_default: float = LINEWEIGHT_DEFAULT_MM
    lineweight_scale: int = LINEWEIGHT_SCALE
    #: Layouts (ADR 0072 D3): the color around the paper, whether the paper
    #: and its shadow, and the edge of its printable area, are shown; and
    #: the paper of a layout the drawing gives none, one of
    #: ``layout_paper.PAPERS``.
    layout_background: str = DESK_COLOR
    layout_paper_shown: bool = True
    layout_margins_shown: bool = True
    layout_paper: str = PAPER
    #: What draws the viewports (ADR 0034 D5): the graphics card (automatic,
    #: the CPU, or a card's name) and its graphics API (automatic or a
    #: backend); and whether the graphics card antialiases.
    graphics_card: str = AUTOMATIC
    renderer: str = AUTOMATIC
    antialias: bool = False
    #: AutoSnap (milestone 02.16): the marker, the magnet and the tooltip
    #: (AUTOSNAP), the aperture box (APBOX), the marker's half size and the
    #: aperture's half side (APERTURE), in pixels.
    autosnap_marker: bool = True
    autosnap_magnet: bool = True
    autosnap_tooltip: bool = True
    aperture_box: bool = False
    marker_size: int = AutoSnap().marker_size
    aperture: int = AutoSnap().aperture
    #: The pick box's half side, in pixels (PICKBOX): the cursor while a
    #: command selects objects, and how far from it a click picks.
    pickbox: int = PICK_PIXELS
    #: Whether pressing in empty space and dragging draws a lasso
    #: (AutoCAD's "Allow press and drag for Lasso"); off, it draws a
    #: rectangle.
    lasso: bool = True
    #: The interface's font (ADR 0068): its family, empty for the system's,
    #: and its size in points, 0 for automatic, by the monitor.
    font_family: str = ""
    font_size: float = 0.0
    #: The sections with a font of their own.
    font_sections: tuple[SectionFont, ...] = ()

    @property
    def crosshair(self) -> Crosshair:
        return Crosshair(self.crosshair_size, self.crosshair_type, self.crosshair_color)

    @property
    def autosnap(self) -> AutoSnap:
        return AutoSnap(
            self.autosnap_marker,
            self.autosnap_magnet,
            self.autosnap_tooltip,
            self.aperture_box,
            self.marker_size,
            self.aperture,
        )


#: Each section's defaults are these values for its settings.
DEFAULTS = Options()
#: The sections shown, in order, and the settings each one holds.
SECTIONS: dict[str, tuple[str, ...]] = {
    "general": ("language", "theme"),
    "display": (
        "crosshair_size",
        "crosshair_type",
        "crosshair_color",
        "marker_color",
        "command_line_color",
        "block_editor_background",
        "lineweight_default",
        "lineweight_scale",
        "layout_background",
        "layout_paper_shown",
        "layout_margins_shown",
        "layout_paper",
    ),
    "font": ("font_family", "font_size", "font_sections"),
    "user_preferences": (
        "zoom_wheel_reversed",
        "zoom_factor",
        "right_click",
        "right_click_command",
    ),
    "drafting": (
        "autosnap_marker",
        "autosnap_magnet",
        "autosnap_tooltip",
        "aperture_box",
        "marker_size",
        "aperture",
    ),
    "selection": ("pickbox", "lasso"),
    "graphics": ("graphics_card", "renderer", "antialias"),
}
#: The settings kept as a check box's state.
SWITCHES = (
    "zoom_wheel_reversed",
    "antialias",
    "autosnap_marker",
    "autosnap_magnet",
    "autosnap_tooltip",
    "aperture_box",
    "lasso",
    "layout_paper_shown",
    "layout_margins_shown",
)
#: The settings kept under ``options/``; language and theme keep their own
#: keys, shared with the Tools menu (ADR 0029 D5).
STORED = {
    name: f"options/{name}"
    for section in SECTIONS.values()
    for name in section
    if name not in ("language", "theme")
}


#: What chose the renderer this session, as Options > Graphics says it.
CHOSEN_BY = ("automatic", "options", "override", "safe_mode")


def chosen_by_title(key: str) -> str:
    """What chose the renderer, as Options names it."""
    titles = {
        "automatic": tr("automatic"),
        "options": tr("chosen in Options"),
        "override": "ARQ_GPU_VIEWPORT",
        "safe_mode": tr("safe mode"),
    }
    return titles.get(key, "—")


def section_title(key: str) -> str:
    return {
        "general": tr("General"),
        "display": tr("Display"),
        "font": tr("Font"),
        "user_preferences": tr("User preferences"),
        "drafting": tr("Drafting"),
        "selection": tr("Selection"),
        "graphics": tr("Graphics"),
    }[key]


def section_fonts(saved: object) -> tuple[SectionFont, ...] | None:
    """The sections' fonts kept as ``saved``: what this version does not
    take in it is left out."""
    try:
        kept = json.loads(saved) if isinstance(saved, str) else None
    except ValueError:
        return None
    if not isinstance(kept, dict):
        return None
    fonts = []
    for section in FONT_SECTIONS:
        own = kept.get(section)
        if isinstance(own, dict):
            family = checked("font_family", own.get("family", "")) or ""
            font = SectionFont(section, family, checked("font_size", own.get("size", 0)) or 0.0)
            if font != SectionFont(section):
                fonts.append(font)
    return tuple(fonts)


def checked(name: str, saved: object) -> Any:
    """``saved`` as the value of the setting ``name``, or None when it is
    not one this version takes."""
    if name == "font_family":
        # One this machine lacks is kept: it may be installed again.
        return saved if isinstance(saved, str) else None
    if name == "font_size":
        try:
            size = float(str(saved))
        except ValueError:
            return None
        return size if size == 0 or FONT_SIZES[0] <= size <= FONT_SIZES[1] else None
    if name == "font_sections":
        return section_fonts(saved)
    if name == "right_click":
        return next((value for value in RIGHT_CLICKS if value == saved), None)
    if name == "right_click_command":
        return next((value for value in RIGHT_CLICK_COMMANDS if value == saved), None)
    if name == "crosshair_type":
        return next((value for value in CROSSHAIR_TYPES if value == saved), None)
    if name in ("crosshair_size", "zoom_factor", "marker_size", "aperture", "pickbox"):
        low, high = {
            "crosshair_size": SIZES,
            "zoom_factor": WHEEL_PERCENTS,
            "marker_size": MARKER_SIZES,
            "aperture": APERTURES,
            "pickbox": PICKBOXES,
        }[name]
        try:
            number = int(str(saved))
        except ValueError:
            return None
        return number if low <= number <= high else None
    if name == "lineweight_default":
        try:
            width = float(str(saved))
        except ValueError:
            return None
        return next((mm for mm in LINEWEIGHTS_MM if abs(mm - width) < 1e-9), None)
    if name == "lineweight_scale":
        try:
            percent = int(str(saved))
        except ValueError:
            return None
        low, high = LINEWEIGHT_SCALES
        return percent if low <= percent <= high else None
    if name == "layout_paper":
        return saved if saved in PAPERS else None
    if name == "renderer":
        return saved if saved in renderer_settings() else None
    if name == "graphics_card":
        # A card's name: one this machine may no longer have is kept, and
        # the choice says so.
        return saved if isinstance(saved, str) and saved else None
    if name in SWITCHES:
        # An INI file keeps it as text.
        if saved is True or saved == "true":
            return True
        if saved is False or saved == "false":
            return False
        return None
    color = color_value(saved) if isinstance(saved, str) else None
    if name in ("block_editor_background", "layout_background") and not color:
        return None
    return color


def saved_options(
    settings: QSettings | None, language: str = "", theme: Theme = THEMES[0]
) -> Options:
    """The settings kept in ``settings``, each one this version does not
    take read as its default."""
    values: dict[str, Any] = {}
    for name, key in STORED.items():
        value = checked(name, settings.value(key)) if settings is not None else None
        if value is not None:
            values[name] = value
    if values.get("renderer") == CPU and "graphics_card" not in values:
        # Kept before the card was chosen apart: the CPU is now a card.
        values["graphics_card"], values["renderer"] = CPU, AUTOMATIC
    return Options(language=language, theme=theme, **values)


def save_options(settings: QSettings, values: Options, keys: tuple[str, ...]) -> None:
    """Keeps the settings ``keys`` of ``values``."""
    for name in keys:
        if name in SECTIONS["font"] and getattr(values, name) == getattr(DEFAULTS, name):
            # Not chosen: a new default reaches it (ADR 0068 D5).
            settings.remove(STORED[name])
        elif name == "font_sections":
            own = {
                font.section: {"family": font.family, "size": font.size}
                for font in values.font_sections
            }
            settings.setValue(STORED[name], json.dumps(own))
        elif name in STORED:
            settings.setValue(STORED[name], getattr(values, name))


def saved_right_click(settings: QSettings | None) -> RightClick:
    """The right-click setting kept in ``settings``; the default when none
    is, or one this version does not know."""
    return saved_options(settings).right_click


def changed_keys(before: Options, after: Options) -> tuple[str, ...]:
    """The settings that differ, by field name."""
    return tuple(
        f.name for f in fields(Options) if getattr(before, f.name) != getattr(after, f.name)
    )


class OptionsDialog(QDialog):
    """Options: ``values`` shown, ``apply`` called with the values when
    applied (Apply or OK)."""

    def __init__(
        self,
        values: Options,
        apply: Callable[[Options], None],
        settings: QSettings | None = None,
        parent: QWidget | None = None,
        renderer_status: str = "",
        survey: Sequence[CardState] | None = None,
        check_again: Callable[[Callable[[Sequence[CardState]], None]], None] | None = None,
        session: Choice | None = None,
        chosen_by: str = "",
        interface_font: InterfaceFont | None = None,
    ) -> None:
        super().__init__(parent)
        #: What shows a font as it is chosen; None shows none (ADR 0068).
        self._interface_font = interface_font
        self.setObjectName("options_dialog")
        #: What draws the viewports now, in a sentence.
        self._renderer_status = renderer_status
        #: What draws this session, and what chose it (``CHOSEN_BY``).
        self._session = session or Choice()
        self._chosen_by = chosen_by
        #: Every graphics card on every API and whether it draws; None while
        #: they are being checked.
        self._survey: Sequence[CardState] | None = survey
        self._check_again = check_again
        self.setModal(True)
        self._apply = apply
        self._settings = settings
        #: What is applied, and what the controls hold.
        self.applied = values
        self.pending = values
        self._filling = False
        #: The rows' labels and help, muted by :meth:`restyle`.
        self._labels: list[QLabel] = []
        self._helps: list[QLabel] = []

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("options_sidebar")
        fix_width(self.sidebar, 190)
        self.pages = QStackedWidget()
        for key in SECTIONS:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setSizeHint(QSize(0, 46))
            self.sidebar.addItem(item)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(self._page(key))
            self.pages.addWidget(scroll)
        for note in self._helps:
            # The help, not bold as its group's title, a point smaller.
            plain = note.font()
            plain.setBold(False)
            note.setFont(plain)
            relative(note, plus=-1)
        self.sidebar.currentRowChanged.connect(self._show_section)
        for keys, step in (
            ("Ctrl+Tab", 1),
            ("Ctrl+PgDown", 1),
            ("Ctrl+Shift+Tab", -1),
            ("Ctrl+PgUp", -1),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(partial(self.next_section, step))

        self.reset_button = QPushButton()
        self.ok_button = QPushButton()
        self.apply_button = QPushButton()
        self.cancel_button = QPushButton()
        self.ok_button.setDefault(True)
        self.reset_button.clicked.connect(self.reset_section)
        self.ok_button.clicked.connect(self.ok)
        self.apply_button.clicked.connect(self.apply)
        self.cancel_button.clicked.connect(self.reject)
        actions = QHBoxLayout()
        actions.addWidget(self.reset_button)
        actions.addWidget(self.ok_button, 1)
        actions.addWidget(self.apply_button)
        actions.addWidget(self.cancel_button)

        content = QVBoxLayout()
        content.addWidget(self.pages, 1)
        content.addLayout(actions)
        body = QHBoxLayout(self)
        body.addWidget(self.sidebar)
        body.addLayout(content, 1)

        self.resize(self._saved_size())
        self.restyle()
        self.retranslate()
        self._fill()
        self.sidebar.setCurrentRow(self._saved_section())

    # Layout

    def _page(self, key: str) -> QWidget:
        page = QWidget()
        rows = QVBoxLayout(page)
        if key == "general":
            self.language_group = QGroupBox()
            self.language_label = QLabel()
            self.language = Dropdown("options.language")
            self.language.setObjectName("language")
            self.language.currentIndexChanged.connect(self._changed)
            self.theme_group = QGroupBox()
            self.theme_label = QLabel()
            self.theme = Dropdown("options.theme")
            self.theme.setObjectName("theme")
            self.theme.currentIndexChanged.connect(self._changed)
            self._group(rows, self.language_group, [(self.language_label, self.language)])
            self._group(rows, self.theme_group, [(self.theme_label, self.theme)])
        elif key == "display":
            self._display_page(rows)
        elif key == "font":
            self._font_page(rows)
        elif key == "graphics":
            self._graphics_page(rows)
        elif key == "drafting":
            self._drafting_page(rows)
        elif key == "selection":
            self.pickbox_group = QGroupBox()
            self.pickbox_label = QLabel()
            self.pickbox_spin, pickbox_box = self._pixels_row(PICKBOXES)
            self.pickbox_spin.setObjectName("pickbox")
            self.pickbox_help = QLabel()
            self.pickbox_help.setWordWrap(True)
            self._group(
                rows,
                self.pickbox_group,
                [(self.pickbox_label, pickbox_box)],
                [self.pickbox_help],
            )
            self.lasso_group = QGroupBox()
            self.lasso = QCheckBox()
            self.lasso.setObjectName("lasso")
            self.lasso.toggled.connect(self._changed)
            self.lasso_help = QLabel()
            self.lasso_help.setWordWrap(True)
            self._group(rows, self.lasso_group, [(None, self.lasso)], [self.lasso_help])
        elif key == "user_preferences":
            self.zoom_group = QGroupBox()
            self.zoom_wheel_reversed = QCheckBox()
            self.zoom_wheel_reversed.toggled.connect(self._changed)
            self.zoom_factor_label = QLabel()
            self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
            self.zoom_spin = with_cad_numbers(QSpinBox())
            for control in (self.zoom_slider, self.zoom_spin):
                control.setRange(*WHEEL_PERCENTS)
            self.zoom_slider.valueChanged.connect(self.zoom_spin.setValue)
            self.zoom_spin.valueChanged.connect(self.zoom_slider.setValue)
            self.zoom_spin.valueChanged.connect(self._changed)
            self.zoom_unit = QLabel()
            zoom_box = QWidget()
            zoom_line = QHBoxLayout(zoom_box)
            zoom_line.setContentsMargins(0, 0, 0, 0)
            zoom_line.addWidget(self.zoom_slider, 1)
            zoom_line.addWidget(self.zoom_spin)
            zoom_line.addWidget(self.zoom_unit)
            self._group(
                rows,
                self.zoom_group,
                [(None, self.zoom_wheel_reversed), (self.zoom_factor_label, zoom_box)],
            )
            self.right_click_group = QGroupBox()
            self.right_click_label = QLabel()
            self.right_click = Dropdown("options.right_click")
            self.right_click.setObjectName("right_click")
            self.right_click.currentIndexChanged.connect(self._changed)
            # AutoCAD's Command Mode (ADR 0029 D2, amended 2026-12-14).
            self.during_command_label = QLabel()
            self.during_command = Dropdown("options.during_command")
            self.during_command.setObjectName("during_command")
            self.during_command.currentIndexChanged.connect(self._changed)
            self._group(
                rows,
                self.right_click_group,
                [
                    (self.right_click_label, self.right_click),
                    (self.during_command_label, self.during_command),
                ],
            )
        rows.addStretch(1)
        return page

    def _display_page(self, rows: QVBoxLayout) -> None:
        """Display: the crosshair with its live preview, the colors, the
        block editor's background (ADR 0029 D4, D6)."""
        self.crosshair_group = QGroupBox()
        self.size_label = QLabel()
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_spin = with_cad_numbers(QSpinBox())
        for control in (self.size_slider, self.size_spin):
            control.setRange(*SIZES)
        # The number is the value; the slider follows it, and moves it.
        self.size_slider.valueChanged.connect(self.size_spin.setValue)
        self.size_spin.valueChanged.connect(self.size_slider.setValue)
        self.size_spin.valueChanged.connect(self._changed)
        self.size_help = QLabel()
        self.size_help.setWordWrap(True)
        self.preview = CrosshairPreview(QColor(*MODEL_SPACE_BACKGROUND))
        self.preview_caption = QLabel()
        self.preview_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        size_line = QHBoxLayout()
        size_line.addWidget(self.size_slider, 1)
        size_line.addWidget(self.size_spin)
        size_line.addWidget(QLabel("%"))
        size_column = QVBoxLayout()
        size_column.addLayout(size_line)
        size_column.addWidget(self.size_help)
        size_column.addStretch(1)
        preview_column = QVBoxLayout()
        preview_column.addWidget(self.preview)
        preview_column.addWidget(self.preview_caption)
        size_box = QWidget()
        size_row = QHBoxLayout(size_box)
        size_row.setContentsMargins(0, 0, 0, 0)
        size_row.addLayout(size_column, 1)
        size_row.addLayout(preview_column)
        self.type_label = QLabel()
        self.crosshair_type = Dropdown("options.crosshair_type")
        self.crosshair_type.setObjectName("crosshair_type")
        self.crosshair_type.currentIndexChanged.connect(self._changed)
        self.crosshair_color_label = QLabel()
        self.crosshair_color = ColorField(
            lambda: crosshair_color(Crosshair(), self.preview.background)
        )
        self.marker_color_label = QLabel()
        self.marker_color = ColorField(lambda: QColor(MARKER))
        self.command_line_color_label = QLabel()
        self.command_line_color = ColorField(lambda: self.palette().color(QPalette.ColorRole.Text))
        self.colors_help = QLabel()
        self.colors_help.setWordWrap(True)
        self._group(
            rows,
            self.crosshair_group,
            [
                (self.size_label, size_box),
                (self.type_label, self.crosshair_type),
                (self.crosshair_color_label, self.crosshair_color),
                (self.marker_color_label, self.marker_color),
                (self.command_line_color_label, self.command_line_color),
            ],
            [self.colors_help],
        )
        self.block_editor_group = QGroupBox()
        self.block_editor_label = QLabel()
        self.block_editor_background = ColorField(
            lambda: QColor(*BLOCK_EDITOR_BACKGROUND), required=True
        )
        self._group(
            rows,
            self.block_editor_group,
            [(self.block_editor_label, self.block_editor_background)],
        )
        self.lineweight_group = QGroupBox()
        self.lineweight_default_label = QLabel()
        self.lineweight_default = Dropdown("options.lineweight_default")
        self.lineweight_default.setObjectName("lineweight_default")
        self.lineweight_default.currentIndexChanged.connect(self._changed)
        self.lineweight_scale_label = QLabel()
        self.lineweight_scale = with_cad_numbers(QSpinBox())
        self.lineweight_scale.setObjectName("lineweight_scale")
        self.lineweight_scale.setRange(*LINEWEIGHT_SCALES)
        self.lineweight_scale.setSingleStep(25)
        self.lineweight_scale.valueChanged.connect(self._changed)
        scale_box = QWidget()
        scale_row = QHBoxLayout(scale_box)
        scale_row.setContentsMargins(0, 0, 0, 0)
        scale_row.addWidget(self.lineweight_scale)
        scale_row.addWidget(QLabel("%"))
        scale_row.addStretch(1)
        self.lineweight_help = QLabel()
        self.lineweight_help.setWordWrap(True)
        self._group(
            rows,
            self.lineweight_group,
            [
                (self.lineweight_default_label, self.lineweight_default),
                (self.lineweight_scale_label, scale_box),
            ],
            [self.lineweight_help],
        )
        self.layouts_group = QGroupBox()
        self.layout_background_label = QLabel()
        self.layout_background = ColorField(lambda: QColor(DESK_COLOR), required=True)
        self.layout_paper_shown = QCheckBox()
        self.layout_margins_shown = QCheckBox()
        for box in (self.layout_paper_shown, self.layout_margins_shown):
            box.toggled.connect(self._changed)
        self.layout_paper_label = QLabel()
        self.layout_paper = Dropdown("options.layout_paper")
        self.layout_paper.setObjectName("layout_paper")
        self.layout_paper.currentIndexChanged.connect(self._changed)
        self.layouts_help = QLabel()
        self.layouts_help.setWordWrap(True)
        self._group(
            rows,
            self.layouts_group,
            [
                (None, self.layout_paper_shown),
                (None, self.layout_margins_shown),
                (self.layout_background_label, self.layout_background),
                (self.layout_paper_label, self.layout_paper),
            ],
            [self.layouts_help],
        )
        self._helps += [self.lineweight_help, self.layouts_help]
        self._helps += [self.size_help, self.preview_caption]
        for field in self._color_fields():
            field.changed.connect(self._changed)

    def _font_page(self, rows: QVBoxLayout) -> None:
        """Font: the interface's family and size, and each section's (ADR
        0068 D2), in two groups that fold."""
        self.font_group = QGroupBox()
        self.font_family_label = QLabel()
        self.font_family = Dropdown("options.font_family")
        self.font_family.setObjectName("font_family")
        self.font_family.currentIndexChanged.connect(self._font_changed)
        self.font_mode_label = QLabel()
        self.font_mode = Dropdown("options.font_mode")
        self.font_mode.setObjectName("font_mode")
        self.font_mode.currentIndexChanged.connect(self._font_mode_changed)
        self.font_size_label = QLabel()
        self.font_size_box = SizeBox()
        self.font_size = self.font_size_box.spin
        self.font_size.setObjectName("font_size")
        self.font_size_box.changed.connect(self._font_size_changed)
        self.font_less, self.font_more = self.font_size_box.less, self.font_size_box.more
        self.font_note = QLabel()
        size_box = QWidget()
        size_row = QHBoxLayout(size_box)
        size_row.setContentsMargins(0, 0, 0, 0)
        size_row.addWidget(self.font_size_box)
        size_row.addSpacing(6)
        size_row.addWidget(self.font_note, 1)
        self.font_help = QLabel()
        self.font_help.setWordWrap(True)
        self.font_title = FoldButton(self.font_group)
        rows.addWidget(self.font_title)
        self._group(
            rows,
            self.font_group,
            [
                (self.font_family_label, self.font_family),
                (self.font_mode_label, self.font_mode),
                (self.font_size_label, size_box),
            ],
            [self.font_help],
        )
        self.sections_group = QGroupBox()
        self.font_sections = FontSections()
        self.font_sections.align(LABEL_WIDTH)
        self.font_sections.changed.connect(self._font_sections_changed)
        self._labels += self.font_sections.labels.values()
        self.sections_title = FoldButton(self.sections_group)
        rows.addWidget(self.sections_title)
        self._group(rows, self.sections_group, [(None, self.font_sections)])

    def _drafting_page(self, rows: QVBoxLayout) -> None:
        """Drafting, as AutoCAD's: AutoSnap's settings, the marker's size
        and the aperture's (milestone 02.16)."""
        self.autosnap_group = QGroupBox()
        self.autosnap_marker = QCheckBox()
        self.autosnap_magnet = QCheckBox()
        self.autosnap_tooltip = QCheckBox()
        self.aperture_box = QCheckBox()
        for box in self._autosnap_boxes():
            box.toggled.connect(self._changed)
        self.autosnap_help = QLabel()
        self.autosnap_help.setWordWrap(True)
        self._group(
            rows,
            self.autosnap_group,
            [(None, box) for box in self._autosnap_boxes()],
            [self.autosnap_help],
        )
        self.sizes_group = QGroupBox()
        self.marker_size_label = QLabel()
        self.marker_size_spin, marker_box = self._pixels_row(MARKER_SIZES)
        self.aperture_label = QLabel()
        self.aperture_spin, aperture_box = self._pixels_row(APERTURES)
        self._group(
            rows,
            self.sizes_group,
            [(self.marker_size_label, marker_box), (self.aperture_label, aperture_box)],
        )

    def _autosnap_boxes(self) -> tuple[QCheckBox, ...]:
        return (
            self.autosnap_marker,
            self.autosnap_magnet,
            self.autosnap_tooltip,
            self.aperture_box,
        )

    def _pixels_row(self, sizes: tuple[int, int]) -> tuple[QSpinBox, QWidget]:
        """A size in pixels: a slider and its number, the number the value."""
        slider = QSlider(Qt.Orientation.Horizontal)
        spin = with_cad_numbers(QSpinBox())
        for control in (slider, spin):
            control.setRange(*sizes)
        slider.valueChanged.connect(spin.setValue)
        spin.valueChanged.connect(slider.setValue)
        spin.valueChanged.connect(self._changed)
        box = QWidget()
        line = QHBoxLayout(box)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(slider, 1)
        line.addWidget(spin)
        line.addWidget(QLabel("px"))
        return spin, box

    def _graphics_page(self, rows: QVBoxLayout) -> None:
        """Graphics, after the maintainer's mockup (`09-graphics.png`): what
        draws this session, read only; the graphics card and its API, applied
        at once (ADR 0034 D6.3, "After 02.7")."""
        self.session_group = QGroupBox()
        self.session_card_label = QLabel()
        self.session_card = QLabel()
        self.session_card.setObjectName("session_card")
        self.session_driver_label = QLabel()
        self.session_driver = QLabel()
        self.session_driver.setObjectName("session_driver")
        self.session_api_label = QLabel()
        self.session_api = QLabel()
        self.session_api.setObjectName("session_api")
        self.session_chosen_label = QLabel()
        self.session_chosen = QLabel()
        self.session_chosen.setObjectName("session_chosen")
        for value in (
            self.session_card,
            self.session_driver,
            self.session_api,
            self.session_chosen,
        ):
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setWordWrap(True)
        self.renderer_status = QLabel()
        self.renderer_status.setObjectName("renderer_status")
        self.renderer_status.setWordWrap(True)
        self._group(
            rows,
            self.session_group,
            [
                (self.session_card_label, self.session_card),
                (self.session_driver_label, self.session_driver),
                (self.session_api_label, self.session_api),
                (self.session_chosen_label, self.session_chosen),
            ],
            [self.renderer_status],
        )
        self.graphics_group = QGroupBox()
        self.card_label = QLabel()
        self.card = Dropdown("options.card")
        self.card.setObjectName("graphics_card")
        self.card.currentIndexChanged.connect(self._card_changed)
        self.renderer_label = QLabel()
        self.renderer = Dropdown("options.renderer")
        self.renderer.setObjectName("renderer")
        self.renderer.currentIndexChanged.connect(self._changed)
        self.check_button = QPushButton()
        self.check_button.setObjectName("check_cards")
        self.check_button.clicked.connect(self.check_cards)
        self.check_button.setEnabled(self._check_again is not None)
        self.antialias = QCheckBox()
        self.antialias.setObjectName("antialias")
        self.antialias.toggled.connect(self._changed)
        self.cards_status = QLabel()
        self.cards_status.setObjectName("cards_status")
        self.cards_status.setWordWrap(True)
        self.graphics_help = QLabel()
        self.graphics_help.setWordWrap(True)
        self._group(
            rows,
            self.graphics_group,
            [
                (self.card_label, self.card),
                (self.renderer_label, self.renderer),
                (None, self.check_button),
                (None, self.antialias),
            ],
            [self.cards_status, self.graphics_help],
        )

    def _color_fields(self) -> tuple[ColorField, ...]:
        return (
            self.crosshair_color,
            self.marker_color,
            self.command_line_color,
            self.block_editor_background,
        )

    def _group(
        self,
        rows: QVBoxLayout,
        group: QGroupBox,
        content: list[tuple[QLabel | None, QWidget]],
        notes: list[QLabel] | None = None,
    ) -> None:
        """``group`` added to ``rows``, holding a row per label and control:
        a muted label 200 px wide, wrapped when longer, so the controls of
        every group line up; then its control taking the free width (the
        brief's layout); a control without a label, a check box, across the
        group; then ``notes``, help across the group."""
        plain = QFont(group.font())
        # Set, not just copied, so the group's bold title is not inherited.
        plain.setBold(False)
        title = QFont(plain)
        title.setBold(True)
        # The title in bold, what the group holds not.
        group.setFont(title)
        form = QFormLayout(group)
        for label, control in content:
            control.setFont(plain)
            if label is None:
                form.addRow(control)
                continue
            label.setFont(plain)
            fix_width(label, LABEL_WIDTH)
            label.setWordWrap(True)
            control.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            form.addRow(label, control)
            self._labels.append(label)
        for note in notes or []:
            form.addRow(note)
            self._helps.append(note)
        rows.addWidget(group)

    def restyle(self) -> None:
        """Colors from the palette, the primary one fixed (ADR 0029 D3)."""
        colors = self.palette()
        shade = colors.color(QPalette.ColorRole.Window).darker(115).name()
        text = colors.color(QPalette.ColorRole.Text).name()
        line = colors.color(QPalette.ColorRole.Mid).name()
        muted = colors.color(QPalette.ColorRole.PlaceholderText).name()
        self.sidebar.setStyleSheet(
            f"QListWidget {{ background-color: {shade}; border: 1px solid {line}; }}"
            f"QListWidget::item {{ color: {text}; border-bottom: 1px solid {line}; }}"
            f"QListWidget::item:selected {{ background-color: {PRIMARY}; color: white; }}"
        )
        self.ok_button.setStyleSheet(
            f"QPushButton {{ background-color: {PRIMARY}; color: white; font-weight: bold; "
            f"border: 1px solid {PRIMARY}; border-radius: 2px; padding: 6px 12px; }}"
        )
        for label in self._labels + self._helps:
            label.setStyleSheet(f"color: {muted};")
        for field in self._color_fields():
            field.restyle()

    def retranslate(self) -> None:
        self.setWindowTitle(tr("Options"))
        for row in range(self.sidebar.count()):
            item = self.sidebar.item(row)
            item.setText(section_title(item.data(Qt.ItemDataRole.UserRole)))
        self.reset_button.setText(tr("Reset section"))
        self.ok_button.setText(tr("OK"))
        self.apply_button.setText(tr("Apply"))
        self.cancel_button.setText(tr("Cancel"))
        self.language_group.setTitle(tr("Language"))
        self.language_label.setText(tr("Interface language"))
        self.theme_group.setTitle(tr("Theme"))
        self.theme_label.setText(tr("Theme"))
        self.font_title.set_title(tr("Interface font"))
        self.font_family_label.setText(tr("Font"))
        self.font_mode_label.setText(tr("Size"))
        self.font_size_label.setText(tr("Size in points"))
        self.font_size_box.set_names(
            tr("Font size, in points"), tr("Smaller font"), tr("Larger font")
        )
        self.font_sections.retranslate()
        self.font_help.setText(
            tr(
                "Changes are seen at once; Cancel undoes them. "
                "The texts of the drawing are not affected."
            )
        )
        self.right_click_group.setTitle(tr("Right-click in model space"))
        self.right_click_label.setText(tr("With nothing selected"))
        self.during_command_label.setText(tr("During a command"))
        self.zoom_group.setTitle(tr("Zoom"))
        self.zoom_wheel_reversed.setText(tr("Reverse wheel zoom (ZOOMWHEEL)"))
        self.zoom_factor_label.setText(tr("Zoom factor"))
        self.zoom_spin.setAccessibleName(tr("Zoom factor"))
        self.zoom_slider.setAccessibleName(tr("Zoom factor"))
        self.zoom_unit.setText(tr("% per notch"))
        self.crosshair_group.setTitle(tr("Crosshair"))
        self.size_label.setText(tr("Size"))
        self.size_spin.setAccessibleName(tr("Crosshair size, in percent"))
        self.size_slider.setAccessibleName(tr("Crosshair size, in percent"))
        self.size_help.setText(
            tr("Percent of the drawing area. At 100 % the lines cross the whole screen.")
        )
        self.preview_caption.setText(tr("Preview"))
        self.preview.retranslate()
        self.type_label.setText(tr("Type"))
        self.crosshair_color_label.setText(tr("Crosshair color"))
        self.marker_color_label.setText(tr("Object-snap marker color"))
        self.command_line_color_label.setText(tr("Command-line text color"))
        self.colors_help.setText(
            tr("Leave the color empty to keep the viewport's automatic contrast.")
        )
        self.block_editor_group.setTitle(tr("Block editor"))
        self.block_editor_label.setText(tr("Background color"))
        self.lineweight_group.setTitle(tr("Lineweight"))
        self.lineweight_default_label.setText(tr("Default lineweight (LWDEFAULT)"))
        self.lineweight_scale_label.setText(tr("Display scale in model space"))
        self.lineweight_scale.setAccessibleName(tr("Lineweight display scale, in percent"))
        self.lineweight_help.setText(
            tr(
                "Lineweights show while a drawing's Show/Hide Lineweight is on, in the "
                "status bar (LWDISPLAY)."
            )
        )
        self.layouts_group.setTitle(tr("Layouts"))
        self.layout_paper_shown.setText(tr("Display the paper and its shadow"))
        self.layout_margins_shown.setText(tr("Display the printable area"))
        self.layout_background_label.setText(tr("Color around the paper"))
        self.layout_paper_label.setText(tr("Paper of a layout without one"))
        self.layouts_help.setText(
            tr("The drawing is not changed: a layout without a paper is only shown on this one.")
        )
        self.autosnap_group.setTitle(tr("AutoSnap settings"))
        self.autosnap_marker.setText(tr("Marker"))
        self.autosnap_magnet.setText(tr("Magnet"))
        self.autosnap_tooltip.setText(tr("Display AutoSnap tooltip"))
        self.aperture_box.setText(tr("Display AutoSnap aperture box (APBOX)"))
        self.autosnap_help.setText(
            tr(
                "The magnet locks the crosshair onto the snap point. Tab steps through the "
                "snaps under the cursor. The marker's color is in Display."
            )
        )
        self.sizes_group.setTitle(tr("Sizes"))
        self.marker_size_label.setText(tr("AutoSnap marker size"))
        self.marker_size_spin.setAccessibleName(tr("AutoSnap marker size, in pixels"))
        self.aperture_label.setText(tr("Aperture size (APERTURE)"))
        self.aperture_spin.setAccessibleName(tr("Aperture size, in pixels"))
        self.pickbox_group.setTitle(tr("Pickbox size"))
        self.pickbox_label.setText(tr("Pickbox size (PICKBOX)"))
        self.pickbox_spin.setAccessibleName(tr("Pickbox size, in pixels"))
        self.pickbox_help.setText(
            tr(
                "While a command asks you to select objects, the cursor is the pickbox "
                "alone; the crosshair comes back when the selection ends."
            )
        )
        self.lasso_group.setTitle(tr("Selection modes"))
        self.lasso.setText(tr("Allow press and drag for Lasso"))
        self.lasso_help.setText(
            tr(
                "Press in empty space and drag: to the right, a window lasso; to the left, "
                "a crossing lasso; Space cycles window, crossing and fence. Off, the drag "
                "draws a rectangle."
            )
        )
        self.session_group.setTitle(tr("This session"))
        self.session_card_label.setText(tr("Graphics card"))
        self.session_driver_label.setText(tr("Driver"))
        self.session_api_label.setText(tr("Graphics API"))
        self.session_chosen_label.setText(tr("Chosen by"))
        session = self._session
        self.session_card.setText(session.adapter if session.gpu else tr("CPU (no graphics card)"))
        self.session_driver.setText(session.driver if session.gpu and session.driver else "—")
        self.session_api.setText(renderer_title(session.backend) if session.backend else "—")
        self.session_chosen.setText(chosen_by_title(self._chosen_by))
        self.graphics_group.setTitle(tr("Choice"))
        self.card_label.setText(tr("Graphics card"))
        self.renderer_label.setText(tr("Graphics API"))
        self.check_button.setText(tr("Check the graphics cards again"))
        self.antialias.setText(tr("Smooth lines on the graphics card (antialiasing)"))
        # Why the CPU draws, when it does; what draws is in the rows above.
        why = "" if session.gpu else self._renderer_status
        self.renderer_status.setText(why)
        self.renderer_status.setVisible(bool(why))
        self.graphics_help.setText(
            tr(
                "Changes apply at once. Automatic draws with the dedicated graphics card "
                "when it passes a check, then the integrated one, and on the CPU otherwise. "
                "Antialiasing can halve the speed on older cards. For one session, "
                "--safe-mode draws on the CPU, and the ARQ_GPU_VIEWPORT variable (dx12, "
                "vulkan, opengl or metal) overrides this page, for developers."
            )
        )
        for field in self._color_fields():
            field.retranslate()
        self._fill()

    def _fill(self) -> None:
        """The controls' items and values, from ``pending``."""
        self._filling = True
        try:
            self.language.clear()
            self.language.addItem(tr("System language"), "")
            # Each language by its own name, readable whichever is active.
            for pack in available_languages():
                self.language.addItem(pack.name, pack.code)
            self.language.setCurrentIndex(max(0, self.language.findData(self.pending.language)))
            self.theme.clear()
            for theme in THEMES:
                self.theme.addItem(theme_title(theme), theme)
            self.theme.setCurrentIndex(max(0, self.theme.findData(self.pending.theme)))
            self._fill_font()
            self.right_click.clear()
            self.right_click.addItem(tr("Show the context menu"), "menu")
            self.right_click.addItem(tr("Repeat the last command"), "repeat")
            self.right_click.setCurrentIndex(
                max(0, self.right_click.findData(self.pending.right_click))
            )
            self.during_command.clear()
            for value, title in zip(
                RIGHT_CLICK_COMMANDS,
                (
                    tr("Acts as Enter"),
                    tr("Shortcut menu: always enabled"),
                    tr("Shortcut menu: enabled when command options are present"),
                ),
                strict=True,
            ):
                self.during_command.addItem(title, value)
            self.during_command.setCurrentIndex(
                max(0, self.during_command.findData(self.pending.right_click_command))
            )
            self.zoom_wheel_reversed.setChecked(self.pending.zoom_wheel_reversed)
            self.zoom_spin.setValue(self.pending.zoom_factor)
            self.size_spin.setValue(self.pending.crosshair_size)
            self.crosshair_type.clear()
            for kind, title in zip(
                CROSSHAIR_TYPES, (tr("Crosshair"), tr("Arrow"), tr("Small cross")), strict=True
            ):
                self.crosshair_type.addItem(title, kind)
            self.crosshair_type.setCurrentIndex(
                max(0, self.crosshair_type.findData(self.pending.crosshair_type))
            )
            for field in self._color_fields():
                field.set_value(getattr(self.pending, self._field_name(field)))
            self.lineweight_default.clear()
            for mm in LINEWEIGHTS_MM:
                self.lineweight_default.addItem(f"{mm:.2f} mm", mm)
            self.lineweight_default.setCurrentIndex(
                max(0, self.lineweight_default.findData(self.pending.lineweight_default))
            )
            self.lineweight_scale.setValue(self.pending.lineweight_scale)
            self.layout_paper_shown.setChecked(self.pending.layout_paper_shown)
            self.layout_margins_shown.setChecked(self.pending.layout_margins_shown)
            self.layout_paper.clear()
            for key, (width, height) in PAPERS.items():
                size = f"{width:g} \N{MULTIPLICATION SIGN} {height:g} mm"
                self.layout_paper.addItem(f"{key} ({size})", key)
            self.layout_paper.setCurrentIndex(
                max(0, self.layout_paper.findData(self.pending.layout_paper))
            )
            self._fill_cards()
            self.antialias.setChecked(self.pending.antialias)
            self.autosnap_marker.setChecked(self.pending.autosnap_marker)
            self.autosnap_magnet.setChecked(self.pending.autosnap_magnet)
            self.autosnap_tooltip.setChecked(self.pending.autosnap_tooltip)
            self.aperture_box.setChecked(self.pending.aperture_box)
            self.marker_size_spin.setValue(self.pending.marker_size)
            self.aperture_spin.setValue(self.pending.aperture)
            self.pickbox_spin.setValue(self.pending.pickbox)
            self.lasso.setChecked(self.pending.lasso)
        finally:
            self._filling = False
        self.apply_button.setEnabled(self.pending != self.applied)
        self.preview.set_crosshair(self.pending.crosshair)

        self._show_font(self.pending)

    # The interface's font (ADR 0068)

    def _fill_font(self) -> None:
        families = font_families()
        self.font_family.clear()
        self.font_family.addItem(tr("Default (the system's)"), "")
        for family in families:
            self.font_family.addItem(family, family)
        choose_family(self.font_family, self.pending.font_family)
        self.font_mode.clear()
        self.font_mode.addItem(tr("Automatic, by the monitor"), True)
        self.font_mode.addItem(tr("Chosen by me"), False)
        self.font_sections.fill(families)
        self._fill_font_size()

    def _fill_font_size(self) -> None:
        """The sizes' controls, from ``pending``: by the monitor, the size
        it gives; the sections left alone, the general one."""
        was, self._filling = self._filling, True
        try:
            chosen, own = self.pending.font_size, self._interface_font
            self.font_mode.setCurrentIndex(1 if chosen else 0)
            automatic = own.automatic_size if own is not None else points(self.font())
            self.font_size_box.show_size(chosen or automatic)
            if chosen:
                note = tr("on every monitor")
            elif own is not None and own.small:
                note = tr("15 % smaller on this monitor")
            else:
                note = tr("the system's size")
            self.font_note.setText(note)
            self.font_sections.show_fonts(self.pending.font_sections, chosen or automatic)
        finally:
            self._filling = was
        count = len(self.pending.font_sections)
        if count == 0:
            title = tr("Font by section")
        elif count == 1:
            title = tr("Font by section (1 customized)")
        else:
            title = tr("Font by section ({count} customized)", count=count)
        self.sections_title.set_title(title)

    def _font_changed(self) -> None:
        if not self._filling:
            self._choose_font(font_family=str(self.font_family.currentData() or ""))

    def _font_mode_changed(self) -> None:
        if not self._filling:
            automatic = bool(self.font_mode.currentData())
            self._choose_font(font_size=0.0 if automatic else self.font_size.value())

    def _font_size_changed(self, size: float) -> None:
        # Changing it leaves Automatic.
        self._choose_font(font_size=size)

    def _font_sections_changed(self) -> None:
        self._choose_font(font_sections=self.font_sections.chosen)

    def _choose_font(self, **chosen: Any) -> None:
        """The font pending, unlike the other settings seen at once."""
        self.pending = replace(self.pending, **chosen)
        self.apply_button.setEnabled(self.pending != self.applied)
        self._fill_font_size()
        self._show_font(self.pending)

    def _show_font(self, values: Options) -> None:
        if self._interface_font is not None:
            self._interface_font.choose(values.font_family, values.font_size, values.font_sections)

    # Graphics cards (ADR 0034, "After 02.7")

    def _states(self, card: str) -> list[CardState]:
        """The surveyed states of ``card``, every card's for Automatic."""
        states = self._survey or ()
        return [s for s in states if card == AUTOMATIC or s.name == card]

    def _fill_cards(self) -> None:
        """The card list: Automatic, the CPU, then each card the survey
        found, a card none of whose APIs draws disabled; then its APIs."""
        was = self._filling
        self._filling = True
        try:
            self.card.clear()
            self.card.addItem(tr("Automatic"), AUTOMATIC)
            self.card.addItem(tr("CPU (no graphics card)"), CPU)
            names: list[str] = []
            for state in self._survey or ():
                if state.name not in names:
                    names.append(state.name)
                    kind = card_kind(state.device_type)
                    self.card.addItem(f"{state.name} ({kind})", state.name)
                    usable = any(s.usable for s in self._states(state.name))
                    self._enable(self.card, self.card.count() - 1, usable)
            wanted = self.pending.graphics_card
            if self.card.findData(wanted) < 0:
                # A card chosen before, not found now.
                self.card.addItem(tr("{card} (not found)", card=wanted), wanted)
                self._enable(self.card, self.card.count() - 1, False)
            self.card.setCurrentIndex(self.card.findData(wanted))
            self._fill_apis()
        finally:
            self._filling = was

    def _fill_apis(self) -> None:
        """The API list for the card chosen: Automatic and each API, one
        on which the card cannot draw disabled; the reasons in a line below."""
        was = self._filling
        self._filling = True
        try:
            card = self.card.currentData() or AUTOMATIC
            self.renderer.clear()
            self.renderer.addItem(tr("Automatic"), AUTOMATIC)
            reasons: list[str] = []
            for backend in renderer_settings()[2:]:
                self.renderer.addItem(renderer_title(backend), backend)
                if self._survey is None or card == CPU:
                    continue
                states = [s for s in self._states(card) if s.backend == backend]
                if any(s.usable for s in states):
                    continue
                if card == AUTOMATIC and not states:
                    continue  # no card listed on it: Automatic tries its own
                why = next((s.reason for s in states), not_offered(backend))
                if card == AUTOMATIC and states:
                    # Which card "this card" is, when none is chosen.
                    why = f"{why} ({states[0].name})"
                self._enable(self.renderer, self.renderer.count() - 1, False, why)
                reasons.append(tr("{api}: {why}.", api=renderer_title(backend), why=why))
            self.renderer.setEnabled(card != CPU)
            self.renderer.setCurrentIndex(max(0, self.renderer.findData(self.pending.renderer)))
            if self._survey is None:
                self.cards_status.setText(tr("Checking the graphics cards…"))
            else:
                self.cards_status.setText(" ".join(reasons))
            self.cards_status.setVisible(bool(self.cards_status.text()))
        finally:
            self._filling = was

    @staticmethod
    def _enable(combo: QComboBox, row: int, enabled: bool, why: str = "") -> None:
        """Row ``row`` of ``combo`` enabled or not, saying why."""
        item = combo.model().item(row)  # type: ignore[attr-defined]
        item.setEnabled(enabled)
        if why:
            item.setToolTip(why)

    def _card_changed(self) -> None:
        if self._filling:
            return
        self._fill_apis()
        self._changed()

    def check_cards(self) -> None:
        """Checks every graphics card again, in the background; the lists
        follow when the answer comes."""
        if self._check_again is None:
            return
        self._survey = None
        self.check_button.setEnabled(False)
        self._fill_apis()
        self._check_again(self.set_survey)

    def set_survey(self, states: Sequence[CardState]) -> None:
        """The cards as checked: the lists filled from them."""
        self._survey = list(states)
        self.check_button.setEnabled(self._check_again is not None)
        self._fill_cards()

    def _field_name(self, field: ColorField) -> str:
        """The setting a color field edits."""
        names = {
            id(self.crosshair_color): "crosshair_color",
            id(self.marker_color): "marker_color",
            id(self.command_line_color): "command_line_color",
            id(self.block_editor_background): "block_editor_background",
            id(self.layout_background): "layout_background",
        }
        return names[id(field)]

    # Sections

    def section(self) -> str:
        """The section shown."""
        item = self.sidebar.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else ""

    def _show_section(self, row: int) -> None:
        if row >= 0:
            self.pages.setCurrentIndex(row)

    def next_section(self, step: int) -> None:
        """The section ``step`` rows down the sidebar (up when negative),
        wrapping around: Ctrl+Tab, Ctrl+PgDn and back (ADR 0029 D3)."""
        count = self.sidebar.count()
        self.sidebar.setCurrentRow((self.sidebar.currentRow() + step) % count)

    # Changes

    def _changed(self) -> None:
        if self._filling:
            return
        language = self.language.currentData()
        theme = self.theme.currentData()
        right_click = self.right_click.currentData()
        during = self.during_command.currentData()
        kind = self.crosshair_type.currentData()
        lineweight = self.lineweight_default.currentData()
        paper = self.layout_paper.currentData()
        renderer = self.renderer.currentData()
        card = self.card.currentData()
        colors: dict[str, Any] = {
            self._field_name(field): field.value() for field in self._color_fields()
        }
        self.pending = replace(
            self.pending,
            language=str(language) if language is not None else "",
            theme=theme if theme in THEMES else self.pending.theme,
            right_click=right_click if right_click in RIGHT_CLICKS else self.pending.right_click,
            right_click_command=(
                during if during in RIGHT_CLICK_COMMANDS else self.pending.right_click_command
            ),
            zoom_wheel_reversed=self.zoom_wheel_reversed.isChecked(),
            zoom_factor=self.zoom_spin.value(),
            crosshair_size=self.size_spin.value(),
            crosshair_type=kind if kind in CROSSHAIR_TYPES else self.pending.crosshair_type,
            lineweight_default=(
                float(lineweight) if lineweight is not None else self.pending.lineweight_default
            ),
            lineweight_scale=self.lineweight_scale.value(),
            layout_paper_shown=self.layout_paper_shown.isChecked(),
            layout_margins_shown=self.layout_margins_shown.isChecked(),
            layout_paper=paper if paper in PAPERS else self.pending.layout_paper,
            graphics_card=str(card) if card else self.pending.graphics_card,
            renderer=renderer if renderer in renderer_settings() else self.pending.renderer,
            antialias=self.antialias.isChecked(),
            autosnap_marker=self.autosnap_marker.isChecked(),
            autosnap_magnet=self.autosnap_magnet.isChecked(),
            autosnap_tooltip=self.autosnap_tooltip.isChecked(),
            aperture_box=self.aperture_box.isChecked(),
            marker_size=self.marker_size_spin.value(),
            aperture=self.aperture_spin.value(),
            pickbox=self.pickbox_spin.value(),
            lasso=self.lasso.isChecked(),
            **colors,
        )
        self.apply_button.setEnabled(self.pending != self.applied)
        self.preview.set_crosshair(self.pending.crosshair)

    def reset_section(self) -> None:
        """The section's settings back to their defaults, pending until
        applied."""
        defaults = {key: getattr(DEFAULTS, key) for key in SECTIONS[self.section()]}
        self.pending = replace(self.pending, **defaults)
        self._fill()

    def apply(self) -> None:
        """Applies what is pending and stays open."""
        if self.pending == self.applied:
            return
        self._apply(self.pending)
        self.applied = self.pending
        # A language just applied names everything again.
        self.retranslate()

    def ok(self) -> None:
        self.apply()
        self.accept()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        # A theme applied reaches the dialog as a new palette; one can come
        # while it is built, before its widgets exist.
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "language_label"):
            self.restyle()

    # Remembered between openings

    def _saved_size(self) -> QSize:
        saved = self._settings.value(SIZE_SETTING) if self._settings is not None else None
        return saved if isinstance(saved, QSize) and saved.isValid() else SIZE

    def show_lineweights(self) -> None:
        """Opens at Display's lineweights."""
        self.sidebar.setCurrentRow(list(SECTIONS).index("display"))
        page = self.pages.currentWidget()
        assert isinstance(page, QScrollArea)
        # Once laid out: before the dialog shows, nothing has its place.
        QTimer.singleShot(0, page, lambda: page.ensureWidgetVisible(self.lineweight_group))

    def _saved_section(self) -> int:
        saved = self._settings.value(SECTION_SETTING) if self._settings is not None else None
        keys = list(SECTIONS)
        return keys.index(saved) if saved in keys else 0

    def done(self, result: int) -> None:
        if self._settings is not None:
            self._settings.setValue(SIZE_SETTING, self.size())
            self._settings.setValue(SECTION_SETTING, self.section())
        # Cancelled: what was seen but not applied goes.
        self._show_font(self.applied)
        super().done(result)
