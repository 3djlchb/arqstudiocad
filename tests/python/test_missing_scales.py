"""The annotations a viewport leaves out for lack of its scale (ADR 0073 D3,
D4, delivery 7): said by whatever gives it one, offered in a notice that can
point at them, in its menu and in Properties; given to all by themselves with
ANNOAUTOSCALE; and the nearest scale, a click away after a zoom."""

from pathlib import Path
from typing import Any

import pytest
from annotation_samples import Places, annotated_file
from layout_samples import sheet_file
from PySide6.QtCore import QPointF, QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, FakeView
from test_layouts_window import make_window, said
from test_trim import Harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadDocument, CadError
from arqstudiocad.events import AutoScaleChanged, LanguageChanged, ViewportsScaled
from arqstudiocad.i18n import set_language
from arqstudiocad.missing_scales import (
    MissingScales,
    missing_scales,
    missing_text,
    viewports_scaled,
)
from arqstudiocad.ui.main_window import AUTO_SCALE_SETTING, MainWindow
from arqstudiocad.ui.missing_scales_notice import (
    MissingScalesOffer,
    Pointed,
    ScaleNotice,
    _distance,
)

#: What the viewport, from (-3.5, -2) to (11.5, 8), shows at 1:50: two texts
#: at 1:100 and one at both; another is far from it.
NOTES: dict[str, Places] = {
    "KITCHEN": {100: (1.0, 2.0)},
    "BEDROOM": {100: (1.0, 4.0)},
    "BOTH": {50: (3.5, 2.0), 100: (3.5, 2.0)},
    "FAR": {100: (500.0, 2.0)},
}
LACKING = "2 annotations of this viewport lack 1:50, and do not show."


#: The texts of the drawing each test opened, by what they say.
KNOWN: dict[str, int] = {}


def known_texts(document: CadDocument) -> CadDocument:
    """``document``, whose texts are looked for from the Model tab once."""
    front = document.front_layout
    document.bring_to_front(None)
    texts = ((e.text, e.id) for e in document.get_entities())
    KNOWN.clear()
    KNOWN.update({text.content: each for text, each in texts if text is not None})
    document.bring_to_front(front)
    return document


def the_viewport(document: CadDocument) -> int:
    return document.layout_viewports(document.layouts[0].id)[0].id


def has(document: CadDocument, *texts: str) -> set[float]:
    """The scales the texts have, together."""
    held = document.annotations.of_objects([KNOWN[text] for text in texts])
    return {reduction for _name, reduction, objects in held.scales if objects}


class Sheet:
    """A window with the sheet in front and its viewport selected."""

    def __init__(self, qtbot: QtBot, folder: Path, notes: dict[str, Places] | None = None) -> None:
        self.window: MainWindow = make_window(qtbot)
        path = annotated_file(folder, NOTES if notes is None else notes, True)
        self.document = known_texts(self.window.session.open_document(path))
        self.viewport = the_viewport(self.document)
        self.window.session.select(self.document, [self.viewport])
        self.lines = said(self.window)
        self.qtbot = qtbot

    def scale(self, reduction: float) -> None:
        self.window.viewport_tools.scale_to(reduction)
        QTest.qWait(1)  # offered once the change has ended

    @property
    def offer(self) -> MissingScalesOffer:
        offer = self.window.missing_scales
        assert offer is not None
        return offer

    @property
    def shown(self) -> ScaleNotice | None:
        offer = self.window.missing_scales
        return None if offer is None else offer.notice

    @property
    def notice(self) -> ScaleNotice:
        assert self.shown is not None and self.shown.isVisible()
        return self.shown

    @property
    def pointed(self) -> Pointed:
        assert self.offer.pointed is not None
        return self.offer.pointed

    def middle(self, text: str) -> QPointF:
        """Where ``text`` is pointed at, in the view."""
        path = self.pointed.paths()[KNOWN[text]][0]
        across, up = [x for x, _ in path], [y for _, y in path]
        return QPointF((min(across) + max(across)) / 2, (min(up) + max(up)) / 2)

    def click(self, at: QPointF) -> None:
        pane = self.pointed.pane
        QTest.mouseClick(pane, Qt.MouseButton.LeftButton, pos=at.toPoint())


