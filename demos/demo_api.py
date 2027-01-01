## { SCRIPT
"""
Every output function and message type once, in the order of the style legend: a one-screen reference for the
api, and a place to judge the visuals side by side.

Run it with `uv run demo_api.py`; it asks one question, so pipe an answer in to skip it, e.g.
`echo y | uv run demo_api.py`. Nothing is logged, and the one folder it makes, `/tmp/huginn_demo_api`, is
removed again at the end.
"""

##
## === DEPENDENCIES
##

## stdlib
import shutil
import time

from pathlib import Path

## local
from huginn import (
    _manage_output,
    cmd_args,
    manage_log,
    manage_shell,
)

##
## === PROGRAM MAIN
##


def main() -> None:
    demo_dir = "/tmp/huginn_demo_api"
    manage_log.set_log_file_path(log_file_path=None)
    manage_log.log_task("start of a task")
    manage_log.log_note("note about the work")
    manage_log.ask("question for the user?", input_value_type=cmd_args.InputValueTypes.YES_OR_NO)
    manage_log.log_task(
        "actions: a query reads and runs even in a dry run; a run makes a change, by a command or a function",
        prepend_empty_line=True,
    )
    manage_shell.query_cmd_and_discard_output(cmd_parts=["test", "-d", demo_dir])
    kernel_name = manage_shell.query_cmd_and_capture_output(cmd_parts=["uname", "-s"])
    disk_usage = manage_shell.query_fn(
        fn=shutil.disk_usage,
        fn_kwargs={"path": "/tmp"},
        purpose="read how much space is free for the demo folder",
    )
    manage_shell.run_cmd_and_show_output(cmd_parts=["mkdir", "-p", demo_dir])
    notes_path = Path(demo_dir) / "notes.md"
    manage_shell.run_fn(
        fn=notes_path.touch,
        purpose="create an empty notes file",
        items={"output": notes_path},
    )
    ## a tool gets dry-run from `--dry-run`; this demo turns it on directly to show a skipped change
    _manage_output.set_built_in_params(_manage_output.BuiltInParams(dry_run=True))
    manage_shell.run_cmd_and_show_output(cmd_parts=["rm", "-r", demo_dir])
    _manage_output.set_built_in_params(_manage_output.BuiltInParams(dry_run=False))
    manage_shell.run_cmd_and_show_output(cmd_parts=["rm", "-r", demo_dir])
    manage_log.log_task("outcomes: one per status, then items and a return", prepend_empty_line=True)
    for outcome_status in manage_log.OutcomeStatus:
        manage_log.log_outcome(outcome_status.value.description, status=outcome_status)
    manage_log.log_outcome(
        "outcome with items",
        status=manage_log.OutcomeStatus.SUCCESS,
        items={
            "kernel": kernel_name,
            "free bytes": disk_usage.free,
            "path": demo_dir,
        },
    )
    manage_log.log_note(
        "note with items",
        items={
            "resolution": 64,
            "solver": "hll",
        },
    )
    with manage_log.show_progress(
        "progress of a long task",
        total=20,
        unit="steps",
    ) as progress_bar:
        for step_index in range(20):
            time.sleep(0.1)
            progress_bar.update(step_index + 1, detail="with extra text")
    manage_log.log_return("what the tool returns, plain on stdout")


##
## === ENTRY POINT
##

if __name__ == "__main__":
    main()

## } SCRIPT
