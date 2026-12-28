"""Whether a scale chosen is given to all the drawing's annotations by itself
(ANNOAUTOSCALE, ADR 0073 D4): the user's setting, the same for every drawing,
off at first."""

from arqstudiocad.events import AutoScaleChanged, EventBus


class AutoScale:
    """The setting of one window."""

    def __init__(self, bus: EventBus) -> None:
        self._bus = bus
        self._on = False

    @property
    def on(self) -> bool:
        return self._on

    def set_on(self, on: bool) -> None:
        """Turns it on or off; announced only when it changes."""
        if on != self._on:
            self._on = on
            self._bus.publish(AutoScaleChanged(on))


__all__ = ["AutoScale"]
