# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Project Guidelines

## Tech Stack & Tooling

- **Python:** 3.14+
- **Package & Environment Management:** `uv` only. Never use `pip`, `poetry`, or raw `python` commands.
- **Testing:** `pytest` (configured in `pyproject.toml` to run verbose with `--cov=mini_todolist`)
- **Linting/Formatting:** `ruff` (rules `E, F, I, B, UP`; `E501` ignored). A `PostToolUse` hook in `.claude/settings.json` runs `ruff check --fix` and `ruff format` after every Edit/Write, so don't hand-format.
- **Project Layout:** `src/` layout with package entry points defined under `[project.scripts]` in `pyproject.toml`. Build backend is `uv_build`.

## Common Commands

- Install/sync environment: `uv sync`
- Add runtime dependency: `uv add <package>`
- Add dev dependency: `uv add --dev <package>`
- Run CLI locally: `uv run mini-todolist <command>` (use `--path ./todos.csv` to avoid touching `~/.mini-todolist.csv`)
- Run test suite: `uv run pytest`
- Run single test: `uv run pytest tests/test_file.py -k "test_name"`
- Lint / format: `uv run ruff check` / `uv run ruff format`

## Architecture

The whole app is a single module, `src/mini_todolist/__init__.py`, with no runtime dependencies. The `mini-todolist` script entry point is `mini_todolist:main`.

- **Storage:** todos live in a CSV (`id, description, priority, status`) at `DEFAULT_PATH` (`~/.mini-todolist.csv`), overridable with the global `--path` flag (which goes *before* the subcommand). There is no in-memory state: every command does `load_todos` → mutate → `save_todos`, which rewrites the whole file. A missing file means an empty list.
- **Commands:** `build_parser()` defines argparse subparsers (`add`, `list`, `priority`, `done`, `reopen`); each binds its handler via `set_defaults(func=cmd_*)`. Handlers take the parsed `Namespace`, print their own output, and return nothing. `done` and `reopen` share `set_status`.
- **Errors:** handlers raise `TodoError` for user-facing failures (e.g. unknown id, or a malformed CSV detected in `load_todos`); `main()` catches it, prints `error: ...` to stderr, and returns exit code 1. `main(argv)` accepts an explicit argv list, so tests can call it directly without a subprocess.
- **Ordering/IDs:** `list` sorts by `PRIORITY_RANK` (high → medium → low), then id. New ids are `max(existing) + 1`, so ids are never reused unless the highest-id todo is removed (there is no delete command).

## Code & CLI Conventions

- **Type Annotations:** Required on all function signatures. Use modern built-in generics (`list[...]`, `dict[...]`, `X | None`) rather than legacy `typing` imports.
- **Standard Library First:** Prefer `pathlib.Path` over `os.path`, and `subprocess.run(..., check=True)` over `os.system`. Use third-party packages only when necessary.
- **Testing:**
  - All tests live in `tests/test_cli.py`, grouped by command (`add`, `list`, `priority`, `done`, `reopen`), then missing-CSV, malformed-CSV, and subprocess end-to-end sections. Add new tests to the matching section.
  - Most tests call `main(["--path", str(csv_path), ...])` through the `run()` helper and check output with `capsys` (stdout for success messages, stderr for `error: ...`) and the return code (0 ok, 1 `TodoError`). argparse errors such as an invalid priority raise `SystemExit(2)`, so catch them with `pytest.raises(SystemExit)`.
  - Use the `csv_path` fixture (`tmp_path / "todos.csv"`) so tests never write to the real `~/.mini-todolist.csv`. Check stored state with `load_todos` or by reading the CSV, not just printed output.
  - The `cli()` helper runs the real entry point in a subprocess via `sys.executable -c "...mini_todolist.main()"`. Keep those tests few; they are slower.
  - Malformed CSVs are reported as `TodoError` by `load_todos`, which checks the header and then each row through `parse_row`. Every command then prints `error: <path>: <problem>` and exits 1 without rewriting the file. Header problems read `malformed header, missing column(s): ...`, and row problems read `line N: invalid id/priority/status '...'` or `line N: too few/too many fields`. To add a new kind of malformed input, add a `pytest.param` case to `test_malformed_csv_reports_error`. A zero-byte or header-only file counts as empty.
  - A missing CSV is an empty list: `list` and the id commands never create the file, and `add` creates it along with any missing parent directories.
  - The suite currently covers 100% of `mini_todolist` (`--cov-report=term-missing` prints any gaps). Keep it that way.
  - Always run `uv run pytest` and verify all tests pass before considering a task complete.
