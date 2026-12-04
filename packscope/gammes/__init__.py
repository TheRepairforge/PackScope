"""Installed gammes. ``register_builtin()`` is called once at start-up (UI and tests)."""

from __future__ import annotations

from ..core import registry


def register_builtin() -> None:
    """Idempotent: register the built-in gammes if they are not registered yet."""
    from . import hikoki, makita
    for mod in (makita, hikoki):
        if registry.by_id(mod.GAMME.gamme_id) is None:
            registry.register(mod.GAMME)
