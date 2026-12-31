## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import contextlib
import functools
import io
import signal
import subprocess
import tempfile
import unittest

from pathlib import Path
from unittest import mock

## local
from huginn import _manage_output, manage_shell

##
## === HELPERS
##


def _turn_on_dry_run() -> None:
    _manage_output.set_built_in_params(_manage_output.BuiltInParams(dry_run=True))


def _save_notes(
    *,
    notes_path: Path,
) -> None:
    notes_path.write_text("notes")


def _do_nothing() -> None:
    pass


def _raise_disk_full() -> None:
    raise OSError("disk full")


def _count_notes(
    *,
    notes: list[str],
) -> int:
    return len(notes)


def _return_text() -> str:
    return "text"


def _raise_unreachable() -> str:
    raise ConnectionError("unreachable")


##
## === TEST SUITE
##


class TestPrintedCmds_Quoting(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def _print_query(
        self,
        cmd_parts: manage_shell.CmdParts,
    ) -> str:
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            mock_run.return_value = mock.MagicMock(
                stdout="",
                returncode=0,
            )
            manage_shell.query_cmd_and_capture_output(cmd_parts=cmd_parts)
        return stderr_buffer.getvalue()

    def test_arg_with_spaces_is_quoted(
        self,
    ) -> None:
        self.assertEqual(
            self._print_query(["git", "commit", "-m", "a message"]),
            "→ query-cmd: git commit -m 'a message'\n",
        )

    def test_brackets_in_args_print_literally(
        self,
    ) -> None:
        self.assertEqual(self._print_query(["ls", "[red]"]), "→ query-cmd: ls '[red]'\n")


class TestPrintedCmds_Wrapping(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def _print_and_run_query(
        self,
        cmd_parts: manage_shell.CmdParts,
    ) -> tuple[str, list[str]]:
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            mock_run.return_value = mock.MagicMock(
                stdout="",
                returncode=0,
            )
            manage_shell.query_cmd_and_capture_output(cmd_parts=cmd_parts)
        return stderr_buffer.getvalue(), mock_run.call_args.args[0]

    def test_grouped_cmd_runs_as_the_flat_args(
        self,
    ) -> None:
        _, run_cmd_parts = self._print_and_run_query(["tool", ("--file", "a.txt"), "--quiet"])
        self.assertEqual(run_cmd_parts, ["tool", "--file", "a.txt", "--quiet"])

    def test_short_grouped_cmd_stays_on_one_line(
        self,
    ) -> None:
        printed_text, _ = self._print_and_run_query(["tool", ("--file", "a.txt"), "--quiet"])
        self.assertEqual(printed_text, "→ query-cmd: tool --file a.txt --quiet\n")

    def test_long_grouped_cmd_puts_each_later_element_on_its_own_line(
        self,
    ) -> None:
        long_path = "/tmp/" + "x" * 60
        printed_text, _ = self._print_and_run_query(
            ["tool", ("--model", long_path), ("--file", long_path), "--quiet", "out dir"],
        )
        expected_lines = [
            f"→ query-cmd: tool --model {long_path} \\",
            f"    --file {long_path} \\",
            "    --quiet \\",
            "    'out dir'",
        ]
        self.assertEqual(printed_text, "\n".join(expected_lines) + "\n")

    def test_long_flat_cmd_stays_on_one_line(
        self,
    ) -> None:
        long_path = "/tmp/" + "x" * 120
        printed_text, _ = self._print_and_run_query(["tool", "--file", long_path])
        self.assertEqual(printed_text, f"→ query-cmd: tool --file {long_path}\n")

    def test_wrapped_cmd_pastes_back_as_the_same_args(
        self,
    ) -> None:
        long_path = "/tmp/" + "x" * 60
        cmd_parts: manage_shell.CmdParts = ["tool", ("--model", long_path), ("--file", "a b.txt"), "--quiet"]
        printed_text, run_cmd_parts = self._print_and_run_query(cmd_parts)
        printed_cmd = printed_text.removeprefix("→ query-cmd: ")
        shell_result = subprocess.run(
            ["sh", "-c", f"set -- {printed_cmd}\nprintf '%s\\n' \"$@\""],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(shell_result.stdout.splitlines(), run_cmd_parts)


class TestRunners_KeywordOnly(unittest.TestCase):

    def test_positional_args_are_rejected(
        self,
    ) -> None:
        with self.assertRaises(TypeError):
            manage_shell.query_cmd_and_capture_output(["true"])  # pyright: ignore[reportCallIssue]
        with self.assertRaises(TypeError):
            manage_shell.query_cmd_and_discard_output(["true"])  # pyright: ignore[reportCallIssue]


class TestRunCmdAndShowOutput_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_dry_run_skips_logs_and_counts_as_success(
        self,
    ) -> None:
        _turn_on_dry_run()
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            cmd_has_succeeded = manage_shell.run_cmd_and_show_output(cmd_parts=["git", "push"])
        mock_run.assert_not_called()
        self.assertTrue(cmd_has_succeeded)
        self.assertEqual(stderr_buffer.getvalue(), "→ skipped run-cmd: git push\n")

    def test_dry_run_line_uses_the_change_symbol_with_the_skipped_label_and_colour(
        self,
    ) -> None:
        _turn_on_dry_run()
        with mock.patch.object(_manage_output, "route_msg") as mock_route_msg:
            manage_shell.run_cmd_and_show_output(cmd_parts=["git", "push"])
        msg_rendered = mock_route_msg.call_args.args[0]
        self.assertEqual(msg_rendered, "[#B86B00]→ skipped run-cmd: git push[/]")

    def test_logs_and_executes_when_not_dry_run(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            mock_run.return_value = mock.MagicMock(returncode=0)
            cmd_has_succeeded = manage_shell.run_cmd_and_show_output(cmd_parts=["git", "status"])
        mock_run.assert_called_once()
        self.assertTrue(cmd_has_succeeded)
        self.assertEqual(stderr_buffer.getvalue(), "→ run-cmd: git status\n")

    def test_failure_raises_by_default(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(subprocess.CalledProcessError):
            manage_shell.run_cmd_and_show_output(cmd_parts=["false"])

    def test_failure_returns_false_when_not_raising(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_has_succeeded = manage_shell.run_cmd_and_show_output(
                cmd_parts=["false"],
                raise_error=False,
            )
        self.assertFalse(cmd_has_succeeded)


class TestRunCmdAndDiscardOutput_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_shows_the_cmd_and_discards_its_output(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            mock_run.return_value = mock.MagicMock(returncode=0)
            cmd_has_succeeded = manage_shell.run_cmd_and_discard_output(cmd_parts=["xclip", "notes.txt"])
        self.assertTrue(cmd_has_succeeded)
        self.assertEqual(stderr_buffer.getvalue(), "→ run-cmd: xclip notes.txt\n")
        self.assertEqual(mock_run.call_args.kwargs["stdout"], subprocess.DEVNULL)
        self.assertEqual(mock_run.call_args.kwargs["stderr"], subprocess.DEVNULL)

    def test_dry_run_skips_and_counts_as_success(
        self,
    ) -> None:
        _turn_on_dry_run()
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            cmd_has_succeeded = manage_shell.run_cmd_and_discard_output(cmd_parts=["xclip", "notes.txt"])
        mock_run.assert_not_called()
        self.assertTrue(cmd_has_succeeded)
        self.assertEqual(stderr_buffer.getvalue(), "→ skipped run-cmd: xclip notes.txt\n")

    def test_failure_returns_false_when_not_raising(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_has_succeeded = manage_shell.run_cmd_and_discard_output(
                cmd_parts=["false"],
                raise_error=False,
            )
        self.assertFalse(cmd_has_succeeded)


class TestRunCmdInBackground_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_dry_run_skips_and_returns_none(
        self,
    ) -> None:
        _turn_on_dry_run()
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.Popen") as mock_popen, contextlib.redirect_stderr(stderr_buffer):
            process = manage_shell.run_cmd_in_background(cmd_parts=["sleep", "30"])
        mock_popen.assert_not_called()
        self.assertIsNone(process)
        self.assertEqual(stderr_buffer.getvalue(), "→ skipped run-cmd: sleep 30\n")
        self.assertEqual(_manage_output.get_num_skipped_actions(), 1)

    def test_shows_the_cmd_and_stops_it_with_sigint(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            process = manage_shell.run_cmd_in_background(cmd_parts=["sleep", "30"])
        assert process is not None
        exit_code = manage_shell.stop_cmd_in_background(process)
        self.assertEqual(stderr_buffer.getvalue(), "→ run-cmd: sleep 30\n")
        self.assertEqual(exit_code, -signal.SIGINT)

    def test_stopping_a_cmd_that_already_ended_returns_its_exit_code(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            process = manage_shell.run_cmd_in_background(cmd_parts=["false"])
        assert process is not None
        process.wait()
        self.assertEqual(manage_shell.stop_cmd_in_background(process), 1)


class TestRunFn_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_dry_run_skips_the_fn_shows_it_and_counts_it(
        self,
    ) -> None:
        _turn_on_dry_run()
        with tempfile.TemporaryDirectory() as temp_dir:
            notes_path = Path(temp_dir) / "notes.md"
            stderr_buffer = io.StringIO()
            with contextlib.redirect_stderr(stderr_buffer):
                manage_shell.run_fn(
                    fn=_save_notes,
                    fn_kwargs={"notes_path": notes_path},
                    purpose="save the notes",
                )
            self.assertFalse(notes_path.exists())
        self.assertEqual(
            stderr_buffer.getvalue(),
            f"→ skipped run-fn: {__name__}._save_notes(...)\n    · purpose = save the notes\n",
        )
        self.assertEqual(_manage_output.get_num_skipped_actions(), 1)

    def test_calls_the_fn_and_shows_its_name_purpose_and_items(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            notes_path = Path(temp_dir) / "notes.md"
            stderr_buffer = io.StringIO()
            with contextlib.redirect_stderr(stderr_buffer):
                manage_shell.run_fn(
                    fn=_save_notes,
                    fn_kwargs={"notes_path": notes_path},
                    purpose="save the notes",
                    items={"output": notes_path},
                )
            self.assertEqual(notes_path.read_text(), "notes")
        self.assertEqual(
            stderr_buffer.getvalue(),
            f"→ run-fn: {__name__}._save_notes(...)\n    · purpose = save the notes\n    · output = {notes_path}\n",
        )
        self.assertEqual(_manage_output.get_num_skipped_actions(), 0)

    def test_a_fn_without_args_is_shown_with_empty_brackets(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_shell.run_fn(
                fn=_do_nothing,
                purpose="do nothing",
            )
        self.assertIn(f"→ run-fn: {__name__}._do_nothing()\n", stderr_buffer.getvalue())

    def test_a_lambda_or_partial_is_rejected(
        self,
    ) -> None:
        for unnamed_fn in [lambda: None, functools.partial(_do_nothing)]:
            with self.subTest(unnamed_fn=unnamed_fn), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(ValueError):
                    manage_shell.run_fn(
                        fn=unnamed_fn,
                        purpose="do nothing",
                    )

    def test_an_error_from_the_fn_is_passed_on(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(OSError):
            manage_shell.run_fn(
                fn=_raise_disk_full,
                purpose="fail",
            )

    def test_positional_args_are_rejected(
        self,
    ) -> None:
        with self.assertRaises(TypeError):
            manage_shell.run_fn(_do_nothing, "do nothing")  # pyright: ignore[reportCallIssue]


class TestQueryFn_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_returns_the_value_and_shows_its_name_purpose_and_items(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            num_notes = manage_shell.query_fn(
                fn=_count_notes,
                fn_kwargs={"notes": ["first", "second"]},
                purpose="count the notes",
                items={"source": "notes service"},
            )
        self.assertEqual(num_notes, 2)
        self.assertEqual(
            stderr_buffer.getvalue(),
            f"→ query-fn: {__name__}._count_notes(...)\n    · purpose = count the notes\n    · source = notes service\n",
        )

    def test_dry_run_still_runs_the_fn_and_counts_nothing(
        self,
    ) -> None:
        _turn_on_dry_run()
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            text = manage_shell.query_fn(
                fn=_return_text,
                purpose="return text",
            )
        self.assertEqual(text, "text")
        self.assertIn(f"→ query-fn: {__name__}._return_text()\n", stderr_buffer.getvalue())
        self.assertEqual(_manage_output.get_num_skipped_actions(), 0)

    def test_hide_actions_leaves_the_action_off_the_terminal(
        self,
    ) -> None:
        _manage_output.set_built_in_params(_manage_output.BuiltInParams(hide_actions=True))
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            text = manage_shell.query_fn(
                fn=_return_text,
                purpose="return text",
            )
        self.assertEqual(text, "text")
        self.assertEqual(stderr_buffer.getvalue(), "")

    def test_a_lambda_or_partial_is_rejected(
        self,
    ) -> None:
        for unnamed_fn in [lambda: "text", functools.partial(_return_text)]:
            with self.subTest(unnamed_fn=unnamed_fn), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(ValueError):
                    manage_shell.query_fn(
                        fn=unnamed_fn,
                        purpose="return text",
                    )

    def test_an_error_from_the_fn_is_passed_on(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(ConnectionError):
            manage_shell.query_fn(
                fn=_raise_unreachable,
                purpose="fail",
            )

    def test_positional_args_are_rejected(
        self,
    ) -> None:
        with self.assertRaises(TypeError):
            manage_shell.query_fn(_return_text, "return text")  # pyright: ignore[reportCallIssue]


class TestRunCmdAndCaptureOutput_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_returns_empty_string_in_dry_run(
        self,
    ) -> None:
        _turn_on_dry_run()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(io.StringIO()):
            captured_output = manage_shell.run_cmd_and_capture_output(
                cmd_parts=["git", "rev-list", "--count", "HEAD"],
            )
        mock_run.assert_not_called()
        self.assertEqual(captured_output, "")

    def test_strips_and_passes_working_directory(
        self,
    ) -> None:
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(io.StringIO()):
            mock_run.return_value = mock.MagicMock(
                stdout="3\n",
                returncode=0,
            )
            captured_output = manage_shell.run_cmd_and_capture_output(
                cmd_parts=["git", "rev-list", "--count", "HEAD"],
                working_directory=Path("/tmp"),
            )
        self.assertEqual(captured_output, "3")
        self.assertEqual(mock_run.call_args.kwargs["cwd"], Path("/tmp"))


class TestQueryCmdAndShowOutput_Behaviour(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_shows_the_cmd_as_a_query_and_runs_it(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(stderr_buffer):
            mock_run.return_value = mock.MagicMock(returncode=0)
            cmd_has_succeeded = manage_shell.query_cmd_and_show_output(
                cmd_parts=["git", "log"],
                working_directory=Path("/tmp"),
            )
        self.assertTrue(cmd_has_succeeded)
        self.assertEqual(stderr_buffer.getvalue(), "→ query-cmd: git log\n")
        self.assertEqual(mock_run.call_args.kwargs["cwd"], Path("/tmp"))

    def test_runs_even_in_dry_run(
        self,
    ) -> None:
        _turn_on_dry_run()
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(io.StringIO()):
            mock_run.return_value = mock.MagicMock(returncode=0)
            manage_shell.query_cmd_and_show_output(cmd_parts=["git", "log"])
        mock_run.assert_called_once()
        self.assertEqual(_manage_output.get_num_skipped_actions(), 0)

    def test_failure_raises_unless_told_not_to(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(subprocess.CalledProcessError):
            manage_shell.query_cmd_and_show_output(cmd_parts=["false"])
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_has_succeeded = manage_shell.query_cmd_and_show_output(
                cmd_parts=["false"],
                raise_error=False,
            )
        self.assertFalse(cmd_has_succeeded)


class TestQueryCmdAndCaptureOutput_Behaviour(unittest.TestCase):

    def test_raises_on_failure_by_default(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(subprocess.CalledProcessError):
            manage_shell.query_cmd_and_capture_output(cmd_parts=["false"])

    def test_returns_empty_string_when_not_raising(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            query_output = manage_shell.query_cmd_and_capture_output(
                cmd_parts=["false"],
                raise_error=False,
            )
        self.assertEqual(query_output, "")

    def test_passes_working_directory(
        self,
    ) -> None:
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(io.StringIO()):
            mock_run.return_value = mock.MagicMock(
                stdout="main\n",
                returncode=0,
            )
            manage_shell.query_cmd_and_capture_output(
                cmd_parts=["git", "branch", "--show-current"],
                working_directory=Path("/tmp"),
            )
        self.assertEqual(mock_run.call_args.kwargs["cwd"], Path("/tmp"))


class TestQueryCmdAndCaptureOutcome_Outcome(unittest.TestCase):

    working_directory: Path

    def setUp(
        self,
    ) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.working_directory = Path(temporary_directory.name)

    def test_records_cmd_output_and_exit_code(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_outcome = manage_shell.query_cmd_and_capture_outcome(
                cmd_parts=["echo", "a b"],
                working_directory=self.working_directory,
            )
        self.assertEqual(cmd_outcome.cmd, "echo 'a b'")
        self.assertEqual(cmd_outcome.working_directory, self.working_directory)
        self.assertEqual(cmd_outcome.stdout, "a b\n")
        self.assertTrue(cmd_outcome.has_succeeded)

    def test_does_not_raise_on_failure(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_outcome = manage_shell.query_cmd_and_capture_outcome(cmd_parts=["false"])
        self.assertFalse(cmd_outcome.has_succeeded)

    def test_missing_program_is_exit_status_127(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_outcome = manage_shell.query_cmd_and_capture_outcome(
                cmd_parts=["huginn-no-such-program"],
            )
        self.assertEqual(cmd_outcome.exit_code, 127)
        self.assertEqual(cmd_outcome.stderr, "command not found: `huginn-no-such-program`.")


class TestQueryCmdAndDiscardOutput_Behaviour(unittest.TestCase):

    def test_shows_the_cmd_and_returns_the_exit_code(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            exit_code = manage_shell.query_cmd_and_discard_output(cmd_parts=["false"])
        self.assertEqual(exit_code, 1)
        self.assertEqual(stderr_buffer.getvalue(), "→ query-cmd: false\n")

    def test_passes_working_directory(
        self,
    ) -> None:
        with mock.patch("subprocess.run") as mock_run:
            mock_run.return_value = mock.MagicMock(returncode=0)
            manage_shell.query_cmd_and_discard_output(
                cmd_parts=["true"],
                working_directory=Path("/tmp"),
            )
        self.assertEqual(mock_run.call_args.kwargs["cwd"], Path("/tmp"))


class TestRunners_Timeout(unittest.TestCase):

    slow_cmd_parts: list[str] = ["sleep", "5"]
    timeout_seconds: float = 0.1

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_runners_raise_timeout_expired_by_default(
        self,
    ) -> None:
        runners = [
            manage_shell.run_cmd_and_show_output,
            manage_shell.run_cmd_and_discard_output,
            manage_shell.run_cmd_and_capture_output,
            manage_shell.query_cmd_and_show_output,
            manage_shell.query_cmd_and_capture_output,
        ]
        for runner in runners:
            with self.subTest(runner=runner.__name__):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(subprocess.TimeoutExpired):
                    runner(
                        cmd_parts=self.slow_cmd_parts,
                        timeout_seconds=self.timeout_seconds,
                    )

    def test_runners_return_their_failure_value_when_not_raising(
        self,
    ) -> None:
        runners_and_failure_values = [
            (manage_shell.run_cmd_and_show_output, False),
            (manage_shell.run_cmd_and_discard_output, False),
            (manage_shell.query_cmd_and_show_output, False),
            (manage_shell.query_cmd_and_capture_output, ""),
        ]
        for runner, failure_value in runners_and_failure_values:
            with self.subTest(runner=runner.__name__):
                with contextlib.redirect_stderr(io.StringIO()):
                    returned_value = runner(
                        cmd_parts=self.slow_cmd_parts,
                        raise_error=False,
                        timeout_seconds=self.timeout_seconds,
                    )
                self.assertEqual(returned_value, failure_value)

    def test_capture_outcome_reports_exit_status_124(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            cmd_outcome = manage_shell.query_cmd_and_capture_outcome(
                cmd_parts=self.slow_cmd_parts,
                timeout_seconds=self.timeout_seconds,
            )
        self.assertEqual(cmd_outcome.exit_code, 124)
        self.assertEqual(cmd_outcome.stderr, f"timed out after {self.timeout_seconds} s.")
        self.assertFalse(cmd_outcome.has_succeeded)

    def test_discard_output_query_returns_exit_status_124(
        self,
    ) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            exit_code = manage_shell.query_cmd_and_discard_output(
                cmd_parts=self.slow_cmd_parts,
                timeout_seconds=self.timeout_seconds,
            )
        self.assertEqual(exit_code, 124)

    def test_no_timeout_by_default(
        self,
    ) -> None:
        with mock.patch("subprocess.run") as mock_run, contextlib.redirect_stderr(io.StringIO()):
            mock_run.return_value = mock.MagicMock(
                returncode=0,
                stdout="",
            )
            manage_shell.run_cmd_and_show_output(cmd_parts=["true"])
            manage_shell.query_cmd_and_capture_output(cmd_parts=["true"])
        for call in mock_run.call_args_list:
            self.assertIsNone(call.kwargs["timeout"])


##
## === ENTRY POINT
##

if __name__ == "__main__":
    unittest.main()

## } U-TEST
