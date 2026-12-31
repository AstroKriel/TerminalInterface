# TerminalInterface (`huginn`; Odin's raven)

`huginn` is a Python library for building command line tools that show their work. Every step a tool takes and every shell command it runs is printed before it happens and written to a log file, so nothing happens silently or out of sight.

> **Note:** run a tool with `--hide-actions` to show only its steps and their outcomes; the log file still records everything.

The aim of this package is to provide a simple, standardised way to do work in the terminal, with maximum transparency along the way. Every `huginn` tool reports its steps and runs its commands in the same way, so a workflow built with it can be trusted, understood, and even used to teach.

## Getting set up

```bash
git clone git@github.com:AstroKriel/TerminalInterface.git
cd TerminalInterface
uv sync
```

## Quick start

```python
from huginn import manage_log, manage_shell

manage_log.log_task("listing the files here")
manage_shell.run_cmd_and_show_output(cmd_parts=["ls", "-A", "-p"])
manage_log.log_outcome("listed the files", status=manage_log.OutcomeStatus.SUCCESS)
```

```text
● listing the files here
→ run-cmd: ls -A -p
.config.toml
data/
notes.txt
↪ success: listed the files
```

To turn functions like this into a command line tool, describe them with `manage_cli.CommandLineTool` and hand it to `manage_cli.run_cli`.

### Completing with Tab

Every `huginn` tool can complete its commands and arguments when Tab is pressed, through [argcomplete](https://github.com/kislyuk/argcomplete), which is installed with `huginn`. The shell has to be told about each tool once, with this line in `~/.zshrc`, after `compinit`, or in `~/.bashrc`:

```bash
eval "$("$(dirname "$(readlink -f "$(command -v <tool>)")")/register-python-argcomplete" <tool>)"
```

## Built with huginn

A whole workflow can be built around `huginn`. [GitHelpers](https://github.com/AstroKriel/GitHelpers) does this for everyday git work, turning each git chore into one command. Here is the output `huginn` produces for its `push` command:

```text
$ git_helpers push
→ query-cmd: git rev-parse --show-toplevel --absolute-git-dir
● checking whether HEAD is attached to a branch
→ query-cmd: git symbolic-ref -q HEAD
↪ success: on branch 'main'
● reading the upstream
→ query-cmd: git for-each-ref '--format=%(upstream:remotename)%00%(upstream:remoteref)' refs/heads/main
↪ success: upstream is 'origin/main', which matches this branch
● pushing to 'origin/main'
→ run-cmd: git push
To github.com:<user>/<repo>.git
   <old-hash>..<new-hash>  main -> main
↪ success: pushed to 'origin/main'
```

Its help menu, shortened here, lists the commands in groups and ends with the flags and style legend that every `huginn` tool gets:

```text
$ git_helpers -h
git_helpers: git workflow helpers

usage: git_helpers [--dry-run] [--hide-actions] <command> [args]
command args: git_helpers <command> --help

Editing the last commit
    amend-last-commit           fold staged changes into the last commit; optionally update the message too
    rename-last-commit          update the message of the last commit without changing its content (rewrites history)

Syncing with the remote
    push                        push the current branch; sets the upstream automatically if it's a new branch
    sync-branch                 bring the current branch up to date with its upstream (or an explicit remote branch)

...

Built-in flags
    --dry-run                   show each change without running it
    --hide-actions              leave actions off the terminal; the log still records them

Style legend
    Task     ●                  a stage of the program is starting
    Note     ○                  a remark about the current task
    Prompt   ?                  a request for user input
    Action   → run-cmd:         a cmd that changes the system; skipped in a dry run
             → run-fn:          the tool's own Python changes the system; not a cmd; skipped in a dry run
             → query-cmd:       a cmd that only reads the system; the tool uses what it finds
    Outcome  ↪ success:         a task or action completed successfully
             ↪ warning:         a task or action completed, but something needs attention
             ↪ skipped:         a task or action was not run; either declined or nothing to do
             ↪ failure:         a task or action failed, but the program continues
             ↪ error:           a task or action failed, and the program stops
    Item     ·                  a detail giving context to a note or outcome
    Return                      what the tool returns via stdout
```

## Demos

[`demos/`](demos/) has two runnable examples. `demo_tool.py` is a small command line tool that keeps dated backups of a notes file in `/tmp/huginn_demo/`, so every cmd can be tried with `--dry-run` and `--hide-actions`. `demo_api.py` calls every output function once, so it shows every message type on one screen.

## License

This project is licensed under the MIT License; see the [LICENSE](./LICENSE) file for details.
