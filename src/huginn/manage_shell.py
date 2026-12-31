## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import dataclasses
import inspect
import shlex
import signal
import subprocess
from collections.abc import (
    Callable,
    Mapping,
    Sequence,
)
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

## local
from huginn import _manage_output, _message_styles

##
## === COMMAND RUNNERS
## every runner prints its command with `_format_cmd` before running it; `run_fn` and `query_fn` print the fn they
## call instead.
##

_CMD_NOT_FOUND_EXIT_CODE = 127
_TIMED_OUT_EXIT_CODE = 124
_STOP_TIMEOUT_SECONDS = 5
_ACTION_ITEM_INDENT = " " * 4
_MAX_CMD_LINE_CHARS = 100
_CMD_CONTINUATION_INDENT = " " * 4

## an element is one arg, or a tuple of args that belong together, e.g. `("--model", <path>)`
CmdPart = str | tuple[str, ...]
CmdParts = Sequence[CmdPart]

## what the fn given to `query_fn` returns, passed back to the tool unchanged
FnReturn = TypeVar("FnReturn")


def _flatten_cmd_parts(
    cmd_parts: CmdParts,
) -> list[str]:
    """Return the args of `cmd_parts` as one flat list, in order, as the command runs."""
    flat_cmd_parts: list[str] = []
    for cmd_part in cmd_parts:
        if isinstance(cmd_part, tuple):
            flat_cmd_parts.extend(cmd_part)
        else:
            flat_cmd_parts.append(cmd_part)
    return flat_cmd_parts


def _format_cmd(
    cmd_parts: CmdParts,
) -> str:
    """
    Return the command as printed, quoted with `shlex.quote` so it can be copied back into a shell.

    A command whose `cmd_parts` hold no tuple is always one line. One that groups its args into tuples opts in to
    wrapping: past `_MAX_CMD_LINE_CHARS`, its first two elements share the first line and each later element gets a
    line of its own, every line but the last ending in ` \\`, so the printed block still runs when pasted.
    """
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    cmd_on_one_line = shlex.join(flat_cmd_parts)
    cmd_has_groups = any(isinstance(_cmd_part, tuple) for _cmd_part in cmd_parts)
    cmd_fits_one_line = len(cmd_on_one_line) <= _MAX_CMD_LINE_CHARS
    if (not cmd_has_groups) or cmd_fits_one_line:
        return cmd_on_one_line
    cmd_units = [
        shlex.join(_flatten_cmd_parts([_cmd_part]))
        for _cmd_part in cmd_parts
    ]
    cmd_lines = [" ".join(cmd_units[:2]), *cmd_units[2:]]
    return f" \\\n{_CMD_CONTINUATION_INDENT}".join(cmd_lines)


@dataclass(frozen=True)
class CommandOutcome:
    """Everything about one finished command; `cmd` is the text exactly as printed."""
    cmd: str
    working_directory: Path | None
    exit_code: int
    stdout: str
    stderr: str

    @property
    def has_succeeded(
        self,
    ) -> bool:
        return self.exit_code == 0


def _write_action(
    *,
    action: _message_styles.Action,
    text: str,
    is_skipped: bool = False,
) -> None:
    """
    Write an action with its symbol and label; an action skipped in dry-run takes the colour of the skipped status,
    and its label puts the skipped label before its own, e.g. `skipped run-cmd`, so it still says what was skipped.

    A skipped action is always shown, since showing it is the point of a dry run; other actions can be hidden. Each
    skipped action is counted, so the end of the run can say how many actions were skipped.
    """
    if is_skipped:
        skipped_style = _message_styles.OutcomeStatus.SKIPPED.value
        message_style = dataclasses.replace(
            action.value,
            colour=skipped_style.colour,
            label=f"{skipped_style.label} {action.value.label}",
        )
    else:
        message_style = action.value
    msg_rendered = message_style.render(
        text=text,
    )
    _manage_output.route_msg(
        msg_rendered,
        is_action=not is_skipped,
    )
    if is_skipped:
        _manage_output.record_skipped_action()


def _write_cmd(
    *,
    action: _message_styles.Action,
    cmd_parts: CmdParts,
    is_skipped: bool = False,
) -> None:
    """Write a command as an action, as `_format_cmd` prints it."""
    _write_action(
        action=action,
        text=_format_cmd(cmd_parts),
        is_skipped=is_skipped,
    )


