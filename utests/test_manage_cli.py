## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import argparse
import contextlib
import datetime
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest

from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any
from unittest import mock

## local
from huginn import (
    _manage_output,
    _message_styles,
    cmd_args,
    manage_cli,
    manage_log,
    manage_shell,
)

##
## === HELPERS
##


def setUpModule() -> None:
    """Point the home folder at a temporary folder, so no run writes to the real log."""
    temporary_home = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temporary_home.cleanup)
    home_patch = mock.patch.dict(os.environ, {"HOME": temporary_home.name})
    home_patch.start()
    unittest.addModuleCleanup(home_patch.stop)


def _get_log_file_path() -> Path:
    return manage_log.get_home_log_file_path(tool_name="tool")


def _set_home_log_file_path() -> None:
    manage_log.set_log_file_path(log_file_path=_get_log_file_path())


def _do_nothing() -> None:
    return None


def _get_help(
    command_line_tool: manage_cli.CommandLineTool,
) -> str:
    stdout_buffer = io.StringIO()
    with contextlib.redirect_stdout(stdout_buffer), contextlib.suppress(SystemExit):
        manage_cli.run_cli(
            command_line_tool=command_line_tool,
            argv=["--help"],
        )
    return stdout_buffer.getvalue()


def _make_cmd_group(
    *cmds: manage_cli.Command,
    title: str = "Commands",
) -> manage_cli.CommandGroup:
    return manage_cli.CommandGroup(
        title=title,
        cmds=list(cmds),
    )


def _make_go_cmd(
    fn: Callable[..., None],
    *,
    args: list[cmd_args.CommandArgument] | None = None,
) -> manage_cli.Command:
    if args is None:
        args = []
    return manage_cli.Command(
        name="go",
        description="go",
        fn=fn,
        args=args,
    )


def _make_command_line_tool(
    *,
    cmd_groups: list[manage_cli.CommandGroup],
) -> manage_cli.CommandLineTool:
    return manage_cli.CommandLineTool(
        name="tool",
        description="a tool",
        cmd_groups=cmd_groups,
    )


## a tool of its own process, because answering a press of Tab ends the process
_COMPLETED_TOOL_SCRIPT = """
from huginn import cmd_args, manage_cli

def make_named_arg(name):
    return cmd_args.NamedArgument(long_arg_name=name, description=name, input_value_type=cmd_args.InputValueTypes.TEXT)

manage_cli.run_cli(
    command_line_tool=manage_cli.CommandLineTool(
        name="tool",
        description="a tool",
        cmd_groups=[
            manage_cli.CommandGroup(
                title="Commands",
                cmds=[
                    manage_cli.Command(name="find-text", description="find", fn=print, args=[make_named_arg("text"), make_named_arg("path")]),
                    manage_cli.Command(name="show-files", description="show", fn=lambda: print("the cmd ran")),
                ],
            ),
        ],
    ),
)
"""

##
## === TEST SUITE
##


