## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import argparse
import datetime
import os
import sys
import traceback

from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, NoReturn

## local
from huginn import (
    _manage_output,
    _message_styles,
    _progress_bar,
    _script_ids,
    cmd_args,
)
from huginn._message_styles import OutcomeStatus as OutcomeStatus
from huginn._progress_bar import ProgressBar as ProgressBar

##
## === LOG FILE
## a tool sets its log file path before `run_cli`: a path, or `None` to log nothing. A script that writes outputs
## calls `set_script_log_file_path` with its output dir instead; until a path is set, messages go to the terminal only.
##


def set_log_file_path(
    *,
    log_file_path: Path | None,
) -> None:
    """Log to `log_file_path` from here on, or to nothing for `None`, and report uncaught exceptions as errors."""
    _manage_output.set_log_file_path(log_file_path=log_file_path)
    sys.excepthook = _report_uncaught_exception


def get_home_log_file_path(
    *,
    tool_name: str,
) -> Path:
    return Path.home() / ".huginn_logs" / f"{tool_name}.log"


def set_script_log_file_path(
    *,
    output_dir: Path,
) -> Path:
    """
    Log this run of the script to a file of its own under `output_dir`, and return the path of that file.

    The path is `<output dir>/logs/<script id>/<YYYY-MM-DD_HH-MM-SS>_<pid>.log`, so no two scripts and no two runs
    ever share a file. The script id is where the running script lives, e.g. `<package>.<module>`, so a renamed
    script starts a new folder. The log starts with the invoked cmd, then the script id, the script file, and the
    working dir. Only the `main` of a script calls this; a library never does.
    """
    script_identity = _script_ids.get_running_script_identity()
    run_started_at = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    run_file_name = f"{run_started_at}_{os.getpid()}.log"
    log_file_path = output_dir.resolve() / "logs" / script_identity.script_id / run_file_name
    set_log_file_path(log_file_path=log_file_path)
    _manage_output.set_log_file_header_items(
        {
            "script id": script_identity.script_id,
            "script file": str(script_identity.script_file_path),
            "working dir": str(Path.cwd()),
        },
    )
    return log_file_path


##
## === OUTPUT
## `text` is raw text: it always prints exactly as written, so a tool supplies the text and the kind of message,
## and huginn handles the styling.
##


def _render_and_route_msg(
    *,
    message_style: _message_styles.MessageStyle,
    text: str,
) -> None:
    msg_rendered = message_style.render(text=text)
    _manage_output.route_msg(msg_rendered)


def _render_and_route_items(
    items: Mapping[str, object],
    *,
    num_indent_spaces: int = 4,
) -> None:
    indent = " " * num_indent_spaces
    for item_name, item_value in items.items():
        msg_text = f"{item_name} = {item_value}"
        msg_rendered = _message_styles.ITEM_STYLE.render(text=msg_text)
        msg_indented = f"{indent}{msg_rendered}"
        _manage_output.route_msg(msg_indented)


def log_note(
    text: str,
    *,
    items: Mapping[str, object] | None = None,
    prepend_empty_line: bool = False,
) -> None:
    """
    Note something about the current task, then its items, one per line; `prepend_empty_line` puts an empty line
    before it, for a section that starts with a note, e.g. a prompt that begins each round of a loop.
    """
    msg_rendered = _message_styles.NOTE_STYLE.render(text=text)
    _manage_output.route_msg(msg_rendered, prepend_empty_line=prepend_empty_line)
    if items is not None:
        _render_and_route_items(items)


def log_task(
    text: str,
    *,
    prepend_empty_line: bool = False,
) -> None:
    """Announce a task that is starting; `prepend_empty_line` puts an empty line before it, to start a new section."""
    msg_rendered = _message_styles.TASK_STYLE.render(text=text)
    _manage_output.route_msg(msg_rendered, prepend_empty_line=prepend_empty_line)
    _manage_output.record_task_start()


def log_outcome(
    text: str,
    *,
    status: OutcomeStatus,
    items: Mapping[str, object] | None = None,
) -> None:
    """
    Report how a task or action ended, then its items, one per line; the status is required, never assumed. A success
    in a task whose actions a dry run skipped is shown as skipped.
    """
    task_skipped_an_action = _manage_output.check_task_skipped_an_action()
    if (status == OutcomeStatus.SUCCESS) and task_skipped_an_action:
        shown_status = OutcomeStatus.SKIPPED
        shown_text = f"{text} (dry run)"
    else:
        shown_status = status
        shown_text = text
    _render_and_route_msg(
        message_style=shown_status.value,
        text=shown_text,
    )
    if items is not None:
        _render_and_route_items(items)


