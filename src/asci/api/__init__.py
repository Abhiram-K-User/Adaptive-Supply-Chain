"""FastAPI Application for ASCI Platform."""

from typing import Any

__all__ = ["app"]


def __getattr__(name: str) -> Any:
    # Lazy: importing `asci.api` (e.g. for create_app) must not build the default app as a side effect.
    if name == "app":
        from asci.api.main import app

        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
