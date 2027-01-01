## { MODULE

##
## === DEPENDENCIES
##

## stdlib
import math
import time

from types import TracebackType
from typing import Self

## third-party
from rich import progress as rich_progress

## personal
from heimdall import validate_types

## local
from huginn import _manage_output, _message_styles

##
## === GLOBAL PARAMS
##

_BAR_WIDTH = 20
_NUM_REFRESHES_PER_SECOND = 4
## outside a terminal a line cannot be redrawn, so a new one is printed this often
_PLAIN_LINE_INTERVAL_SECONDS = 30.0

##
## === PROGRESS BAR
##


class ProgressBar:
    """
    One line that shows how far along a task is, and about how much real time is left; use it in a `with` block.

    In a terminal the line redraws itself. Elsewhere, e.g. in a job, it is printed as a note every
    `_PLAIN_LINE_INTERVAL_SECONDS`. Either way, the log file only gets the last state, with the time that it took. It is drawn
    in the style of a note, and other messages printed meanwhile appear above it.
    """

    def __init__(
        self,
        text: str,
        *,
        total: float,
        unit: str,
    ) -> None:
        validate_types.ensure_finite_scalar(
            param=total,
            param_name="total",
            require_positive=True,
            allow_zero=False,
        )
        self._text: str = text
        self._total: float = total
        self._unit: str = unit
        self._completed: float = 0.0
        self._detail: str = ""
        self._start_time: float = 0.0
        self._last_line_time: float = 0.0
        colour = str(_message_styles.NOTE_STYLE.colour)
        self._display: rich_progress.Progress = rich_progress.Progress(
            rich_progress.TextColumn(
                f"{_message_styles.NOTE_STYLE.symbol} {{task.description}}",
                style=colour,
                markup=False,
            ),
            rich_progress.BarColumn(
                bar_width=_BAR_WIDTH,
                complete_style=colour,
                finished_style=colour,
            ),
            rich_progress.TextColumn(
                "{task.percentage:>3.0f}%  {task.fields[state]},",
                style=colour,
                markup=False,
            ),
            rich_progress.TimeRemainingColumn(elapsed_when_finished=True),
            rich_progress.TextColumn(
                "{task.fields[time_label]}{task.fields[detail]}",
                style=colour,
                markup=False,
            ),
            console=_manage_output.get_narration_console(),
            refresh_per_second=_NUM_REFRESHES_PER_SECOND,
            redirect_stdout=False,  # a return must stay on stdout
            disable=not _manage_output.check_narration_is_in_terminal(),
        )
        self._task_id: rich_progress.TaskID = self._display.add_task(
            text,
            total=total,
            state=self._describe_state(),
            time_label="left",
            detail="",
        )

    def __enter__(
        self,
    ) -> Self:
        self._start_time = time.monotonic()
        self._last_line_time = self._start_time
        self._display.start()
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        exception_traceback: TracebackType | None,
    ) -> None:
        self._display.stop()
        last_line = f"{self._describe_line()}, in {time.monotonic() - self._start_time:.0f} s"
        msg_rendered = _message_styles.NOTE_STYLE.render(text=last_line)
        if self._display.disable:
            _manage_output.route_msg(msg_rendered)
        else:
            ## the terminal still shows the bar
            _manage_output.append_to_log_file(msg_rendered)

    def _describe_state(
        self,
    ) -> str:
        ## rounded down, so that it only says that everything is done once it is
        return f"{math.floor(self._completed)} of {self._total:g} {self._unit}"

    def _describe_line(
        self,
    ) -> str:
        return f"{self._text}: {self._describe_state()}{self._detail}"

    def update(
        self,
        completed: float,
        *,
        detail: str | None = None,
    ) -> None:
        """Say how much of the total is done, and replace the extra text at the end of the line if `detail` is given."""
        self._completed = completed
        if detail is not None:
            self._detail = f", {detail}"
        if completed >= self._total:
            time_label = "taken"
        else:
            time_label = "left"
        self._display.update(
            self._task_id,
            completed=completed,
            state=self._describe_state(),
            time_label=time_label,
            detail=self._detail,
        )
        current_time = time.monotonic()
        line_is_due = current_time - self._last_line_time >= _PLAIN_LINE_INTERVAL_SECONDS
        if self._display.disable and line_is_due and completed < self._total:
            self._last_line_time = current_time
            _manage_output.print_narration(_message_styles.NOTE_STYLE.render(text=self._describe_line()))


## } MODULE
