"""Load the operator settings file for ``sefaria.settings``.

The operator file lives at ``deploy/local_settings.py`` (gitignored,
next to the Compose file and the committed template). Installations
that predate that location keep working: ``sefaria/local_settings.py``
is still honored as a fallback. When both exist the deploy file wins
and a warning is issued, so a stale legacy file cannot silently
shadow the current one.

Standard library only: ``sefaria.settings`` imports this module
before Django is configured, so nothing here may import Django or
the rest of the ``sefaria`` package.
"""

import importlib.util
import sys
import warnings
from pathlib import Path

# Registered under this name so legacy scripts that import
# ``sefaria.local_settings`` directly keep working whichever
# operator file was loaded.
MODULE_NAME = "sefaria.local_settings"


def operator_settings_candidates(repo_root):
    """Operator file locations in precedence order."""
    repo_root = Path(repo_root)
    return [
        repo_root / "deploy" / "local_settings.py",
        repo_root / "sefaria" / "local_settings.py",
    ]


def find_operator_settings(repo_root):
    """Return the operator file to load, or None if there is none.

    Warns when both locations exist; the deploy file takes
    precedence and the legacy file is ignored.
    """
    existing = [path for path in operator_settings_candidates(repo_root) if path.is_file()]
    if not existing:
        return None
    if len(existing) > 1:
        warnings.warn(
            f"Both {existing[0]} and {existing[1]} exist; loading {existing[0]} "
            f"and ignoring {existing[1]}. Remove the legacy file once the "
            "deploy file carries every host-specific setting.",
            stacklevel=2,
        )
    return existing[0]


def load_operator_settings(repo_root, namespace):
    """Execute the operator file and copy its settings into ``namespace``.

    Copies the names ``import *`` would: ``__all__`` when the file
    defines it, otherwise every name not starting with an underscore.
    Returns the loaded path, or None when no operator file exists
    (the caller then falls back to the example settings).
    """
    path = find_operator_settings(repo_root)
    if path is None:
        return None
    spec = importlib.util.spec_from_file_location(MODULE_NAME, path)
    module = importlib.util.module_from_spec(spec)
    # Register before executing: the operator file imports
    # ``sefaria.settings`` (partially initialized) and legacy code
    # imports ``sefaria.local_settings``; both must see this module.
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    names = getattr(module, "__all__", None)
    if names is None:
        names = [name for name in vars(module) if not name.startswith("_")]
    for name in names:
        namespace[name] = getattr(module, name)
    return path
