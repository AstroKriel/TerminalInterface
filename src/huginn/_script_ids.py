## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import importlib.metadata
import importlib.util
import sys
import tomllib

from dataclasses import dataclass
from pathlib import Path

##
## === SCRIPT IDS
## a script id says where the running script lives, so no two scripts share one; it is derived, never written by hand.
##


@dataclass(frozen=True)
class ScriptIdentity:
    """Where the running script lives: its id, e.g. `<package>.<module>`, and the path of its file."""
    script_id: str
    script_file_path: Path


def get_running_script_identity() -> ScriptIdentity:
    """
    Return the identity of the script this process runs.

    A module run with `-m` is its module path. An installed cmd is the module path of its entry point. A file run as
    a script is the project name from the nearest `pyproject.toml` above it, then its path inside the project, dotted.
    Anything else, e.g. a notebook, has no file to name a log after and raises `ValueError`.
    """
    main_module = sys.modules["__main__"]
    main_spec = getattr(main_module, "__spec__", None)
    if (main_spec is not None) and (main_spec.name != "__main__") and (main_spec.origin is not None):
        return ScriptIdentity(
            script_id=main_spec.name,
            script_file_path=Path(main_spec.origin).resolve(),
        )
    entry_point_identity = _get_entry_point_identity(script_name=Path(sys.argv[0]).name)
    if entry_point_identity is not None:
        return entry_point_identity
    main_file = getattr(main_module, "__file__", None)
    if main_file is None:
        raise ValueError(
            "the running script has no file, e.g. a notebook or an interactive session, so it has no script id; log to the terminal only.",
        )
    return _get_project_file_identity(script_file_path=Path(main_file).resolve())


def _get_entry_point_identity(
    *,
    script_name: str,
) -> ScriptIdentity | None:
    """Return the identity of the installed cmd named `script_name`, or `None` when no installed cmd has that name."""
    matching_entry_points = list(
        importlib.metadata.entry_points(
            group="console_scripts",
            name=script_name,
        ),
    )
    if len(matching_entry_points) == 0:
        return None
    if len(matching_entry_points) > 1:
        entry_point_values = ", ".join(f"`{_entry_point.value}`" for _entry_point in matching_entry_points)
        raise ValueError(
            f"the installed cmd `{script_name}` points to more than one script: {entry_point_values}.",
        )
    module_name = matching_entry_points[0].module
    module_spec = importlib.util.find_spec(module_name)
    if (module_spec is None) or (module_spec.origin is None):
        raise ValueError(
            f"the installed cmd `{script_name}` points to `{module_name}`, which cannot be found.",
        )
    return ScriptIdentity(
        script_id=module_name,
        script_file_path=Path(module_spec.origin).resolve(),
    )


def _find_project_dir(
    script_file_path: Path,
) -> Path | None:
    """Return the nearest dir above `script_file_path` that holds a `pyproject.toml`, or `None` if there is none."""
    for candidate_dir in script_file_path.parents:
        if (candidate_dir / "pyproject.toml").is_file():
            return candidate_dir
    return None


def _get_project_file_identity(
    *,
    script_file_path: Path,
) -> ScriptIdentity:
    """Return the identity of a file run as a script: the project name, then the path of the file inside the project."""
    project_dir = _find_project_dir(script_file_path)
    if project_dir is None:
        raise ValueError(
            f"`{script_file_path}` is not inside a project: there is no `pyproject.toml` above it, so it has no script id.",
        )
    pyproject_path = project_dir / "pyproject.toml"
    with pyproject_path.open("rb") as pyproject_stream:
        pyproject = tomllib.load(pyproject_stream)
    project_name = pyproject.get("project", {}).get("name")
    if not isinstance(project_name, str):
        raise ValueError(
            f"`{pyproject_path}` has no `[project] name`, so the scripts in it have no script id.",
        )
    relative_parts = script_file_path.relative_to(project_dir).with_suffix("").parts
    script_id = ".".join([project_name.replace("-", "_"), *relative_parts])
    return ScriptIdentity(
        script_id=script_id,
        script_file_path=script_file_path,
    )


## } MODULE