@pytest.fixture
def sheet(qtbot: QtBot, tmp_path: Path) -> Sheet:
    return Sheet(qtbot, tmp_path)


# What the core says


def test_what_a_viewport_leaves_out(tmp_path: Path) -> None:
    document = known_texts(CadApplication().open_document(annotated_file(tmp_path, NOTES, True)))
    viewport, known = the_viewport(document), KNOWN
    seen = document.annotations.through(viewport)
    assert seen == document.annotations.through(viewport)
    assert (seen.scale.name, seen.scale.reduction, seen.listed) == ("1:50", 50.0, True)
    assert (seen.shown, seen.unable) == (1, 0)
    assert seen.lacking == [known["KITCHEN"], known["BEDROOM"]]
    assert "1:50" in repr(seen)
    reduction, without = document.annotations.without(viewport)
    assert (reduction, len(without)) == (50.0, 3), "the far one too"
    document.annotations.set_current("1:100")
    assert document.annotations.without() == (100.0, [])
    places = document.annotations.places_given(viewport, seen.lacking)
    assert len(places) == 2 and all(places)
    assert document.annotations.through(viewport) == seen, "nothing changed"
    document.change_viewports([viewport], reduction=100.0)
    assert seen != document.annotations.through(viewport)
    for ask in (document.annotations.through, document.annotations.without):
        with pytest.raises(CadError):
            ask(known["FAR"])
    with pytest.raises(CadError):
        document.annotations.places_given(known["FAR"], [])


def test_what_is_said_counts_them(tmp_path: Path) -> None:
    document = known_texts(CadApplication().open_document(annotated_file(tmp_path, NOTES, True)))
    viewport, known = the_viewport(document), KNOWN
    missing = missing_scales(document, [viewport])
    assert missing is not None and missing_text(missing) == LACKING
    document.annotations.change_scales([known["KITCHEN"]], [50.0], [])
    missing = missing_scales(document, [viewport])
    assert missing is not None
    assert missing_text(missing) == "1 annotation of this viewport lacks 1:50, and does not show."
    # Two viewports that see the same: it is one annotation still.
    frame = ((10.0, 10.0), (310.0, 210.0))
    view = ((0.0, 0.0, 1.0), (4.0, 3.0), 10.0)
    made, _ = document.add_viewports([frame], view=view)
    document.change_viewports(made, reduction=50.0)
    both = missing_scales(document, [viewport, *made])
    assert both is not None and both.lacking == missing.lacking
    assert missing_text(both) == "1 annotation of these viewports lacks 1:50, and does not show."
    document.annotations.change_scales([known["KITCHEN"]], [], [50.0])
    both = missing_scales(document, [viewport, *made])
    assert both is not None
    assert missing_text(both) == "2 annotations of these viewports lack 1:50, and do not show."
    document.change_viewports(made, reduction=100.0)
    assert missing_scales(document, [viewport, *made]) is None, "at two scales"
    assert missing_scales(document, made) is None
    assert missing_scales(document, []) is None


def test_what_cannot_be_given_it_is_said_too() -> None:
    def said(lacking: int, unable: int) -> str:
        return missing_text(MissingScales((1,), "1:50", 50.0, tuple(range(lacking)), unable, True))

    assert said(2, 0) == LACKING
    more = "Not given to 1: leaders, tolerances and some dimensions do not take scales yet."
    assert said(2, 1) == f"3{LACKING[1:]} {more}"
    assert said(0, 1).startswith("1 annotation of this viewport lacks 1:50")


# The commands say it


def opened(folder: Path) -> tuple[Harness, CadDocument, int]:
    harness = Harness()
    document = known_texts(harness.session.open_document(annotated_file(folder, NOTES, True)))
    viewport = the_viewport(document)
    harness.session.select(document, [viewport])
    return harness, document, viewport


