## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import contextlib
import io
import os
import sys
import tempfile
import unittest

from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

## local
from huginn import (
    _manage_output,
    _script_ids,
    cmd_args,
    manage_log,
    manage_shell,
)

##
## === TEST SUITE
##


class TestLogFunctions_Output(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def _capture(
        self,
        log_call: Callable[[], None],
    ) -> tuple[str, str]:
        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stdout(stdout_buffer), contextlib.redirect_stderr(stderr_buffer):
            log_call()
        return (stdout_buffer.getvalue(), stderr_buffer.getvalue())

    def test_log_note_writes_to_stderr_with_its_symbol(
        self,
    ) -> None:
        stdout_text, stderr_text = self._capture(lambda: manage_log.log_note("this rewrites history"))
        self.assertEqual(stdout_text, "")
        self.assertEqual(stderr_text, "○ this rewrites history\n")

    def test_log_task_includes_symbol_and_text(
        self,
    ) -> None:
        _, stderr_text = self._capture(lambda: manage_log.log_task("doing something"))
        self.assertEqual(stderr_text, "● doing something\n")

    def test_log_task_can_prepend_an_empty_line(
        self,
    ) -> None:
        _, stderr_text = self._capture(lambda: manage_log.log_task("next section", prepend_empty_line=True))
        self.assertEqual(stderr_text, "\n● next section\n")

    def test_log_note_can_prepend_an_empty_line(
        self,
    ) -> None:
        _, stderr_text = self._capture(lambda: manage_log.log_note("press enter", prepend_empty_line=True))
        self.assertEqual(stderr_text, "\n○ press enter\n")

    def test_log_outcome_prints_every_status(
        self,
    ) -> None:
        for outcome_status in manage_log.OutcomeStatus:
            _, stderr_text = self._capture(
                lambda: manage_log.log_outcome("it ended", status=outcome_status),
            )
            self.assertTrue(stderr_text.startswith(f"↪ {outcome_status.value.label}: "))
            self.assertTrue(stderr_text.endswith(" it ended\n"))

    def test_log_outcome_requires_a_status(
        self,
    ) -> None:
        with self.assertRaises(TypeError):
            manage_log.log_outcome("it ended")  # pyright: ignore[reportCallIssue]

    def test_log_outcome_prints_its_items_indented_under_it(
        self,
    ) -> None:
        _, stderr_text = self._capture(
            lambda: manage_log.log_outcome(
                "saved",
                status=manage_log.OutcomeStatus.SUCCESS,
                items={
                    "path": "/tmp/out.json",
                    "count": 3,
                },
            ),
        )
        self.assertEqual(stderr_text, "↪ success: saved\n    · path = /tmp/out.json\n    · count = 3\n")

    def test_log_note_prints_its_items_literally(
        self,
    ) -> None:
        _, stderr_text = self._capture(
            lambda: manage_log.log_note(
                "parameters",
                items={"pattern": "[bold]x"},
            ),
        )
        self.assertEqual(stderr_text, "○ parameters\n    · pattern = [bold]x\n")

    def test_log_return_writes_plain_text_to_stdout(
        self,
    ) -> None:
        stdout_text, stderr_text = self._capture(lambda: manage_log.log_return("ahead: 2; behind: 0"))
        self.assertEqual(stderr_text, "")
        self.assertEqual(stdout_text, "ahead: 2; behind: 0\n")

    def test_log_return_is_never_wrapped(
        self,
    ) -> None:
        long_return = " ".join(f"word{_word_index}" for _word_index in range(40))
        stdout_text, _ = self._capture(lambda: manage_log.log_return(long_return))
        self.assertEqual(stdout_text, f"{long_return}\n")

    def test_raw_text_prints_exactly_as_written(
        self,
    ) -> None:
        stdout_text, _ = self._capture(lambda: manage_log.log_return("[News] title"))
        self.assertEqual(stdout_text, "[News] title\n")
        _, stderr_text = self._capture(lambda: manage_log.log_task("checking [red]pins[/]"))
        self.assertEqual(stderr_text, "● checking [red]pins[/]\n")

    def test_exit_with_error_exits_with_status_one(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(SystemExit) as exit_context:
            manage_log.exit_with_error("broken")
        self.assertEqual(exit_context.exception.code, 1)
        self.assertEqual(stderr_buffer.getvalue(), "↪ error: broken\n")


class TestReportFailure_RaiseOrCarryOn(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def test_raises_value_error_by_default(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(ValueError) as error_context:
            manage_log.report_failure("Invalid sim_time: nan.", raise_error=True)
        self.assertEqual(str(error_context.exception), "Invalid sim_time: nan.")
        self.assertEqual(stderr_buffer.getvalue(), "")

    def test_raises_the_exception_type_of_the_caller(
        self,
    ) -> None:
        with self.assertRaises(FileNotFoundError):
            manage_log.report_failure(
                "no snapshot at <path>.",
                raise_error=True,
                exception_type=FileNotFoundError,
            )

    def test_carrying_on_reports_a_failure_outcome(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_log.report_failure("Invalid sim_time: nan.", raise_error=False)
        self.assertEqual(stderr_buffer.getvalue(), "↪ failure: Invalid sim_time: nan.\n")


class TestLogOutcome_DryRun(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        _manage_output.set_built_in_params(_manage_output.BuiltInParams(dry_run=True))

    def _run_task(
        self,
        *,
        skips_an_action: bool,
        status: manage_log.OutcomeStatus,
    ) -> str:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            manage_log.log_task("making it")
            if skips_an_action:
                manage_shell.run_cmd_and_show_output(cmd_parts=["touch", "<file>"])
            manage_log.log_outcome("made it", status=status)
        return stderr_buffer.getvalue()

    def test_success_after_a_skipped_action_is_shown_as_skipped(
        self,
    ) -> None:
        stderr_text = self._run_task(
            skips_an_action=True,
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        self.assertEqual(stderr_text.splitlines()[-1], "↪ skipped: made it (dry run)")

    def test_success_with_no_skipped_action_stays_a_success(
        self,
    ) -> None:
        stderr_text = self._run_task(
            skips_an_action=False,
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        self.assertEqual(stderr_text.splitlines()[-1], "↪ success: made it")

    def test_other_statuses_are_kept_after_a_skipped_action(
        self,
    ) -> None:
        stderr_text = self._run_task(
            skips_an_action=True,
            status=manage_log.OutcomeStatus.WARNING,
        )
        self.assertEqual(stderr_text.splitlines()[-1], "↪ warning: made it")

    def test_a_skip_in_an_earlier_task_does_not_carry_over(
        self,
    ) -> None:
        self._run_task(
            skips_an_action=True,
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        stderr_text = self._run_task(
            skips_an_action=False,
            status=manage_log.OutcomeStatus.SUCCESS,
        )
        self.assertEqual(stderr_text.splitlines()[-1], "↪ success: made it")


class TestUncaughtException_Report(unittest.TestCase):

    log_file_path: Path

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        excepthook_before = sys.excepthook
        self.addCleanup(setattr, sys, "excepthook", excepthook_before)
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.log_file_path = Path(temporary_directory.name) / "tool.log"

    def _raise_and_report(
        self,
        exception: BaseException,
    ) -> str:
        stderr_buffer = io.StringIO()
        try:
            raise exception
        except BaseException as caught_exception:
            with contextlib.redirect_stderr(stderr_buffer):
                sys.excepthook(type(caught_exception), caught_exception, caught_exception.__traceback__)
        return stderr_buffer.getvalue()

    def test_setting_the_log_file_path_installs_the_hook(
        self,
    ) -> None:
        manage_log.set_log_file_path(log_file_path=None)
        self.assertIs(sys.excepthook, manage_log._report_uncaught_exception)

    def test_reports_an_error_line_then_the_traceback(
        self,
    ) -> None:
        manage_log.set_log_file_path(log_file_path=self.log_file_path)
        stderr_text = self._raise_and_report(RuntimeError("snapshot [3] is missing"))
        stderr_lines = stderr_text.splitlines()
        self.assertEqual(stderr_lines[0], "↪ error: snapshot [3] is missing")
        self.assertEqual(stderr_lines[1], "Traceback (most recent call last):")
        self.assertEqual(stderr_lines[-1], "RuntimeError: snapshot [3] is missing")
        log_lines = self.log_file_path.read_text().splitlines()
        self.assertTrue(log_lines[1].endswith("] ↪ error: snapshot [3] is missing"))
        self.assertTrue(log_lines[2].endswith("]     Traceback (most recent call last):"))
        self.assertTrue(log_lines[-1].endswith("]     RuntimeError: snapshot [3] is missing"))

    def test_exception_with_no_message_is_named_by_its_type(
        self,
    ) -> None:
        manage_log.set_log_file_path(log_file_path=None)
        stderr_text = self._raise_and_report(KeyError())
        self.assertTrue(stderr_text.startswith("↪ error: KeyError\n"))


class TestAsk_Answers(unittest.TestCase):

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)

    def _ask(
        self,
        *,
        answers: list[str],
        input_value_type: cmd_args.InputValueType,
    ) -> tuple[Any, str]:
        stderr_buffer = io.StringIO()
        with mock.patch("builtins.input", side_effect=answers), contextlib.redirect_stderr(stderr_buffer):
            answer = manage_log.ask(
                "save it again?",
                input_value_type=input_value_type,
            )
        return (answer, stderr_buffer.getvalue())

    def test_yes_or_no_shows_the_default_and_a_piped_answer(
        self,
    ) -> None:
        _, stderr_text = self._ask(
            answers=["y"],
            input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
        )
        self.assertEqual(stderr_text, "? save it again? [y/N] y\n")

    def test_yes_or_no_is_yes_only_for_an_answer_starting_with_y(
        self,
    ) -> None:
        for answer_text, expected_answer in [
            ("y", True),
            ("Yes", True),
            ("", False),
            ("n", False),
            ("maybe", False),
        ]:
            answer, _ = self._ask(
                answers=[answer_text],
                input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
            )
            self.assertEqual(answer, expected_answer)

    def test_value_is_converted(
        self,
    ) -> None:
        answer, _ = self._ask(
            answers=[" 45 "],
            input_value_type=cmd_args.InputValueTypes.NUMBER,
        )
        self.assertEqual(answer, 45)

    def test_bad_answer_reports_a_failure_and_asks_again(
        self,
    ) -> None:
        answer, stderr_text = self._ask(
            answers=["", "many", "7"],
            input_value_type=cmd_args.InputValueTypes.NUMBER,
        )
        self.assertEqual(answer, 7)
        self.assertIn("↪ failure: answer must not be empty.\n", stderr_text)
        self.assertIn("↪ failure: answer must be <number>; got `many`.\n", stderr_text)
        self.assertEqual(stderr_text.count("? save it again? "), 3)

    def test_no_answer_ends_the_run(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with (
                mock.patch("builtins.input", side_effect=EOFError),
                contextlib.redirect_stderr(stderr_buffer),
                self.assertRaises(SystemExit) as exit_context,
        ):
            manage_log.ask(
                "save it again?",
                input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
            )
        self.assertEqual(exit_context.exception.code, 1)
        self.assertIn(
            "↪ error: no answer to `save it again? [y/N]`: input ended.\n",
            stderr_buffer.getvalue(),
        )

    def test_unset_log_file_path_still_asks(
        self,
    ) -> None:
        answer, stderr_text = self._ask(
            answers=["y"],
            input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
        )
        self.assertTrue(answer)
        self.assertEqual(stderr_text, "? save it again? [y/N] y\n")

    def test_question_and_answer_are_logged_as_one_line(
        self,
    ) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        log_file_path = Path(temporary_directory.name) / "tool.log"
        manage_log.set_log_file_path(log_file_path=log_file_path)
        self._ask(
            answers=["y"],
            input_value_type=cmd_args.InputValueTypes.YES_OR_NO,
        )
        log_lines = log_file_path.read_text().splitlines()
        self.assertTrue(log_lines[-1].endswith("] ? save it again? [y/N] y"))


class TestScriptLogFilePath_Layout(unittest.TestCase):

    output_dir: Path
    script_identity: _script_ids.ScriptIdentity = _script_ids.ScriptIdentity(
        script_id="ww_package._scripts.plot_slices",
        script_file_path=Path("/repo/src/ww_package/_scripts/plot_slices.py"),
    )

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        excepthook_before = sys.excepthook
        self.addCleanup(setattr, sys, "excepthook", excepthook_before)
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.output_dir = Path(temporary_directory.name).resolve()
        identity_patch = mock.patch.object(
            _script_ids,
            "get_running_script_identity",
            return_value=self.script_identity,
        )
        identity_patch.start()
        self.addCleanup(identity_patch.stop)

    def test_path_is_logs_then_script_id_then_one_file_per_run(
        self,
    ) -> None:
        log_file_path = manage_log.set_script_log_file_path(output_dir=self.output_dir)
        script_logs_dir = self.output_dir / "logs" / "ww_package._scripts.plot_slices"
        self.assertEqual(log_file_path.parent, script_logs_dir)
        self.assertRegex(
            log_file_path.name,
            rf"^\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}-\d{{2}}_{os.getpid()}\.log$",
        )

    def test_run_starts_with_the_cmd_then_the_header_items(
        self,
    ) -> None:
        log_file_path = manage_log.set_script_log_file_path(output_dir=self.output_dir)
        with contextlib.redirect_stderr(io.StringIO()):
            manage_log.log_note("first message")
        log_lines = [_log_line.split("] ", 1)[1] for _log_line in log_file_path.read_text().splitlines()]
        self.assertTrue(log_lines[0].startswith("$ "))
        self.assertEqual(log_lines[1], "    · script id = ww_package._scripts.plot_slices")
        self.assertEqual(log_lines[2], "    · script file = /repo/src/ww_package/_scripts/plot_slices.py")
        self.assertEqual(log_lines[3], f"    · working dir = {Path.cwd()}")
        self.assertEqual(log_lines[4], "○ first message")

    def test_installs_the_crash_hook(
        self,
    ) -> None:
        manage_log.set_script_log_file_path(output_dir=self.output_dir)
        self.assertIs(sys.excepthook, manage_log._report_uncaught_exception)

    def test_a_later_plain_path_has_no_header(
        self,
    ) -> None:
        manage_log.set_script_log_file_path(output_dir=self.output_dir)
        tool_log_file_path = self.output_dir / "tool.log"
        manage_log.set_log_file_path(log_file_path=tool_log_file_path)
        with contextlib.redirect_stderr(io.StringIO()):
            manage_log.log_note("tool message")
        log_lines = tool_log_file_path.read_text().splitlines()
        self.assertEqual(len(log_lines), 2)


##
## === ENTRY POINT
##

if __name__ == "__main__":
    unittest.main()

## } U-TEST