def run_cmd_and_show_output(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    raise_error: bool = True,
    timeout_seconds: float | None = None,
) -> bool:
    """
    Run a mutating command with its output shown live in the terminal; `True` iff it succeeded or was skipped in dry-run.

    The output is never captured, so a command that leaves a child running, as `xclip` does to hold the clipboard,
    cannot hang the run. A failure raises `CalledProcessError`, and a command still running after `timeout_seconds`
    is killed and raises `TimeoutExpired`; with `raise_error=False` either returns `False` instead.
    """
    if _manage_output.get_active_built_in_params().dry_run:
        _write_cmd(
            action=_message_styles.Action.RUN_CMD,
            cmd_parts=cmd_parts,
            is_skipped=True,
        )
        return True
    _write_cmd(
        action=_message_styles.Action.RUN_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    try:
        result = subprocess.run(
            flat_cmd_parts,
            cwd=working_directory,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        if raise_error:
            raise
        return False
    if raise_error and (result.returncode != 0):
        raise subprocess.CalledProcessError(
            returncode=result.returncode,
            cmd=flat_cmd_parts,
        )
    return result.returncode == 0


def run_cmd_and_discard_output(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    raise_error: bool = True,
    timeout_seconds: float | None = None,
) -> bool:
    """
    Run a mutating command with its stdout and stderr discarded; `True` iff it succeeded or was skipped in dry-run.

    For a command that prints nothing useful and may leave a child running that keeps its output open, e.g. `xclip`,
    whose child holds the clipboard: with the output discarded, the child cannot hold a pipe the tool writes to, so
    `<tool> | tee <log>` still ends. The command is still printed. A failure raises `CalledProcessError`, and a
    command still running after `timeout_seconds` is killed and raises `TimeoutExpired`; with `raise_error=False`
    either returns `False` instead.
    """
    if _manage_output.get_active_built_in_params().dry_run:
        _write_cmd(
            action=_message_styles.Action.RUN_CMD,
            cmd_parts=cmd_parts,
            is_skipped=True,
        )
        return True
    _write_cmd(
        action=_message_styles.Action.RUN_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    try:
        result = subprocess.run(
            flat_cmd_parts,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=working_directory,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        if raise_error:
            raise
        return False
    if raise_error and (result.returncode != 0):
        raise subprocess.CalledProcessError(
            returncode=result.returncode,
            cmd=flat_cmd_parts,
        )
    return result.returncode == 0


def run_cmd_in_background(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
) -> subprocess.Popen[bytes] | None:
    """
    Start a mutating command that runs until `stop_cmd_in_background`, e.g. a recorder, and return its process;
    `None` in dry-run, where it is skipped.

    Its output is discarded, since it would print over whatever the tool shows while the command runs.
    """
    if _manage_output.get_active_built_in_params().dry_run:
        _write_cmd(
            action=_message_styles.Action.RUN_CMD,
            cmd_parts=cmd_parts,
            is_skipped=True,
        )
        return None
    _write_cmd(
        action=_message_styles.Action.RUN_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    return subprocess.Popen(
        flat_cmd_parts,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=working_directory,
    )


def stop_cmd_in_background(
    process: subprocess.Popen[bytes],
) -> int:
    """
    Stop a command started by `run_cmd_in_background` with SIGINT, as Ctrl-C would, and return its exit code.

    SIGINT lets the command finish cleanly, e.g. a recorder completes its file. A command still running after
    `_STOP_TIMEOUT_SECONDS` raises `TimeoutExpired`. Nothing is printed: a signal is not a command, so the tool
    reports how the command ended as an outcome.
    """
    process_is_running = process.poll() is None
    if process_is_running:
        process.send_signal(signal.SIGINT)
    return process.wait(timeout=_STOP_TIMEOUT_SECONDS)


def run_cmd_and_capture_output(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    timeout_seconds: float | None = None,
) -> str:
    """
    Run a mutating command and return its stdout with surrounding whitespace stripped; empty string in dry-run.

    In dry-run the empty string is a placeholder for an unknown value; anything that depends on it should report a
    skipped outcome instead of carrying on with it. A failure raises `CalledProcessError`, and a command still
    running after `timeout_seconds` is killed and raises `TimeoutExpired`.
    """
    if _manage_output.get_active_built_in_params().dry_run:
        _write_cmd(
            action=_message_styles.Action.RUN_CMD,
            cmd_parts=cmd_parts,
            is_skipped=True,
        )
        return ""
    _write_cmd(
        action=_message_styles.Action.RUN_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    result = subprocess.run(
        flat_cmd_parts,
        capture_output=True,
        text=True,
        check=True,
        cwd=working_directory,
        timeout=timeout_seconds,
    )
    return result.stdout.strip()


def _get_fn_call_text(
    *,
    fn: Callable[..., object],
    fn_kwargs: Mapping[str, object],
) -> str:
    """
    Return where `fn` lives and that it is called, e.g. `voice_note.transcribe_audio.join_transcript_lines(...)`;
    `(...)` when it takes arguments, which are not printed, and `()` when it takes none.

    A lambda or a `functools.partial` has no name of its own to point at, so either is rejected.
    """
    fn_is_named_callable = inspect.isfunction(fn) or inspect.ismethod(fn) or inspect.isbuiltin(fn)
    if (not fn_is_named_callable) or (fn.__name__ == "<lambda>"):
        raise ValueError(
            f"`fn` must be a named function or method, so the output can say where it lives; got `{fn!r}`.",
        )
    if len(fn_kwargs) == 0:
        call_marker = "()"
    else:
        call_marker = "(...)"
    return f"{fn.__module__}.{fn.__qualname__}{call_marker}"


def _write_action_items(
    *,
    items: Mapping[str, object],
    is_skipped: bool,
) -> None:
    """Write the items of an action under it; hidden along with the action, unless the action was skipped."""
    for item_name, item_value in items.items():
        msg_rendered = _message_styles.ITEM_STYLE.render(text=f"{item_name} = {item_value}")
        _manage_output.route_msg(
            f"{_ACTION_ITEM_INDENT}{msg_rendered}",
            is_action=not is_skipped,
        )


def _resolve_fn_kwargs(
    fn_kwargs: Mapping[str, object] | None,
) -> Mapping[str, object]:
    if fn_kwargs is None:
        return {}
    else:
        return fn_kwargs


def _write_fn_action(
    *,
    action: _message_styles.Action,
    fn: Callable[..., object],
    fn_kwargs: Mapping[str, object],
    purpose: str,
    items: Mapping[str, object] | None,
    is_skipped: bool,
) -> None:
    """Write a fn as an action, then `purpose` and `items` under it."""
    fn_call_text = _get_fn_call_text(
        fn=fn,
        fn_kwargs=fn_kwargs,
    )
    action_items: dict[str, object] = {"purpose": purpose}
    if items is not None:
        action_items.update(items)
    _write_action(
        action=action,
        text=fn_call_text,
        is_skipped=is_skipped,
    )
    _write_action_items(
        items=action_items,
        is_skipped=is_skipped,
    )


def run_fn(
    *,
    fn: Callable[..., None],
    purpose: str,
    fn_kwargs: Mapping[str, object] | None = None,
    items: Mapping[str, object] | None = None,
) -> None:
    """
    Make a change with the tool's own Python where no command can do it, e.g. writing content the tool produced;
    skipped and counted in dry-run like a mutating command.

    Shown as a `run-fn` action naming the function and its module, so the user knows which code ran and where to
    find it, then `purpose`, then `items`, e.g. the file it writes. `fn` is called with `fn_kwargs`. An exception
    raised by `fn` is passed on unchanged.
    """
    resolved_fn_kwargs = _resolve_fn_kwargs(fn_kwargs)
    is_skipped = _manage_output.get_active_built_in_params().dry_run
    _write_fn_action(
        action=_message_styles.Action.RUN_FN,
        fn=fn,
        fn_kwargs=resolved_fn_kwargs,
        purpose=purpose,
        items=items,
        is_skipped=is_skipped,
    )
    if is_skipped:
        return
    fn(**resolved_fn_kwargs)


def query_fn(
    *,
    fn: Callable[..., FnReturn],
    purpose: str,
    fn_kwargs: Mapping[str, object] | None = None,
    items: Mapping[str, object] | None = None,
) -> FnReturn:
    """
    Read from outside the tool with its own Python where a command could only hand back text for the tool to parse,
    or would put a secret on screen, e.g. a request to a web service; return what `fn` returns; runs even in dry-run,
    since it changes nothing.

    Shown as a `query-fn` action naming the function and its module, then `purpose`, then `items`, as `run_fn` is.
    Reading the tool's own files or measuring its own data is a plain step, not a query. `fn` is called with
    `fn_kwargs`, which are not printed. huginn cannot safely stop Python running in its own process, so a `fn` that
    waits on something outside the tool bounds that wait itself, e.g. with the `timeout` of `requests`. An exception
    raised by `fn` is passed on unchanged.
    """
    resolved_fn_kwargs = _resolve_fn_kwargs(fn_kwargs)
    _write_fn_action(
        action=_message_styles.Action.QUERY_FN,
        fn=fn,
        fn_kwargs=resolved_fn_kwargs,
        purpose=purpose,
        items=items,
        is_skipped=False,
    )
    return fn(**resolved_fn_kwargs)


def query_cmd_and_show_output(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    raise_error: bool = True,
    timeout_seconds: float | None = None,
) -> bool:
    """
    Run a read-only command with its output shown live in the terminal, e.g. a log or a diff for the user to read;
    runs even in dry-run, since it changes nothing. `True` iff it succeeded.

    A failure raises `CalledProcessError`, and a command still running after `timeout_seconds` is killed and raises
    `TimeoutExpired`; with `raise_error=False` either returns `False` instead.
    """
    _write_cmd(
        action=_message_styles.Action.QUERY_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    try:
        result = subprocess.run(
            flat_cmd_parts,
            cwd=working_directory,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        if raise_error:
            raise
        return False
    if raise_error and (result.returncode != 0):
        raise subprocess.CalledProcessError(
            returncode=result.returncode,
            cmd=flat_cmd_parts,
        )
    return result.returncode == 0


def query_cmd_and_capture_output(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    raise_error: bool = True,
    timeout_seconds: float | None = None,
) -> str:
    """
    Run a read-only command and return its stdout with surrounding whitespace stripped; runs even in dry-run.

    A non-zero exit raises `CalledProcessError`, and a command still running after `timeout_seconds` is killed and
    raises `TimeoutExpired`; with `raise_error=False` either returns an empty string instead.
    """
    _write_cmd(
        action=_message_styles.Action.QUERY_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    try:
        result = subprocess.run(
            flat_cmd_parts,
            capture_output=True,
            text=True,
            cwd=working_directory,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        if raise_error:
            raise
        return ""
    if raise_error and (result.returncode != 0):
        raise subprocess.CalledProcessError(
            returncode=result.returncode,
            cmd=flat_cmd_parts,
            output=result.stdout,
            stderr=result.stderr,
        )
    return result.stdout.strip()


def query_cmd_and_capture_outcome(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    timeout_seconds: float | None = None,
) -> CommandOutcome:
    """
    Run a read-only command and return its stdout, stderr, and exit code unstripped as a `CommandOutcome`; never raises.

    A program that is not installed is reported as exit status 127, the shell code for command not found. A command
    still running after `timeout_seconds` is killed and reported as exit status 124, the code `timeout` uses.
    """
    _write_cmd(
        action=_message_styles.Action.QUERY_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    try:
        result = subprocess.run(
            flat_cmd_parts,
            capture_output=True,
            text=True,
            cwd=working_directory,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return CommandOutcome(
            cmd=shlex.join(flat_cmd_parts),
            working_directory=working_directory,
            exit_code=_TIMED_OUT_EXIT_CODE,
            stdout="",
            stderr=f"timed out after {timeout_seconds} s.",
        )
    except FileNotFoundError:
        return CommandOutcome(
            cmd=shlex.join(flat_cmd_parts),
            working_directory=working_directory,
            exit_code=_CMD_NOT_FOUND_EXIT_CODE,
            stdout="",
            stderr=f"command not found: `{flat_cmd_parts[0]}`.",
        )
    return CommandOutcome(
        cmd=shlex.join(flat_cmd_parts),
        working_directory=working_directory,
        exit_code=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def query_cmd_and_discard_output(
    *,
    cmd_parts: CmdParts,
    working_directory: Path | None = None,
    timeout_seconds: float | None = None,
) -> int:
    """
    Run a read-only command and return its exit code, for yes/no checks; the command is shown, and its output is discarded.

    A command still running after `timeout_seconds` is killed and returns 124, the code `timeout` uses.
    """
    _write_cmd(
        action=_message_styles.Action.QUERY_CMD,
        cmd_parts=cmd_parts,
    )
    flat_cmd_parts = _flatten_cmd_parts(cmd_parts)
    try:
        result = subprocess.run(
            flat_cmd_parts,
            capture_output=True,
            cwd=working_directory,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return _TIMED_OUT_EXIT_CODE
    return result.returncode


## } MODULE