def test_vpscale_says_those_left_out(tmp_path: Path) -> None:
    harness, document, viewport = opened(tmp_path)
    scaled: list[ViewportsScaled] = []
    harness.bus.subscribe(ViewportsScaled, scaled.append)
    harness.run("VPSCALE", "1:100")
    assert harness.messages()[-1] == "Scale 1:100; the view is locked."
    assert scaled == []
    harness.run("VPSCALE", "1:50")
    assert harness.messages()[-2:] == ["Scale 1:50; the view is locked.", LACKING]
    assert scaled == [ViewportsScaled(document.id, (viewport,))]
    assert has(document, "KITCHEN") == {100.0}, "nothing is given by itself"


def test_a_new_viewport_says_it_too(tmp_path: Path) -> None:
    harness, document, _ = opened(tmp_path)
    harness.session.edit(document, lambda d: d.delete_entities([KNOWN["FAR"]]))
    scales = len(harness.messages())
    harness.run("MVIEW", "10,10", "210,170")
    new = harness.messages()[scales:]
    assert any("lack" in line and "do not show" in line for line in new), new


NEW = ("1,1", "5,5", "", "S", "1:50", "300,200")


@pytest.mark.parametrize("way", ["object", "polygonal", "new"])
def test_so_does_every_way_of_making_one(tmp_path: Path, way: str) -> None:
    harness, document, _ = opened(tmp_path)
    harness.session.edit(document, lambda d: d.delete_entities([KNOWN["FAR"]]))
    harness.session.clear_selection(document)
    before, count = len(harness.messages()), len(document.layout_viewports(document.layouts[0].id))
    if way == "object":
        corners = [(10.0, 10.0), (210.0, 10.0), (210.0, 170.0), (10.0, 170.0)]
        edge, changes = document.add_polyline([(each, 0.0) for each in corners], True)
        harness.session.report(document, changes)
        harness.run("MVIEW", "O")
        harness.runner.answer_entity(edge, (10.0, 100.0))
    elif way == "polygonal":
        harness.run("MVIEW", "P", "10,10", "210,10", "210,170", "10,170", "C")
    else:
        harness.runner.context.ui = FakeUi(the_view=FakeView())
        harness.run("MVIEW", "NE", *NEW)
    assert len(document.layout_viewports(document.layouts[0].id)) == count + 1
    new = harness.messages()[before:]
    assert any("lack 1:50, and do not show" in line for line in new), new


def test_a_new_layout_says_it_too(tmp_path: Path) -> None:
    harness, document, _ = opened(tmp_path)
    harness.session.edit(document, lambda d: d.delete_entities([KNOWN["FAR"]]))
    harness.session.show_layout(document, None)
    harness.runner.context.layout_paper = lambda: ((260.0, 180.0), (5.0, 5.0, 5.0, 5.0))
    harness.run("LAYOUTNEW")
    assert "lack 1:50, and do not show" in harness.messages()[-1]
    # One of the templates, whose viewports show the model as it does.
    before = len(harness.messages())
    harness.run("LAYOUT", "T", "", "A4 with title block")
    new = harness.messages()[before:]
    assert any("of this viewport lack" in line for line in new), new


def test_those_at_other_scales_are_said_apart(tmp_path: Path) -> None:
    harness, document, viewport = opened(tmp_path)
    frame = ((10.0, 10.0), (310.0, 210.0))
    view = ((0.0, 0.0, 1.0), (4.0, 3.0), 9.7)
    made, _ = document.add_viewports([frame], view=view)
    assert not document.annotations.through(made[0]).listed, "at the scale of its zoom"
    said = viewports_scaled(harness.session, document, [viewport, *made])
    assert said.startswith(LACKING) and said.count("of this viewport") == 2
    harness.session.auto_scale.set_on(True)
    reduction = document.annotations.through(made[0]).scale.reduction
    said = viewports_scaled(harness.session, document, made)
    assert "added" not in said, "a scale nobody chose is given to nothing"
    assert reduction not in has(document, *NOTES)


