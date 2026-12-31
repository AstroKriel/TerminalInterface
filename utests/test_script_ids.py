## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import importlib.machinery
import importlib.metadata
import tempfile
import types
import unittest

from pathlib import Path
from unittest import mock

## local
from huginn import _script_ids

##
## === HELPERS
##


def _make_main_module(
    *,
    module_spec: importlib.machinery.ModuleSpec | None = None,
    module_file: str | None = None,
) -> types.ModuleType:
    main_module = types.ModuleType("__main__")
    main_module.__spec__ = module_spec
    if module_file is not None:
        main_module.__file__ = module_file
    return main_module


def _write_project(
    *,
    project_dir: Path,
    pyproject_text: str,
    script_relative_path: str,
) -> Path:
    (project_dir / "pyproject.toml").write_text(pyproject_text)
    script_file_path = project_dir / script_relative_path
    script_file_path.parent.mkdir(parents=True)
    script_file_path.write_text("")
    return script_file_path


##
## === TEST SUITE
##


class TestRunningScriptIdentity_Kinds(unittest.TestCase):

    project_dir: Path

    def setUp(
        self,
    ) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.project_dir = Path(temporary_directory.name).resolve()

    def _get_identity(
        self,
        *,
        main_module: types.ModuleType,
        script_path: str = "/no/such/script.py",
    ) -> _script_ids.ScriptIdentity:
        with mock.patch.dict("sys.modules", {"__main__": main_module}), mock.patch("sys.argv", [script_path]):
            return _script_ids.get_running_script_identity()

    def test_module_run_with_dash_m_is_its_module_path(
        self,
    ) -> None:
        module_spec = importlib.machinery.ModuleSpec(
            name="ww_package._scripts.plot_slices",
            loader=None,
            origin="/repo/src/ww_package/_scripts/plot_slices.py",
        )
        script_identity = self._get_identity(main_module=_make_main_module(module_spec=module_spec))
        self.assertEqual(script_identity.script_id, "ww_package._scripts.plot_slices")
        self.assertEqual(
            script_identity.script_file_path,
            Path("/repo/src/ww_package/_scripts/plot_slices.py"),
        )

    def test_installed_cmd_is_the_module_path_of_its_entry_point(
        self,
    ) -> None:
        entry_point = importlib.metadata.EntryPoint(
            name="ww-decode",
            value="json.decoder:main",
            group="console_scripts",
        )
        with mock.patch("importlib.metadata.entry_points", return_value=[entry_point]):
            script_identity = self._get_identity(
                main_module=_make_main_module(module_file="/venv/bin/ww-decode"),
                script_path="/venv/bin/ww-decode",
            )
        self.assertEqual(script_identity.script_id, "json.decoder")
        self.assertEqual(script_identity.script_file_path.name, "decoder.py")

    def test_installed_cmd_with_two_entry_points_is_rejected(
        self,
    ) -> None:
        entry_points = [
            importlib.metadata.EntryPoint(
                name="ww-tool",
                value="json.decoder:main",
                group="console_scripts",
            ),
            importlib.metadata.EntryPoint(
                name="ww-tool",
                value="json.encoder:main",
                group="console_scripts",
            ),
        ]
        with mock.patch(
                "importlib.metadata.entry_points",
                return_value=entry_points,
        ), self.assertRaises(ValueError):
            self._get_identity(
                main_module=_make_main_module(module_file="/venv/bin/ww-tool"),
                script_path="/venv/bin/ww-tool",
            )

    def test_project_file_is_the_project_name_then_its_dotted_path(
        self,
    ) -> None:
        script_file_path = _write_project(
            project_dir=self.project_dir,
            pyproject_text='[project]\nname = "kriel-demo-project"\n',
            script_relative_path="scripts/arepo/plot_slices.py",
        )
        with mock.patch("importlib.metadata.entry_points", return_value=[]):
            script_identity = self._get_identity(
                main_module=_make_main_module(module_file=str(script_file_path)),
                script_path=str(script_file_path),
            )
        self.assertEqual(script_identity.script_id, "kriel_demo_project.scripts.arepo.plot_slices")
        self.assertEqual(script_identity.script_file_path, script_file_path)

    def test_file_outside_a_project_is_rejected(
        self,
    ) -> None:
        script_file_path = self.project_dir / "loose_script.py"
        script_file_path.write_text("")
        with mock.patch("importlib.metadata.entry_points", return_value=[]), \
                mock.patch.object(_script_ids, "_find_project_dir", return_value=None), \
                self.assertRaises(ValueError):
            self._get_identity(
                main_module=_make_main_module(module_file=str(script_file_path)),
                script_path=str(script_file_path),
            )

    def test_project_without_a_name_is_rejected(
        self,
    ) -> None:
        script_file_path = _write_project(
            project_dir=self.project_dir,
            pyproject_text="[tool.uv]\n",
            script_relative_path="scripts/plot.py",
        )
        with mock.patch("importlib.metadata.entry_points", return_value=[]), self.assertRaises(ValueError):
            self._get_identity(
                main_module=_make_main_module(module_file=str(script_file_path)),
                script_path=str(script_file_path),
            )

    def test_script_without_a_file_is_rejected(
        self,
    ) -> None:
        with mock.patch("importlib.metadata.entry_points", return_value=[]), self.assertRaises(ValueError):
            self._get_identity(main_module=_make_main_module())


##
## === ENTRY POINT
##

if __name__ == "__main__":
    unittest.main()

## } U-TEST
