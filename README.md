# TerminalInterface (`huginn`; a raven of Odin)

Shared building blocks for command line tools, as the `huginn` package. A tool supplies the text and picks what kind of message it is; huginn handles the styling.

It does three jobs:

1. Output: every message goes through one function per message type, e.g. `manage_log.log_task`, and each type has its own symbol and colour.
2. Running commands: every shell command is shown in full before it runs; a command that changes the system is skipped in a dry run.
3. Building the interface: a tool describes its cmds once and gets argument parsing, grouped help, and the built-in flags `--dry-run` and `--hide-actions`.

## Quick start

```python
from huginn import cmd_args, manage_cli, manage_log, manage_shell


def pull(
    *,
    rebase: bool,
) -> None:
    manage_log.log_task("updating the working tree")
    cmd_parts = ["git", "pull"]
    if rebase:
        cmd_parts.append("--rebase")
    manage_shell.run_cmd_and_show_output(cmd_parts=cmd_parts)
    manage_log.log_outcome("up to date", status=manage_log.OutcomeStatus.SUCCESS)


COMMAND_LINE_TOOL = manage_cli.CommandLineTool(
    name="example_tool",
    description="an example tool",
    cmd_groups=[
        manage_cli.CommandGroup(
            title="Syncing",
            cmds=[
                manage_cli.Command(
                    name="pull",
                    description="update the working tree from its remote",
                    fn=pull,
                    args=[
                        cmd_args.FlagArgument(
                            long_arg_name="rebase",
                            description="rebase instead of merging",
                        ),
                    ],
                ),
            ],
        ),
    ],
)


def main() -> None:
    log_file_path = manage_log.get_home_log_file_path(tool_name="example_tool")
    manage_log.set_log_file_path(log_file_path=log_file_path)
    manage_cli.run_cli(command_line_tool=COMMAND_LINE_TOOL)
```

```text
$ example_tool --dry-run pull --rebase
● updating the working tree
→ skipped run-cmd: git pull --rebase
↪ success: up to date
```

Every tool sets its log file path before `run_cli`: a path to log there, or `None` to log nothing; `run_cli` stops a tool that has not. A script may set one too. Until a path is set, messages go to the terminal only, so a library that logs through huginn needs no setup from the script that calls it. `get_home_log_file_path` gives `~/.huginn_logs/<tool name>.log`.

A script that writes outputs calls `set_script_log_file_path(output_dir=...)` in its `main` instead, and never names its log: each run gets its own file at `<output dir>/logs/<script id>/<YYYY-MM-DD_HH-MM-SS>_<pid>.log`, so no two scripts and no two runs share a file. The script id says where the script lives: the module path for an installed cmd or a module run with `-m`, e.g. `ww_package._scripts.plot_slices`, and the project name then the dotted file path for a file run as a script, e.g. `my_project.scripts.plot_slices`. A renamed script starts a new folder. Each run starts with the invoked cmd, the script id, the script file, and the working dir.

Setting the log file path also installs a hook for exceptions that nothing catches: each one is reported as `↪ error: <message>`, then its traceback, and the log file gets both. Library code reports a failure with `report_failure(text, raise_error=..., exception_type=...)`, which raises when `raise_error` is `True` and otherwise reports `↪ failure: <text>` and lets the run carry on.

Every runner that waits for its command takes `timeout_seconds`, with no limit by default. A command still running past it is killed, and the timeout is a failure like any other: it raises `subprocess.TimeoutExpired`, or with `raise_error=False` returns the failure value of the runner. Catch `subprocess.SubprocessError` to handle a failed and a timed-out command together.

Everything huginn shows also goes to the log file, including actions left off the terminal by `--hide-actions`: message text, each command in full, and the purpose and items of a `run-fn` or `query-fn` action. The arguments of the function are never shown. A secret, e.g. an API token, therefore never goes in message text, `cmd_parts`, or `items`: pass it to the function as an argument, or give a command the path of a file that holds it.

`example_tool --help` lists the cmds, the built-in flags, and a style legend for reading the output.

## Demos

[`demos/`](demos/) has two runnable examples: `demo_tool.py` is a small command line tool that keeps dated backups of a notes file in `/tmp/huginn_demo/`, so every cmd can be tried with `--dry-run` and `--hide-actions`; `demo_api.py` calls every output function once, so it shows every message type on one screen. Each one says how to run it at the top.

## License

This project is licensed under the MIT License; see the [LICENSE](./LICENSE) file for details.