class TestCommand_ArgumentMapping(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        _set_home_log_file_path()

    def _call_with(
        self,
        *,
        args: list[cmd_args.CommandArgument],
        parsed_values: dict[str, str | None],
    ) -> dict[str, str | None]:
        received: dict[str, str | None] = {}

        def record_args(
            **arg_values_by_param_name: str | None,
        ) -> None:
            received.update(arg_values_by_param_name)

        cmd = manage_cli.Command(
            name="test-command",
            description="records its arguments",
            fn=record_args,
            args=args,
        )
        cmd.call(parsed_args=argparse.Namespace(dry_run=False, **parsed_values))
        return received

    def test_positional_arg_is_passed_by_name(
        self,
    ) -> None:
        received = self._call_with(
            args=[
                cmd_args.PositionalArgument(
                    param_name="branch_name",
                    description="branch to use",
                    input_value_type=cmd_args.InputValueTypes.TEXT,
                ),
            ],
            parsed_values={"branch_name": "feature"},
        )
        self.assertEqual(received, {"branch_name": "feature"})

    def test_named_arg_is_passed_without_dashes(
        self,
    ) -> None:
        received = self._call_with(
            args=[
                cmd_args.NamedArgument(
                    long_arg_name="base-ref",
                    description="ref to compare against",
                    input_value_type=cmd_args.InputValueTypes.TEXT,
                ),
            ],
            parsed_values={"base_ref": "development"},
        )
        self.assertEqual(received, {"base_ref": "development"})

    def test_named_arg_passes_none_when_not_set(
        self,
    ) -> None:
        received = self._call_with(
            args=[
                cmd_args.NamedArgument(
                    long_arg_name="base",
                    description="branch to compare against",
                    input_value_type=cmd_args.InputValueTypes.TEXT,
                ),
            ],
            parsed_values={"base": None},
        )
        self.assertEqual(received, {"base": None})

    def test_unset_named_arg_reaches_the_cmd_as_none_through_run_cli(
        self,
    ) -> None:
        received: list[str | None] = []

        def record_base(
            *,
            base: str | None,
        ) -> None:
            received.append(base)

        go_cmd = _make_go_cmd(
            record_base,
            args=[
                cmd_args.NamedArgument(
                    long_arg_name="base",
                    description="branch to compare against",
                    input_value_type=cmd_args.InputValueTypes.TEXT,
                ),
            ],
        )
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        manage_cli.run_cli(
            command_line_tool=command_line_tool,
            argv=["go"],
        )
        self.assertEqual(received, [None])

    def test_allowed_num_input_values_collects_every_input(
        self,
    ) -> None:
        received: list[list[str]] = []

        def record_paths(
            *,
            paths: list[str],
        ) -> None:
            received.append(paths)

        paths_arg = cmd_args.PositionalArgument(
            param_name="paths",
            description="paths to use",
            input_value_type=cmd_args.InputValueTypes.TEXT,
            allowed_num_input_values=cmd_args.AllowedNumInputValues.ONE_OR_MORE,
        )
        go_cmd = _make_go_cmd(record_paths, args=[paths_arg])
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        manage_cli.run_cli(
            command_line_tool=command_line_tool,
            argv=["go", "a", "b"],
        )
        self.assertEqual(received, [["a", "b"]])


class TestArgument_InputValueType(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        _set_home_log_file_path()

    def test_input_value_type_sets_placeholder_and_conversion(
        self,
    ) -> None:
        received: list[datetime.date] = []

        def record_date(
            *,
            since_date: datetime.date,
        ) -> None:
            received.append(since_date)

        since_date_arg = cmd_args.PositionalArgument(
            param_name="since_date",
            description="only posts after this date",
            input_value_type=cmd_args.InputValueTypes.DATE,
        )
        go_cmd = _make_go_cmd(record_date, args=[since_date_arg])
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        manage_cli.run_cli(
            command_line_tool=command_line_tool,
            argv=["go", "2026-11-02"],
        )
        self.assertEqual(received, [datetime.date(2026, 11, 2)])

    def test_bad_input_is_a_usage_error_before_the_cmd_runs(
        self,
    ) -> None:
        received: list[datetime.date] = []

        def record_date(
            *,
            since_date: datetime.date,
        ) -> None:
            received.append(since_date)

        since_date_arg = cmd_args.PositionalArgument(
            param_name="since_date",
            description="only posts after this date",
            input_value_type=cmd_args.InputValueTypes.DATE,
        )
        go_cmd = _make_go_cmd(record_date, args=[since_date_arg])
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(SystemExit) as exit_context:
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["go", "2026-13-01"],
            )
        self.assertEqual(exit_context.exception.code, 2)
        self.assertEqual(received, [])
        self.assertIn("date must be YYYY-MM-DD; got `2026-13-01`.", stderr_buffer.getvalue())


class TestCommandDefinitions_Checks(unittest.TestCase):

    def test_cmd_args_must_be_a_list_of_arguments(
        self,
    ) -> None:
        for bad_args in ("output", ["output"], None):
            untyped_args: Any = bad_args
            with self.subTest(bad_args=bad_args), self.assertRaisesRegex(TypeError, r"`Command\.args"):
                manage_cli.Command(
                    name="go",
                    description="go",
                    fn=_do_nothing,
                    args=untyped_args,
                )

    def test_cmd_fn_must_be_callable(
        self,
    ) -> None:
        bad_fn: Any = "go"
        with self.assertRaisesRegex(TypeError, r"`Command\.fn` must be callable; got `str`\."):
            _make_go_cmd(bad_fn)

    def test_groups_hold_cmds_and_tools_hold_groups(
        self,
    ) -> None:
        go_cmd = _make_go_cmd(_do_nothing)
        cmd_in_place_of_group: Any = [go_cmd]
        with self.assertRaisesRegex(TypeError, r"`CommandLineTool\.cmd_groups"):
            _make_command_line_tool(cmd_groups=cmd_in_place_of_group)
        group_in_place_of_cmd: Any = [_make_cmd_group(go_cmd)]
        with self.assertRaisesRegex(TypeError, r"`CommandGroup\.cmds"):
            manage_cli.CommandGroup(
                title="Commands",
                cmds=group_in_place_of_cmd,
            )

    def test_cmd_args_need_unique_param_names(
        self,
    ) -> None:
        with self.assertRaises(ValueError) as error_context:
            _make_go_cmd(
                _do_nothing,
                args=[
                    cmd_args.PositionalArgument(
                        param_name="output",
                        description="folder to write to",
                        input_value_type=cmd_args.InputValueTypes.DIR,
                    ),
                    cmd_args.NamedArgument(
                        long_arg_name="output",
                        description="folder to write to",
                        input_value_type=cmd_args.InputValueTypes.DIR,
                    ),
                ],
            )
        self.assertEqual(
            str(error_context.exception),
            "Command: argument parameter names for `go` must be unique; got `output` more than once.",
        )

    def test_cmd_arg_cannot_reuse_a_built_in_flag_param_name(
        self,
    ) -> None:
        dry_run_cmd = _make_go_cmd(
            _do_nothing,
            args=[
                cmd_args.PositionalArgument(
                    param_name="dry_run",
                    description="reuses a built-in flag name",
                    input_value_type=cmd_args.InputValueTypes.TEXT,
                ),
            ],
        )
        with self.assertRaises(ValueError) as error_context:
            _make_command_line_tool(cmd_groups=[_make_cmd_group(dry_run_cmd)])
        self.assertEqual(
            str(error_context.exception),
            "CommandLineTool: argument parameter names for cmd `go` must differ from the built-in flags; got `dry_run`, which is also `--dry-run`.",
        )


class TestTypedNames_ShortName(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        _set_home_log_file_path()

    def test_short_and_long_forms_both_reach_the_cmd(
        self,
    ) -> None:
        received: list[str] = []

        def record_output(
            *,
            output: str,
        ) -> None:
            received.append(output)

        output_arg = cmd_args.NamedArgument(
            long_arg_name="output",
            short_arg_name="o",
            description="folder to write to",
            input_value_type=cmd_args.InputValueTypes.TEXT,
        )
        command_line_tool = _make_command_line_tool(
            cmd_groups=[
                _make_cmd_group(_make_go_cmd(record_output, args=[output_arg])),
            ],
        )
        for argv in [["go", "-o", "notes"], ["go", "--output", "notes"]]:
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=argv,
            )
        self.assertEqual(received, ["notes", "notes"])


class TestRunCli_Dispatch(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        _get_log_file_path().unlink(missing_ok=True)
        argv_patch = mock.patch.object(sys, "argv", ["tool", "go"])
        argv_patch.start()
        self.addCleanup(argv_patch.stop)
        _set_home_log_file_path()

    def test_a_cmd_can_read_the_built_in_flags(
        self,
    ) -> None:
        received: list[_manage_output.BuiltInParams] = []

        def record_built_in_params() -> None:
            received.append(manage_cli.get_built_in_params())

        go_cmd = _make_go_cmd(record_built_in_params)
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        manage_cli.run_cli(
            command_line_tool=command_line_tool,
            argv=["--dry-run", "go"],
        )
        self.assertEqual(received, [_manage_output.BuiltInParams(dry_run=True)])

    def test_cmd_flag_reaches_the_cmd_by_name(
        self,
    ) -> None:
        received: list[bool] = []

        def record_allow_dirty(
            *,
            allow_dirty: bool,
        ) -> None:
            received.append(allow_dirty)

        allow_dirty_flag = cmd_args.FlagArgument(
            long_arg_name="allow-dirty",
            description="skip the check",
        )
        go_cmd = _make_go_cmd(record_allow_dirty, args=[allow_dirty_flag])
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        manage_cli.run_cli(
            command_line_tool=command_line_tool,
            argv=["go", "--allow-dirty"],
        )
        self.assertEqual(received, [True])

    def test_failed_cmd_exits_with_its_return_code(
        self,
    ) -> None:

        def fail() -> None:
            raise subprocess.CalledProcessError(
                returncode=3,
                cmd=["false"],
            )

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(fail))])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(SystemExit) as exit_context:
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["go"],
            )
        self.assertEqual(exit_context.exception.code, 3)
        self.assertEqual(stderr_buffer.getvalue(), "↪ error: `false` failed with exit status 3.\n")

    def test_run_logs_its_invoked_cmd_then_its_messages(
        self,
    ) -> None:

        def narrate() -> None:
            manage_log.log_task("logged")

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(narrate))])
        with contextlib.redirect_stderr(io.StringIO()):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["go"],
            )
        log_lines = _get_log_file_path().read_text().splitlines()
        self.assertEqual(len(log_lines), 2)
        self.assertTrue(log_lines[0].endswith("] $ tool go"))
        self.assertTrue(log_lines[1].endswith("] ● logged"))

    def test_invoked_cmd_keeps_the_cmd_as_typed(
        self,
    ) -> None:

        def take_message(
            *,
            message: str,
        ) -> None:
            manage_log.log_task(message)

        message_arg = cmd_args.PositionalArgument(
            param_name="message",
            description="text to use",
            input_value_type=cmd_args.InputValueTypes.TEXT,
        )
        go_cmd = _make_go_cmd(take_message, args=[message_arg])
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(go_cmd)])
        argv = ["go", "fix [bold] and [/x]"]
        with mock.patch.object(sys, "argv", ["tool", *argv]), contextlib.redirect_stderr(io.StringIO()):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=argv,
            )
        log_lines = _get_log_file_path().read_text().splitlines()
        self.assertTrue(log_lines[0].endswith("] $ tool go 'fix [bold] and [/x]'"))

    def test_dry_run_writes_no_log(
        self,
    ) -> None:

        def narrate() -> None:
            manage_log.log_task("not logged")

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(narrate))])
        with contextlib.redirect_stderr(io.StringIO()):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["--dry-run", "go"],
            )
        self.assertFalse(_get_log_file_path().exists())

    def test_unwritable_log_stops_the_run_before_the_cmd(
        self,
    ) -> None:
        received: list[str] = []

        def record_run() -> None:
            manage_log.log_task("starting")
            received.append("ran")

        temporary_home = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_home.cleanup)
        home_patch = mock.patch.dict(os.environ, {"HOME": temporary_home.name})
        home_patch.start()
        self.addCleanup(home_patch.stop)
        _get_log_file_path().parent.write_text("a file where the log folder should be")
        _set_home_log_file_path()
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(record_run))])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(SystemExit) as exit_context:
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["go"],
            )
        self.assertEqual(received, [])
        self.assertEqual(exit_context.exception.code, 1)
        self.assertIn(f"cannot write the log file `{_get_log_file_path()}`", stderr_buffer.getvalue())

    def test_unset_log_file_path_stops_the_run_before_the_cmd(
        self,
    ) -> None:
        received: list[str] = []

        def record_run() -> None:
            manage_log.log_task("starting")
            received.append("ran")

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(record_run))])
        stderr_buffer = io.StringIO()
        with (
            mock.patch.object(_manage_output._active_state, "log_file_path_is_set", False),
            contextlib.redirect_stderr(stderr_buffer),
            self.assertRaises(SystemExit) as exit_context,
        ):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["go"],
            )
        self.assertEqual(received, [])
        self.assertEqual(exit_context.exception.code, 1)
        self.assertIn("no log file path set", stderr_buffer.getvalue())

    def test_help_writes_no_log(
        self,
    ) -> None:
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(_do_nothing))])
        _get_help(command_line_tool)
        self.assertFalse(_get_log_file_path().exists())

    def test_hidden_actions_are_left_off_the_terminal_but_logged(
        self,
    ) -> None:

        def inspect() -> None:
            manage_log.log_task("inspecting")
            manage_shell.query_cmd_and_capture_output(cmd_parts=["true"])

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(inspect))])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["--hide-actions", "go"],
            )
        self.assertEqual(stderr_buffer.getvalue(), "● inspecting\n")
        self.assertIn("→ query-cmd: true", _get_log_file_path().read_text())

    def test_hidden_actions_still_show_dry_run_skips(
        self,
    ) -> None:

        def push() -> None:
            manage_shell.run_cmd_and_show_output(cmd_parts=["git", "push"])

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(push))])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["--dry-run", "--hide-actions", "go"],
            )
        self.assertIn("→ skipped run-cmd: git push\n", stderr_buffer.getvalue())

    def test_dry_run_is_marked_at_both_ends_with_the_skipped_count(
        self,
    ) -> None:

        def push_twice() -> None:
            manage_shell.run_cmd_and_show_output(cmd_parts=["git", "push"])
            manage_shell.run_cmd_and_show_output(cmd_parts=["git", "push", "--tags"])

        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(push_twice))])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["--dry-run", "go"],
            )
        self.assertEqual(
            stderr_buffer.getvalue().splitlines(),
            [
                "○ dry run: changes are shown, not made",
                "→ skipped run-cmd: git push",
                "→ skipped run-cmd: git push --tags",
                "↪ skipped: dry run; nothing was changed",
                "    · skipped actions = 2",
            ],
        )

    def test_real_run_is_not_marked(
        self,
    ) -> None:
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(_make_go_cmd(_do_nothing))])
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_cli.run_cli(
                command_line_tool=command_line_tool,
                argv=["go"],
            )
        self.assertEqual(stderr_buffer.getvalue(), "")


