"""Adapter registry. An adapter turns one provider's feed into normalised observations."""

from collections.abc import Callable
from dataclasses import dataclass

ADAPTERS: dict[str, "Adapter"] = {}


@dataclass(frozen=True)
class Adapter:
    fetch: Callable
    # complete: every run returns the whole feed, so a missing record means the provider withdrew it.
    complete: bool = True
    # expire_after: moving objects drop off the map this many seconds after their last report.
    expire_after: int | None = None
    # history: record positions / readings for replay. Needs a licence that permits storage.
    history: bool = False


def adapter(name: str, **opts):
    def register(fn):
        ADAPTERS[name] = Adapter(fn, **opts)
        return fn
    return register


from . import aviation, cameras, demo, generic, infrastructure, maritime, orbital, weather, webcams  # noqa: E402, F401
