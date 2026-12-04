"""Registry of the installed gammes, looked up by contract id or DB key."""

from __future__ import annotations

from typing import Dict, List, Optional

from .gamme import Gamme

_by_id: Dict[int, Gamme] = {}
_by_key: Dict[str, Gamme] = {}
_order: List[Gamme] = []
_loading = False


def _ensure_builtin() -> None:
    """Register the built-in gammes on first lookup (lazy: avoids an import cycle)."""
    global _loading
    if _order or _loading:
        return
    _loading = True
    try:
        from .. import gammes
        gammes.register_builtin()
    finally:
        _loading = False


def register(g: Gamme) -> Gamme:
    if g.gamme_id in _by_id or g.key in _by_key:
        raise ValueError(f"gamme already registered: id={g.gamme_id} key={g.key}")
    _by_id[g.gamme_id] = g
    _by_key[g.key] = g
    _order.append(g)
    return g


def by_id(gamme_id: Optional[int]) -> Optional[Gamme]:
    _ensure_builtin()
    return _by_id.get(gamme_id) if gamme_id is not None else None


def for_contract(contract) -> Optional[Gamme]:
    """The gamme a device's contract routes to. A legacy firmware that predates the gamme id
    (contract.gamme is None) is a Makita PocketOBI — the only family that existed then."""
    if contract is None or contract.gamme is None:
        return by_id(1)
    return by_id(contract.gamme)


def by_key(key: Optional[str]) -> Optional[Gamme]:
    _ensure_builtin()
    return _by_key.get(key) if key else None


def all_gammes() -> List[Gamme]:
    _ensure_builtin()
    return list(_order)


def clear() -> None:
    """Test helper."""
    _by_id.clear()
    _by_key.clear()
    _order.clear()