class TestHelp_Output(unittest.TestCase):

    def _make_syncing_command_line_tool(
        self,
    ) -> manage_cli.CommandLineTool:
        alpha_cmd = manage_cli.Command(
            name="alpha",
            description="does alpha",
            fn=_do_nothing,
        )
        return _make_command_line_tool(cmd_groups=[_make_cmd_group(alpha_cmd, title="Syncing")])

    def test_lists_name_usage_and_groups(
        self,
    ) -> None:
        help_text = _get_help(self._make_syncing_command_line_tool())
        self.assertIn("tool: a tool", help_text)
        self.assertIn("usage: tool [--dry-run] [--hide-actions] <command> [args]", help_text)
        self.assertIn("Syncing", help_text.splitlines())
        self.assertRegex(help_text, re.compile(r"^ {4}alpha +does alpha$", flags=re.MULTILINE))

    def test_lists_groups_in_order(
        self,
    ) -> None:
        first_cmd = manage_cli.Command(
            name="first",
            description="first one",
            fn=_do_nothing,
        )
        second_cmd = manage_cli.Command(
            name="second",
            description="second one",
            fn=_do_nothing,
        )
        command_line_tool = _make_command_line_tool(
            cmd_groups=[
                _make_cmd_group(first_cmd, title="First group"),
                _make_cmd_group(second_cmd, title="Second group"),
            ],
        )
        help_lines = _get_help(command_line_tool).splitlines()
        self.assertLess(help_lines.index("First group"), help_lines.index("Second group"))

    def test_no_cmd_is_an_error_that_points_to_the_help(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()
        with (
            contextlib.redirect_stdout(stdout_buffer),
            contextlib.redirect_stderr(stderr_buffer),
            self.assertRaises(SystemExit) as exit_context,
        ):
            manage_cli.run_cli(
                command_line_tool=self._make_syncing_command_line_tool(),
                argv=[],
            )
        self.assertEqual(exit_context.exception.code, 2)
        self.assertEqual(stdout_buffer.getvalue(), "")
        self.assertEqual(
            stderr_buffer.getvalue(),
            "↪ error: no command given; run `tool --help` to see the commands\n",
        )

    def test_asking_for_help_exits_cleanly(
        self,
    ) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            manage_cli.run_cli(
                command_line_tool=self._make_syncing_command_line_tool(),
                argv=["--help"],
            )

    def test_cmd_help_shows_the_cmd_description(
        self,
    ) -> None:
        stdout_buffer = io.StringIO()
        with (
            contextlib.redirect_stdout(stdout_buffer),
            self.assertRaises(SystemExit) as exit_context,
        ):
            manage_cli.run_cli(
                command_line_tool=self._make_syncing_command_line_tool(),
                argv=["alpha", "--help"],
            )
        self.assertEqual(exit_context.exception.code, 0)
        self.assertIn("does alpha", stdout_buffer.getvalue())

    def test_separates_with_spaces_only(
        self,
    ) -> None:
        self.assertNotIn("\t", _get_help(self._make_syncing_command_line_tool()))

    def test_help_outside_a_terminal_is_never_wrapped(
        self,
    ) -> None:
        long_description = " ".join(f"word{_word_index}" for _word_index in range(40))
        long_cmd = manage_cli.Command(
            name="go",
            description=long_description,
            fn=_do_nothing,
        )
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(long_cmd)])
        help_lines = _get_help(command_line_tool).splitlines()
        self.assertTrue(any(_line.endswith(long_description) for _line in help_lines))

    def test_descriptions_share_one_column(
        self,
    ) -> None:
        help_lines = _get_help(self._make_syncing_command_line_tool()).splitlines()
        alpha_line = next(_line for _line in help_lines if "does alpha" in _line)
        dry_run_description = manage_cli._DRY_RUN_FLAG.description
        dry_run_line = next(_line for _line in help_lines if dry_run_description in _line)
        task_description = _message_styles.TASK_STYLE.description
        style_legend_line = next(_line for _line in help_lines if task_description in _line)
        self.assertEqual(alpha_line.index("does alpha"), dry_run_line.index(dry_run_description))
        self.assertEqual(alpha_line.index("does alpha"), style_legend_line.index(task_description))

    def test_longest_label_sets_the_column(
        self,
    ) -> None:
        long_cmd = manage_cli.Command(
            name="a-command-name-longer-than-every-style-legend-label",
            description="long one",
            fn=_do_nothing,
        )
        command_line_tool = _make_command_line_tool(cmd_groups=[_make_cmd_group(long_cmd)])
        self.assertIn(
            "    a-command-name-longer-than-every-style-legend-label  long one",
            _get_help(command_line_tool).splitlines(),
        )

    def test_style_legend_shows_no_symbol_for_a_return(
        self,
    ) -> None:
        return_description = _message_styles.RETURN_STYLE.description
        self.assertRegex(
            _get_help(_make_command_line_tool(cmd_groups=[])),
            re.compile(rf"^ {{4}}Return +{re.escape(return_description)}$", flags=re.MULTILINE),
        )

    def test_style_legend_shows_the_line_start_without_colour_names(
        self,
    ) -> None:
        help_text = _get_help(_make_command_line_tool(cmd_groups=[]))
        success_description = re.escape(_message_styles.OutcomeStatus.SUCCESS.value.description)
        self.assertRegex(
            help_text,
            re.compile(rf"^ {{4}}Outcome +↪ success: +{success_description}$", flags=re.MULTILINE),
        )
        for colour in _message_styles.Colour:
            colour_name = colour.name.lower()
            self.assertNotRegex(help_text, re.compile(rf"\b{colour_name}\b"))

    def test_style_legend_names_each_group_on_its_first_row_only(
        self,
    ) -> None:
        help_lines = _get_help(_make_command_line_tool(cmd_groups=[])).splitlines()
        for message_group in _message_styles.MESSAGE_GROUPS:
            first_row_index = next(
                _line_index for _line_index, _line in enumerate(help_lines)
                if _line.startswith(f"    {message_group.title} ")
            )
            for row_offset, message_style in enumerate(message_group.message_styles):
                if row_offset == 0:
                    group_name_pattern = re.escape(message_group.title)
                else:
                    group_name_pattern = ""
                style_label = manage_cli._CommandLineToolHelp._get_style_label(message_style)
                style_legend_pattern = (
                    rf"^ {{4}}{group_name_pattern} +{re.escape(style_label)} +{re.escape(message_style.description)}$"
                )
                self.assertRegex(help_lines[first_row_index + row_offset], re.compile(style_legend_pattern))

    def test_style_legend_group_names_are_not_styled(
        self,
    ) -> None:
        command_line_tool = _make_command_line_tool(cmd_groups=[])
        command_line_tool_help = manage_cli._CommandLineToolHelp(command_line_tool)
        with mock.patch.object(command_line_tool_help.console, "print") as mock_print:
            command_line_tool_help.print_help()
        printed_rows = [str(_call.args[0]) for _call in mock_print.call_args_list if _call.args]
        task_row = next(_row for _row in printed_rows if "Task " in _row)
        self.assertTrue(task_row.startswith("    Task "))

    def test_str_enum_group_titles_print_their_value(
        self,
    ) -> None:

        class GroupTitle(str, Enum):
            SYNCING = "Syncing with the remote"

        alpha_cmd = manage_cli.Command(
            name="alpha",
            description="does alpha",
            fn=_do_nothing,
        )
        command_line_tool = _make_command_line_tool(
            cmd_groups=[_make_cmd_group(alpha_cmd, title=GroupTitle.SYNCING)],
        )
        help_text = _get_help(command_line_tool)
        self.assertIn("Syncing with the remote", help_text)
        self.assertNotIn("GroupTitle", help_text)