def test_with_annoautoscale_all_of_them_take_it(tmp_path: Path) -> None:
    harness, document, viewport = opened(tmp_path)
    heard: list[bool] = []
    harness.bus.subscribe(AutoScaleChanged, lambda event: heard.append(event.on))
    assert not harness.session.auto_scale.on, "off at first"
    harness.run("ANNOAUTOSCALE", "7", "4")
    assert harness.messages()[-2:] == [
        "ANNOAUTOSCALE is 0 (off) or 1 (on).",
        "A scale chosen will be added to all the drawing's annotations.",
    ]
    assert harness.session.auto_scale.on
    steps = document.undo_name
    harness.run("VPSCALE", "1:10")
    assert harness.messages()[-1] == "Scale 1:10 added to 4."
    assert all(10.0 in has(document, text) for text in NOTES)
    assert document.undo_name == "VPSCALE" and steps != "VPSCALE"
    document.undo()
    assert not any(10.0 in has(document, text) for text in NOTES), "one undo step"
    assert document.annotations.of_viewport(viewport).name == "1:50"
    # And by the model's current scale.
    harness.session.show_layout(document, None)
    harness.run("CANNOSCALE", "1:10")
    assert harness.messages()[-1] == "Annotation scale: 1:10. Scale 1:10 added to 4."
    harness.run("CANNOSCALE", "1:100")
    assert harness.messages()[-1] == "Annotation scale: 1:100."
    harness.run("ANNOAUTOSCALE", "-4")
    assert harness.messages()[-1] == "Scales are no longer added by themselves."
    assert not harness.session.auto_scale.on
    harness.run("ANNOAUTOSCALE", "0")
    assert heard == [True, False], "told only when it changes"


def test_those_on_a_locked_layer_are_left_and_said(tmp_path: Path) -> None:
    harness, document, _ = opened(tmp_path)
    harness.session.auto_scale.set_on(True)
    layer, _ = document.create_layer("Notes")
    document.set_entity_layer([KNOWN["KITCHEN"]], layer)
    document.set_layer_locked(layer, True)
    harness.run("VPSCALE", "1:50")
    assert harness.messages()[-1] == (
        "Scale 1:50 added to 2. 1 was on a locked layer. "
        "1 annotation of this viewport lacks 1:50, and does not show."
    )
    assert has(document, "KITCHEN") == {100.0}


def test_cannoscale_says_how_many_lack_it(tmp_path: Path) -> None:
    harness, document, _ = opened(tmp_path)
    harness.session.show_layout(document, None)
    harness.run("CANNOSCALE", "1:50")
    assert harness.messages()[-1] == "Annotation scale: 1:50. 3 annotations lack it."
    known = KNOWN
    document.annotations.change_scales([known["KITCHEN"], known["FAR"]], [50.0], [])
    harness.run("CANNOSCALE", "1:100")
    harness.run("CANNOSCALE", "1:50")
    assert harness.messages()[-1] == "Annotation scale: 1:50. 1 annotation lacks it."


# The notice


def test_the_notice_comes_with_the_scale_and_gives_it(sheet: Sheet) -> None:
    sheet.scale(100.0)
    assert sheet.shown is None, "nothing lacks it"
    sheet.window.viewport_tools.scale_to(50.0)
    assert sheet.shown is None, "not before what gives it has ended"
    QTest.qWait(1)
    assert sheet.lines[-2:] == ["Scale 1:50; the view is locked.", LACKING]
    notice = sheet.notice
    assert notice.text.text() == LACKING
    buttons = [notice.point, notice.add, notice.close_button]
    assert [each.text() for each in buttons] == ["Point at Them", "Add 1:50", "Not Now"]
    assert all(each.isVisible() for each in buttons)
    pane = notice.parentWidget()
    assert pane is sheet.window.viewports[sheet.document.id]
    assert abs(notice.geometry().center().x() - pane.rect().center().x()) <= 1
    assert notice.geometry().bottom() < pane.height()
    notice.add.click()
    assert sheet.shown is None and sheet.lines[-1] == "Scale 1:50 added to 2."
    assert has(sheet.document, "KITCHEN", "BEDROOM") == {50.0, 100.0}
    assert has(sheet.document, "FAR") == {100.0}, "it is not seen there"
    sheet.window.session.report(sheet.document, sheet.document.undo())
    assert has(sheet.document, "KITCHEN", "BEDROOM") == {100.0}, "one undo step"
    assert sheet.document.annotations.of_viewport(sheet.viewport).name == "1:50"