def show_progress(
    text: str,
    *,
    total: float,
    unit: str,
) -> ProgressBar:
    """
    Show how far along a task is, on one line that redraws itself; use it in a `with` block.

    Call `update` on what it gives as the work gets done, with how much of `total` that is, in `unit`, and with any
    extra text as `detail`.
    """
    return _progress_bar.ProgressBar(
        text,
        total=total,
        unit=unit,
    )


def log_return(
    text: str,
) -> None:
    """Hand back what the tool returns: plain text on stdout, with no symbol, colour, or wrapping."""
    msg_rendered = _message_styles.RETURN_STYLE.render(text=text)
    _manage_output.route_msg(msg_rendered, is_return=True)


def exit_with_error(
    text: str,
    *,
    exit_code: int = 1,
) -> NoReturn:
    """Report an error that ends the run, then exit the process with `exit_code`."""
    _render_and_route_msg(
        message_style=OutcomeStatus.ERROR.value,
        text=text,
    )
    sys.exit(exit_code)


def report_failure(
    text: str,
    *,
    raise_error: bool,
    exception_type: type[Exception] = ValueError,
) -> None:
    """
    Raise `exception_type(text)` when `raise_error` is `True`; otherwise report a failure outcome, so the run
    carries on and the caller can return `None`.
    """
    if raise_error:
        raise exception_type(text)
    log_outcome(text, status=OutcomeStatus.FAILURE)


def _report_uncaught_exception(
    exception_type: type[BaseException],
    exception: BaseException,
    exception_traceback: TracebackType | None,
) -> None:
    """
    Report an exception nothing caught as an error outcome, then print its traceback; the log file gets the
    traceback indented under the error line. A keyboard interrupt keeps the plain Python report.
    """
    if issubclass(exception_type, KeyboardInterrupt):
        sys.__excepthook__(exception_type, exception, exception_traceback)
        return
    error_text = str(exception)
    if error_text == "":
        error_text = exception_type.__name__
    _render_and_route_msg(
        message_style=OutcomeStatus.ERROR.value,
        text=error_text,
    )
    traceback_text = "".join(traceback.format_exception(exception_type, exception, exception_traceback))
    traceback_indented = "".join(
        f"    {_traceback_line}\n" for _traceback_line in traceback_text.splitlines()
    )
    _manage_output.append_to_log_file(_manage_output.escape_markup(traceback_indented))
    sys.stderr.write(traceback_text)


##
## === PROMPTS
## a prompt asks the user a question and returns the answer, converted the same way as a cmd arg.
##


def ask(
    text: str,
    *,
    input_value_type: cmd_args.InputValueType,
) -> Any:
    """
    Ask the user a question and return the answer, converted by `input_value_type`.

    With `InputValueTypes.YES_OR_NO`, the question ends in `[y/N]`, and only an answer starting with `y` is yes. With
    any other type, an empty answer, or one that does not convert, reports a failure and asks again.
    """
    answer_is_yes_or_no = input_value_type is cmd_args.InputValueTypes.YES_OR_NO
    if answer_is_yes_or_no:
        question_text = f"{text} [y/N]"
    else:
        question_text = text
    question_rendered = _message_styles.PROMPT_STYLE.render(text=question_text)
    while True:
        answer = _manage_output.read_answer(question_rendered)
        if answer is None:
            exit_with_error(f"no answer to `{question_text}`: input ended.")
        answer_text = answer.strip()
        if answer_is_yes_or_no:
            return input_value_type.convert_fn(answer_text)
        elif answer_text == "":
            log_outcome("answer must not be empty.", status=OutcomeStatus.FAILURE)
        else:
            try:
                return input_value_type.convert_fn(answer_text)
            except (ValueError, argparse.ArgumentTypeError):
                log_outcome(
                    f"answer must be <{input_value_type.placeholder_name}>; got `{answer_text}`.",
                    status=OutcomeStatus.FAILURE,
                )


## } MODULE