class TestCompletion_Suggestions(unittest.TestCase):

    def _get_suggestions(
        self,
        typed_text: str,
    ) -> list[str]:
        """What a press of Tab after `typed_text` offers, asked of a new process as the shell asks it."""
        with tempfile.TemporaryDirectory() as temporary_dir:
            suggestions_path = Path(temporary_dir) / "suggestions.txt"
            subprocess.run(
                [sys.executable, "-c", _COMPLETED_TOOL_SCRIPT],
                check=False,
                capture_output=True,
                env={
                    **os.environ,
                    "_ARGCOMPLETE": "1",
                    "_ARGCOMPLETE_IFS": "\n",
                    "_ARGCOMPLETE_STDOUT_FILENAME": str(suggestions_path),
                    "COMP_LINE": typed_text,
                    "COMP_POINT": str(len(typed_text)),
                },
            )
            return [_suggestion.strip() for _suggestion in suggestions_path.read_text().splitlines()]

    def test_cmds_are_offered_without_the_flags(
        self,
    ) -> None:
        self.assertEqual(self._get_suggestions("tool "), ["find-text", "show-files"])

    def test_the_start_of_a_cmd_narrows_the_cmds(
        self,
    ) -> None:
        self.assertEqual(self._get_suggestions("tool f"), ["find-text"])

    def test_arg_names_are_offered_after_dashes(
        self,
    ) -> None:
        suggestions = self._get_suggestions("tool find-text --")
        self.assertIn("--text", suggestions)
        self.assertIn("--path", suggestions)

    def test_a_cmd_is_not_run(
        self,
    ) -> None:
        self.assertNotIn("the cmd ran", self._get_suggestions("tool show-files "))


class TestUsageErrors_UnknownInput(unittest.TestCase):

    def _get_error(
        self,
        *typed_args: str,
    ) -> str:
        find_cmd = manage_cli.Command(
            name="find",
            description="find a text",
            fn=_do_nothing,
            args=[
                cmd_args.NamedArgument(
                    long_arg_name="text",
                    description="the text",
                    input_value_type=cmd_args.InputValueTypes.TEXT,
                ),
            ],
        )
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(SystemExit) as exit_context:
            manage_cli.run_cli(
                command_line_tool=_make_command_line_tool(cmd_groups=[_make_cmd_group(find_cmd)]),
                argv=["find", *typed_args],
            )
        self.assertEqual(exit_context.exception.code, 2)
        return stderr_buffer.getvalue()

    def test_a_value_without_its_name_shows_the_usage_of_the_cmd(
        self,
    ) -> None:
        error_text = self._get_error("shock")
        self.assertIn("usage: tool find [-h] [--text <text>]", error_text)
        self.assertIn("unrecognized arguments: shock", error_text)


##
## === ENTRY POINT
##

if __name__ == "__main__":
    unittest.main()

## } U-TEST