def test_it_keeps_in_its_place(sheet: Sheet) -> None:
    sheet.scale(50.0)
    notice = sheet.notice
    pane = notice.parentWidget()
    assert pane is not None
    wide = notice.width()
    sheet.window.resize(1400, 800)
    QTest.qWait(1)
    assert abs(notice.geometry().center().x() - pane.rect().center().x()) <= 1
    foot = pane.height() - notice.geometry().bottom()
    pane.resize(wide // 2, 400)
    assert notice.width() <= pane.width(), "folded"
    assert pane.height() - notice.geometry().bottom() == foot


def test_pointed_at_any_can_be_left_out(sheet: Sheet) -> None:
    sheet.scale(50.0)
    known = KNOWN
    sheet.notice.point.click()
    assert sheet.document.entered_viewport == sheet.viewport
    pointed = sheet.pointed
    assert pointed.chosen == {known["KITCHEN"], known["BEDROOM"]}
    notice = sheet.notice
    assert not notice.point.isVisible() and notice.add.isEnabled()
    text = "They will be given 1:50: {} of 2. Click one to leave it out or put it back."
    assert notice.text.text() == text.format(2)
    colors = {item.color for item in pointed.pane.overlay().items if hasattr(item, "color")}
    assert (255, 138, 31, 255) in colors
    assert len(pointed.paths()[known["KITCHEN"]]) > 7, "its letters too"
    sheet.click(sheet.middle("KITCHEN"))
    assert pointed.chosen == {known["BEDROOM"]} and notice.text.text() == text.format(1)
    assert any(getattr(item, "dashed", False) for item in pointed.pane.overlay().items)
    assert sheet.window.session.selection(sheet.document) == (), "nothing is selected"
    sheet.click(sheet.middle("KITCHEN"))
    assert len(pointed.chosen) == 2
    for text_left in ("KITCHEN", "BEDROOM"):
        sheet.click(sheet.middle(text_left))
    assert not notice.add.isEnabled(), "none is left"
    sheet.click(sheet.middle("BEDROOM"))
    sheet.click(QPointF(5.0, 5.0))  # where there is none
    # Nor is a line picked: that from (0, 0) to (10, 0) of the model.
    paths = [pointed.paths()[known[each]][0] for each in ("KITCHEN", "BEDROOM")]
    left = min(x for x, _ in paths[0])
    low, high = (max(y for _, y in path) for path in paths)
    sheet.click(QPointF(left + (low - high) * 2, low + (low - high)))
    assert sheet.window.session.selection(sheet.document) == ()
    assert pointed.chosen == {known["BEDROOM"]}
    notice.add.click()
    assert sheet.lines[-1] == "Scale 1:50 added to 1."
    assert has(sheet.document, "BEDROOM") == {50.0, 100.0}
    assert has(sheet.document, "KITCHEN") == {100.0}
    assert sheet.shown is None and pointed.pane.pointed is None
    # The one left out was so on purpose: entering again says nothing.
    sheet.window.session.enter_viewport(sheet.document, None)
    sheet.window.session.enter_viewport(sheet.document, sheet.viewport)
    assert sheet.shown is None


def test_two_quick_clicks_leave_it_out_and_put_it_back(sheet: Sheet) -> None:
    sheet.scale(50.0)
    sheet.notice.point.click()
    pointed = sheet.pointed
    seen: list[int] = []
    pointed._changed = lambda: seen.append(len(pointed.chosen))
    at = sheet.middle("KITCHEN").toPoint()
    for click in (QTest.mouseClick, QTest.mouseDClick):  # as Qt tells of them
        click(pointed.pane, Qt.MouseButton.LeftButton, pos=at)
    assert seen == [1, 2]
    assert sheet.document.entered_viewport == sheet.viewport, "it does not leave it"


def test_they_are_drawn_where_the_view_goes(sheet: Sheet) -> None:
    sheet.scale(50.0)
    sheet.notice.point.click()
    pointed, before = sheet.pointed, sheet.middle("KITCHEN")
    kept = pointed.paths()
    assert pointed.paths() is kept, "made once for a view"
    pointed.pane.view.zoom_at(0.0, 0.0, 2.0)
    after = sheet.middle("KITCHEN")
    assert after.x() == pytest.approx(before.x() * 2, abs=1.0)


def test_esc_or_a_command_or_leaving_stops_pointing(sheet: Sheet) -> None:
    sheet.scale(50.0)
    session = sheet.window.session
    sheet.notice.point.click()
    QTest.keyClick(sheet.pointed.pane, Qt.Key.Key_Escape)
    assert sheet.offer.pointed is None and sheet.notice.text.text() == LACKING
    sheet.notice.point.click()
    assert sheet.offer.pointed is not None
    sheet.window.runner.execute("LINE")
    assert sheet.offer.pointed is None, "its clicks are the command's"
    sheet.notice.point.click()
    assert sheet.offer.pointed is None, "nor while it runs"
    sheet.notice.add.click()
    assert has(sheet.document, "KITCHEN") == {100.0}
    sheet.window.runner.cancel()
    sheet.notice.point.click()
    session.enter_viewport(sheet.document, None)
    assert sheet.offer.pointed is None and sheet.notice.isVisible()


def test_not_now_leaves_them_until_a_scale_is_chosen_again(sheet: Sheet) -> None:
    session = sheet.window.session
    sheet.scale(50.0)
    sheet.notice.close_button.click()
    assert sheet.shown is None and has(sheet.document, "KITCHEN") == {100.0}
    session.enter_viewport(sheet.document, sheet.viewport)
    assert sheet.shown is None
    sheet.scale(50.0)
    assert sheet.notice.text.text() == LACKING


def test_entering_a_viewport_says_what_it_left_out(sheet: Sheet) -> None:
    assert sheet.window.missing_scales is None, "not read until it is needed"
    session = sheet.window.session
    session.enter_viewport(sheet.document, sheet.viewport)
    assert sheet.notice.text.text() == LACKING
    # Another tab in front takes it away.
    session.show_layout(sheet.document, None)
    assert sheet.shown is None
    session.show_layout(sheet.document, sheet.document.layouts[0].id)
    assert sheet.shown is None
    session.enter_viewport(sheet.document, None)
    session.enter_viewport(sheet.document, sheet.viewport)
    assert sheet.notice.isVisible(), "nobody said not now"
    session.new_document()
    assert sheet.shown is None


def test_it_follows_what_changes_in_the_drawing(sheet: Sheet) -> None:
    sheet.scale(50.0)
    session, document, known = sheet.window.session, sheet.document, KNOWN
    session.edit(document, lambda d: d.delete_entities([known["KITCHEN"]]))
    assert sheet.notice.text.text() == (
        "1 annotation of this viewport lacks 1:50, and does not show."
    )
    session.edit(document, lambda d: d.delete_entities([known["BEDROOM"]]))
    assert sheet.shown is None
    session.report(document, document.undo())
    sheet.scale(50.0)
    assert sheet.notice.isVisible()
    session.edit(document, lambda d: d.change_viewports([sheet.viewport], reduction=100.0))
    assert sheet.shown is None, "it is at another scale"
    sheet.scale(50.0)
    session.edit(document, lambda d: d.change_viewports([sheet.viewport], reduction=10.0))
    assert sheet.shown is None, "though something lacks that one too"
    assert document.annotations.through(sheet.viewport).lacking
    sheet.scale(50.0)
    session.clear_selection(document)
    session.edit(document, lambda d: d.delete_entities([sheet.viewport]))
    assert sheet.shown is None
    session.report(document, document.undo())
    session.select(document, [sheet.viewport])
    sheet.scale(50.0)
    sheet.notice.close_button.click()
    assert sheet.offer._declined
    session.close(document)
    assert sheet.shown is None and not sheet.offer._declined


def test_after_adding_comes_the_next(sheet: Sheet) -> None:
    session, document = sheet.window.session, sheet.document
    frame, view = ((10.0, 10.0), (310.0, 210.0)), ((0.0, 0.0, 1.0), (500.0, 3.0), 10.0)
    made, changes = document.add_viewports([frame], view=view)
    session.report(document, changes)
    session.edit(document, lambda d: d.change_viewports(made, reduction=50.0))
    sheet.scale(50.0)
    sheet.offer.offer(document, made)
    sheet.notice.add.click()
    assert sheet.offer.missing is not None and sheet.offer.missing.lacking == (KNOWN["FAR"],)


def test_it_is_not_of_another_sheet(sheet: Sheet) -> None:
    session, document = sheet.window.session, sheet.document
    sheet.scale(50.0)
    other, changes = document.add_layout("Other", (420.0, 297.0), (5.0, 5.0, 5.0, 5.0))
    session.report(document, changes)
    session.show_layout(document, other)
    assert sheet.shown is None
    sheet.offer.offer(document, (sheet.viewport,))
    assert sheet.shown is None


def test_it_is_said_in_the_other_language(sheet: Sheet) -> None:
    sheet.scale(50.0)
    set_language("es")
    sheet.window.session.bus.publish(LanguageChanged("es"))
    assert sheet.notice.close_button.text() == "Ahora no"


def test_within_a_box_is_on_it() -> None:
    box = ((0.0, 0.0), (90.0, 0.0), (90.0, 60.0), (0.0, 60.0), (0.0, 0.0))
    assert _distance(box, (30.0, 30.0)) == 0.0
    assert _distance(box[:-1], (30.0, 30.0)) == 30.0, "open, only its lines"
    assert _distance(box, (100.0, 60.0)) == 10.0
    assert _distance(((5.0, 5.0), (5.0, 5.0)), (5.0, 8.0)) == 3.0


def test_several_at_once_wait_for_each_other(sheet: Sheet) -> None:
    session, document = sheet.window.session, sheet.document
    frame = ((10.0, 10.0), (310.0, 210.0))
    view = ((0.0, 0.0, 1.0), (4.0, 3.0), 10.0)
    made, changes = document.add_viewports([frame], view=view)
    session.report(document, changes)
    session.edit(document, lambda d: d.change_viewports(made, reduction=10.0))
    document.annotations.change_scales([KNOWN["BOTH"]], [], [50.0])
    session.select(document, [sheet.viewport])
    sheet.scale(50.0)
    session.clear_selection(document)
    session.select(document, made)
    sheet.scale(50.0)
    assert sheet.offer.missing is not None
    assert sheet.offer.missing.viewports == (sheet.viewport,)
    sheet.notice.close_button.click()
    assert sheet.offer.missing is not None and sheet.offer.missing.viewports == tuple(made)
    sheet.notice.add.click()
    assert sheet.shown is None
    # Both together: which one to look through nobody said.
    document.annotations.change_scales(list(KNOWN.values()), [100.0], [50.0])
    session.select(document, [sheet.viewport, *made])
    sheet.scale(50.0)
    assert "of these viewports" in sheet.notice.text.text()
    assert not sheet.notice.point.isVisible() and sheet.notice.add.isVisible()


# Its menu, Properties and the status bar


def missing_action(window: MainWindow) -> QAction | None:
    menu = QMenu()
    window.viewport_tools.add_missing_scales(menu)
    actions = menu.actions()
    assert len(actions) <= 1
    return actions[0] if actions else None


def test_the_menu_of_a_viewport_offers_it(sheet: Sheet) -> None:
    menu = QMenu(sheet.window)
    sheet.window._add_viewport_items(menu, sheet.document)
    assert "scale:missing" in {each.objectName() for each in menu.actions()}
    action = next(each for each in menu.actions() if each.objectName() == "scale:missing")
    assert action.text() == "Add 1:50 to Those That Lack It (2)"
    sheet.window.runner.execute("LINE")
    action.trigger()
    assert has(sheet.document, "KITCHEN") == {100.0}, "a command runs"
    sheet.window.runner.cancel()
    action.trigger()
    assert sheet.lines[-1] == "Scale 1:50 added to 2."
    assert has(sheet.document, "KITCHEN", "BEDROOM") == {50.0, 100.0}
    after = QMenu(sheet.window)
    sheet.window._add_viewport_items(after, sheet.document)
    assert "scale:missing" not in {each.objectName() for each in after.actions()}


def test_properties_counts_them_and_gives_it(sheet: Sheet) -> None:
    panel = sheet.window.properties_panel
    row = "Without it, not seen"

    def rows() -> dict[str, Any]:
        return dict(panel.rows())

    assert rows()["With it"] == "1"
    assert rows()[row] == "2: double-click to add 1:50"
    panel.grid.property_edited.emit("viewport.give_scale", "__edit_in_dialog__")
    assert sheet.lines[-1] == "Scale 1:50 added to 2."
    assert (rows()["With it"], rows()[row]) == ("3", "0")
    # Of several nothing is said, nor where there are none.
    session, document = sheet.window.session, sheet.document
    made, changes = document.add_viewports([((10.0, 10.0), (60.0, 60.0))])
    session.report(document, changes)
    session.select(document, made)
    assert "With it" not in rows()


def test_the_scale_of_a_zoom_is_said_and_not_offered(sheet: Sheet) -> None:
    session, document = sheet.window.session, sheet.document
    frame, view = ((10.0, 10.0), (310.0, 210.0)), ((0.0, 0.0, 1.0), (4.0, 3.0), 9.7)
    made, changes = document.add_viewports([frame], view=view)
    session.report(document, changes)
    session.clear_selection(document)
    session.select(document, made)
    rows = dict(sheet.window.properties_panel.rows())
    assert rows["Without it, not seen"] == "3"
    assert missing_action(sheet.window) is None
    session.enter_viewport(document, made[0])
    assert sheet.shown is None


def test_a_drawing_without_annotations_says_nothing(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot)
    document = window.session.open_document(sheet_file(tmp_path, True))
    window.session.select(document, [the_viewport(document)])
    assert "With it" not in dict(window.properties_panel.rows())


def test_after_a_zoom_a_click_takes_the_nearest(sheet: Sheet) -> None:
    window, document = sheet.window, sheet.document
    switch = window.viewport_switch
    sheet.scale(50.0)
    assert not switch.nearest.isVisible()
    now = document.layout_viewports(document.layouts[0].id)[0]
    factor = (now.factor or 0.0) * 50.0 / 98.4321
    window.session.edit(
        document, lambda d: d.change_viewports([sheet.viewport], factor=factor, locked=False)
    )
    assert switch.scale.text() == "≈1:98.4 · Annotations at 1:50"
    assert switch.nearest.isVisible() and switch.nearest.text() == "To 1:100"
    window.session.edit(document, lambda d: d.change_viewports([sheet.viewport], locked=True))
    assert not switch.nearest.isVisible(), "a locked one was left so on purpose"
    window.session.edit(document, lambda d: d.change_viewports([sheet.viewport], locked=False))
    # Of several no nearest is offered.
    made, changes = document.add_viewports([((10.0, 10.0), (60.0, 60.0))])
    window.session.report(document, changes)
    window.session.select(document, made)
    assert not switch.nearest.isVisible()
    window.session.deselect(document, made)
    switch.nearest.click()
    assert switch.scale.text() == "1:100" and not switch.nearest.isVisible()
    assert document.annotations.of_viewport(sheet.viewport).name == "1:100"


def test_the_automatic_switch_is_the_user_s(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "user.ini"), QSettings.Format.IniFormat)
    window = MainWindow(ui=QuietUi(), settings=settings)
    qtbot.addWidget(window)
    document = known_texts(window.session.open_document(annotated_file(tmp_path, NOTES)))
    button, lines = window.annotation_scale_button, said(window)
    assert not button.auto_action.isChecked()
    button.auto_button.click()
    assert window.session.auto_scale.on
    button.choose(10.0)
    assert lines == [
        "A scale chosen will be added to all the drawing's annotations.",
        "Annotation scale: 1:10. Scale 1:10 added to 4.",
    ]
    assert all(10.0 in has(document, text) for text in NOTES)
    settings.sync()
    assert settings.value(AUTO_SCALE_SETTING) in (True, "true")
    again = MainWindow(ui=QuietUi(), settings=settings)
    qtbot.addWidget(again)
    assert again.session.auto_scale.on, "kept for the next session"
    again.session.auto_scale.set_on(False)
    assert not again.annotation_scale_button.auto_action.isChecked()
