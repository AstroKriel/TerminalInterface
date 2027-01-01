## { U-TEST

##
## === DEPENDENCIES
##

## stdlib
import contextlib
import io
import tempfile
import unittest

from pathlib import Path
from unittest import mock

## third-party
from rich.console import Console as rich_Console

## local
from huginn import (
    _manage_output,
    _progress_bar,
    manage_log,
)

##
## === TEST SUITE
##


class TestShowProgress_OutsideTerminal(unittest.TestCase):

    log_file_path: Path

    def setUp(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        self.addCleanup(_manage_output.reset_active_state)
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.log_file_path = Path(temporary_directory.name) / "tool.log"
        _manage_output.set_log_file_path(log_file_path=self.log_file_path)

    def _run_three_steps(
        self,
    ) -> list[str]:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            with manage_log.show_progress(
                "growing [x]",
                total=3,
                unit="minutes",
            ) as progress_bar:
                progress_bar.update(1.9)
                progress_bar.update(2, detail="nearly")
                progress_bar.update(3)
        return stderr_buffer.getvalue().splitlines()

    def test_quick_task_only_prints_its_end(
        self,
    ) -> None:
        self.assertEqual(self._run_three_steps(), ["○ growing [x]: 3 of 3 minutes, nearly, in 0 s"])

    def test_slow_task_prints_plain_lines(
        self,
    ) -> None:
        with mock.patch.object(_progress_bar, "_PLAIN_LINE_INTERVAL_SECONDS", 0.0):
            lines = self._run_three_steps()
        self.assertEqual(
            lines,
            [
                "○ growing [x]: 1 of 3 minutes",
                "○ growing [x]: 2 of 3 minutes, nearly",
                "○ growing [x]: 3 of 3 minutes, nearly, in 0 s",
            ],
        )

    def test_log_file_only_gets_the_end(
        self,
    ) -> None:
        with mock.patch.object(_progress_bar, "_PLAIN_LINE_INTERVAL_SECONDS", 0.0):
            self._run_three_steps()
        log_lines = self.log_file_path.read_text().splitlines()
        self.assertEqual(len(log_lines), 2)  # the invoked cmd comes first
        self.assertTrue(log_lines[1].endswith("3 of 3 minutes, nearly, in 0 s"))

    def test_failed_task_says_how_far_it_came(
        self,
    ) -> None:
        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer), self.assertRaises(RuntimeError):
            with manage_log.show_progress(
                "growing",
                total=3,
                unit="minutes",
            ) as progress_bar:
                progress_bar.update(1)
                raise RuntimeError
        self.assertEqual(stderr_buffer.getvalue(), "○ growing: 1 of 3 minutes, in 0 s\n")

    def test_total_must_be_above_zero(
        self,
    ) -> None:
        with self.assertRaises(ValueError):
            manage_log.show_progress(
                "growing",
                total=0,
                unit="minutes",
            )


class TestShowProgress_InTerminal(unittest.TestCase):

    def test_line_redraws_and_other_messages_still_show(
        self,
    ) -> None:
        _manage_output.reset_active_state()
        terminal_buffer = io.StringIO()
        terminal = rich_Console(
            file=terminal_buffer,
            force_terminal=True,
            width=120,
        )
        with mock.patch.object(_manage_output, "_CONSOLE_STDERR", terminal):
            with manage_log.show_progress(
                "growing [x]",
                total=2,
                unit="minutes",
            ) as progress_bar:
                progress_bar.update(1)
                manage_log.log_note("meanwhile")
                progress_bar.update(2, detail="done")
        terminal_text = terminal_buffer.getvalue()
        self.assertIn("meanwhile", terminal_text)
        self.assertIn("growing [x]", terminal_text)
        self.assertIn("100%  2 of 2 minutes", terminal_text)
        self.assertIn("taken, done", terminal_text)


##
## === ENTRY POINT
##

if __name__ == "__main__":
    unittest.main()

## } U-TEST
