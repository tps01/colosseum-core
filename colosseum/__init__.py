"""Colosseum public API."""

from importlib import metadata

from . import config, database, run, suite
from .config.parameters import load_parameter
from .context import auto_key
from .decorators import (
    CommandResult,
    VerificationResult,
    command,
    measurement,
    verification,
)
from .exceptions import ProceduralFault
from .plugins.namespace import LazyNamespaceProxy
from .results.exit_policy import endex

try:
    __version__ = metadata.version("colosseum-core")
except metadata.PackageNotFoundError:  # pragma: no cover
    __version__ = "0.0.0"


def __getattr__(name: str) -> LazyNamespaceProxy:
    """Resolve plugin namespaces (for example ``col.acme.*``) after install."""
    if name.startswith("_"):
        raise AttributeError(name)
    return LazyNamespaceProxy(name)


__all__ = [
    "__version__",
    "config",
    "database",
    "run",
    "suite",
    "command",
    "measurement",
    "verification",
    "CommandResult",
    "VerificationResult",
    "ProceduralFault",
    "auto_key",
    "endex",
    "load_parameter",
]
