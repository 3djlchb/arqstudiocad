"""The layer tools (ADR 0060 D3, delivery 5): each changes layers by the
objects picked or selected, says what it did, and is one undo step."""

import pytest
from test_trim import Harness

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language


class Layers(Harness):
    """A drawing with a line on each of the layers 0 (current), A, B, C."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: dict[str, int] = {"0": self.document.current_layer.id}
        self.objects: dict[str, int] = {}
        for name in "ABC":
            self.ids[name], _ = self.document.create_layer(name)
        for y, name in enumerate(self.ids):
            line = self.objects[name] = self.line((0.0, y), (1.0, y))
            if name != "0":
                self.document.set_entity_layer([line], self.ids[name])
        self.steps = len(self.document.undo_history)

    def pick(self, name: str) -> None:
        self.runner.answer_entity(self.objects[name], (0.5, 0.0))

    def choose(self, *names: str) -> None:
        self.session.select(self.document, [self.objects[n] for n in names])

    def named(self, state: str) -> str:
        """The layers whose ``state`` holds, in order."""
        layers = {layer.name: layer for layer in self.document.get_layers()}
        return "".join(n for n in self.ids if getattr(layers[n], state))

    def on(self) -> str:
        return self.named("is_visible")

    def layer_of(self, name: str) -> str:
        return self.document.get_entity(self.objects[name]).layer

    def current(self) -> str:
        return self.document.current_layer.name

    def new_steps(self) -> list[str]:
        return self.document.undo_history[self.steps :]


@pytest.fixture
def h() -> Layers:
    return Layers()


def test_layoff_turns_off_what_is_picked_in_one_step(h: Layers) -> None:
    h.run("LAYOFF")
    assert h.prompt().text == "Select an object on the layer to be turned off:"
    h.pick("A")
    assert h.messages()[-1] == "Layer A has been turned off."
    assert h.on() == "0BC"
    h.pick("B")
    assert h.on() == "0C"
    h.run("")
    assert h.runner.active is None
    assert h.new_steps() == ["LAYOFF"]
    h.run("UNDO")
    assert h.on() == "0ABC"


def test_layoff_undo_takes_back_the_last_and_esc_keeps_the_rest(h: Layers) -> None:
    h.run("LAYOFF")
    h.pick("A")
    h.pick("B")
    assert h.prompt().text.endswith("[Undo(U)]:")
    h.run("U")
    assert h.on() == "0BC" and h.messages()[-1] == "Layer B is as it was."
    h.run("U")
    assert h.on() == "0ABC"
    assert "Undo" not in h.prompt().text, "nothing left to take back"
    h.pick("C")
    h.runner.cancel()
    assert isinstance(h.events[-1], CommandCancelled)
    assert h.on() == "0AB", "kept, as AutoCAD's"
    assert not h.document.in_group and h.new_steps() == ["LAYOFF"]


def test_layoff_asks_before_the_current_layer(h: Layers) -> None:
    h.run("LAYOFF")
    h.pick("0")
    assert h.prompt().text == ("Layer 0 is current. Turn it off anyway? [Yes(Y)/No(N)] <N>:")
    h.run("")
    assert h.on() == "0ABC"
    assert "Undo" not in h.prompt().text, "nothing was done"
    h.pick("0")
    h.run("Y")
    assert h.on() == "ABC" and h.current() == "0"


def test_layfrz_freezes_and_refuses_the_current_layer(h: Layers) -> None:
    h.run("LAYFRZ")
    assert h.prompt().text == "Select an object on the layer to be frozen:"
    h.pick("0")
    assert h.messages()[-1] == "The current layer cannot be frozen."
    h.pick("B")
    assert h.messages()[-1] == "Layer B has been frozen."
    h.pick("C")
    assert h.named("is_frozen") == "BC"
    h.run("U", "")
    assert h.named("is_frozen") == "B" and h.new_steps() == ["LAYFRZ"]


@pytest.mark.parametrize(("command", "left"), [("LAYOFF", "0B"), ("LAYFRZ", "0B")])
def test_what_is_selected_before_is_the_answer(h: Layers, command: str, left: str) -> None:
    h.choose("A", "C")
    h.run(command)
    assert h.runner.active is None, "it asks nothing"
    state = "is_visible" if command == "LAYOFF" else "is_frozen"
    found = h.named(state)
    assert (found if command == "LAYOFF" else "".join(sorted({*"0ABC"} - {*found}))) == left
    assert h.new_steps() == [command]
    assert h.session.selection(h.document) == ()


def test_laylck_and_layulk(h: Layers) -> None:
    h.run("LAYLCK")
    assert h.prompt().text == "Select an object on the layer to be locked:"
    h.pick("A")
    assert h.runner.active is None and h.named("is_locked") == "A"
    assert h.messages()[-1] == "Layer A has been locked."
    h.choose("A")
    h.run("LAYLCK")
    assert h.messages()[-1] == "Layer A is already locked."
    assert h.new_steps() == ["LAYLCK"], "nothing more to undo"
    h.run("LAYULK")
    h.pick("B")
    assert h.messages()[-1] == "Layer B is not locked."
    h.choose("A")
    h.run("LAYULK")
    assert h.named("is_locked") == "" and h.new_steps() == ["LAYLCK", "LAYULK"]
    assert h.messages()[-1] == "Layer A has been unlocked."


def test_laymcur_makes_the_layer_picked_current(h: Layers) -> None:
    h.run("LAYMCUR")
    assert h.prompt().text == "Select object whose layer will become current:"
    h.pick("B")
    assert h.current() == "B" and h.messages()[-1] == "B is now the current layer."
    assert h.new_steps() == ["LAYMCUR"]
    h.choose("B")
    h.run("LAYMCUR")
    assert h.runner.active is None and h.new_steps() == ["LAYMCUR"], "it already was"
    # Two layers selected: which one is asked.
    h.choose("A", "C")
    h.run("LAYMCUR")
    assert h.runner.active == "LAYMCUR"
    h.run("")
    assert h.current() == "B" and h.runner.active is None


def test_layiso_hides_the_rest_and_layuniso_brings_it_back(h: Layers) -> None:
    h.document.set_layer_visible(h.ids["C"], False)
    h.steps += 1
    h.run("LAYISO")
    assert h.prompt().text.startswith("Select objects")
    h.choose("A")
    h.run("")
    assert h.on() == "A" and h.current() == "A", "what is drawn next is seen"
    assert h.messages()[-2:] == [
        "Layer A has been isolated.",
        "A is now the current layer.",
    ]
    assert h.new_steps() == ["LAYISO"]
    h.run("LAYUNISO")
    assert h.on() == "0AB", "C was off before"
    assert h.current() == "0" and h.new_steps() == ["LAYISO", "LAYUNISO"]
    h.run("LAYUNISO")
    assert h.messages()[-1] == "No layers are hidden by LAYISO."
    assert h.new_steps() == ["LAYISO", "LAYUNISO"]
    # One turned off by hand afterwards is not LAYISO's to bring back.
    h.document.set_layer_visible(h.ids["B"], False)
    h.run("LAYUNISO")
    assert h.on() == "0A"


def test_layiso_of_several_layers_keeps_the_current_one_among_them(h: Layers) -> None:
    h.choose("B", "0")
    h.run("LAYISO")
    assert h.on() == "0B" and h.current() == "0"
    assert h.messages()[-1] == "2 layers have been isolated."
    h.run("UNDO")
    assert h.on() == "0ABC"
    h.run("LAYUNISO")
    assert h.messages()[-1] == "No layers are hidden by LAYISO.", "undone already"


def test_layuniso_leaves_what_was_changed_since(h: Layers) -> None:
    h.choose("A")
    h.run("LAYISO")
    h.document.set_layer_visible(h.ids["B"], True)
    h.document.set_current_layer(h.ids["B"])
    h.document.set_layer_visible(h.ids["A"], False)
    h.run("LAYUNISO")
    assert h.on() == "0BC" and h.current() == "B"


def test_layuniso_survives_a_layer_deleted_and_the_old_current_frozen(h: Layers) -> None:
    empty, _ = h.document.create_layer("Empty")
    h.choose("A")
    h.run("LAYISO")
    h.document.delete_layer(empty)
    h.document.set_layer_frozen(h.ids["0"], True)
    h.run("LAYUNISO")
    assert h.on() == "0ABC" and h.current() == "A"


def test_another_layiso_that_hides_nothing_does_not_forget_the_first(h: Layers) -> None:
    for _ in range(2):
        h.choose("A")
        h.run("LAYISO")
    h.run("LAYUNISO")
    assert h.on() == "0ABC"


def test_laymch_moves_the_objects_to_the_layer_of_another(h: Layers) -> None:
    h.document.set_layer_locked(h.ids["C"], True)
    h.steps += 1
    h.choose("0", "A", "C")
    h.run("LAYMCH")
    assert "1 was on a locked layer." in h.messages()
    assert h.prompt().text == "Select object on destination layer [Name(N)]:"
    h.pick("B")
    assert [h.layer_of(n) for n in "0ABC"] == ["B", "B", "B", "C"]
    assert h.messages()[-1] == "2 objects changed to layer B."
    assert h.new_steps() == ["LAYMCH"]


def test_laymch_takes_the_layer_s_name(h: Layers) -> None:
    h.run("LAYMCH")
    h.choose("A")
    h.run("", "N", "Nope")
    assert h.messages()[-1] == "There is no layer named Nope."
    h.run("N", "b")
    assert h.layer_of("A") == "B" and h.messages()[-1] == "1 object changed to layer B."
    # Already there: nothing to undo.
    h.choose("A")
    h.run("LAYMCH")
    h.pick("B")
    assert h.messages()[-1] == "0 objects changed to layer B."
    assert h.new_steps() == ["LAYMCH"]


def test_laycur_moves_the_objects_to_the_current_layer(h: Layers) -> None:
    h.document.set_current_layer(h.ids["C"])
    h.steps += 1
    h.choose("A", "B", "C")
    h.run("LAYCUR")
    assert {h.layer_of(n) for n in "ABC"} == {"C"}
    assert h.messages()[-1] == "2 objects changed to layer C."
    assert h.new_steps() == ["LAYCUR"]


def test_layon_and_laythw_reach_every_layer_in_one_step(h: Layers) -> None:
    for name in "AB":
        h.document.set_layer_visible(h.ids[name], False)
        h.document.set_layer_frozen(h.ids[name], True)
    h.steps += 4
    h.run("LAYON")
    assert h.on() == "0ABC" and h.named("is_frozen") == "AB"
    assert h.messages()[-1] == "All layers have been turned on."
    h.run("LAYTHW")
    assert h.named("is_frozen") == ""
    assert h.messages()[-1] == "All layers have been thawed."
    assert h.new_steps() == ["LAYON", "LAYTHW"]
    h.run("LAYON", "LAYTHW")
    assert h.new_steps() == ["LAYON", "LAYTHW"], "nothing to undo when nothing was"


@pytest.mark.parametrize("command", ["LAYOFF", "LAYFRZ", "LAYLCK", "LAYULK", "LAYMCUR"])
def test_enter_with_nothing_picked_ends_it(h: Layers, command: str) -> None:
    h.run(command, "")
    assert h.runner.active is None and h.new_steps() == [] and not h.document.in_group


@pytest.mark.parametrize("command", ["LAYISO", "LAYMCH", "LAYCUR"])
def test_an_empty_selection_changes_nothing(h: Layers, command: str) -> None:
    h.run(command, "")
    assert h.runner.active is None and h.new_steps() == []
    assert h.on() == "0ABC"


def test_their_names_in_spanish() -> None:
    set_language("es")
    try:
        h = Layers()
        h.choose("A")
        h.run("AISLARCAPA")
        assert h.on() == "A" and h.messages()[-2] == "Se ha aislado la capa A."
        h.run("DESAISLARCAPA")
        assert h.on() == "0ABC"
    finally:
        set_language("en")
