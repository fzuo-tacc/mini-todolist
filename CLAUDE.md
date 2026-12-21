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

The app is a small package under `src/mini_todolist/` with no runtime dependencies, split into three layers. Dependencies only point downward: `cli` → `storage` → `models`. The `mini-todolist` script entry point is `mini_todolist.cli:main`.

- **`models.py`** (pure, no I/O): `PRIORITIES`, `PRIORITY_RANK`, `STATUSES`, `FIELDS`, `TodoError`, the `Todo` dataclass, and the helpers `find_todo`, `next_id` and `sort_todos`. Put business rules here.
- **`storage.py`**: `DEFAULT_PATH` and everything that touches the CSV: `load_todos`, `read_todos`, `check_header`, `parse_row`, `save_todos`. To change the storage format or backend, change only this module.
- **`cli.py`**: the argparse commands, `format_table`, `build_parser` and `main`. No file or CSV logic belongs here.
- **`__init__.py`**: only re-exports the public names (`Todo`, `TodoError`, `load_todos`, `save_todos`, `main`, ...) via `__all__`, so `from mini_todolist import ...` and `mini_todolist.main()` work. Add a name there when you add a public one.

- **Storage** (`storage.py`): todos live in a CSV (`id, description, priority, status`) at `DEFAULT_PATH` (`~/.mini-todolist.csv`), overridable with the global `--path` flag (which goes *before* the subcommand). There is no in-memory state: every command does `load_todos` → mutate → `save_todos`, which rewrites the whole file. A missing file means an empty list.
  - **Encoding:** the CSV is always UTF-8, never the platform default (cp1252 on Windows). It is read as `utf-8-sig`, so a BOM from Excel is ignored, and written as plain UTF-8. Always pass an explicit `encoding=` when opening it.
  - **Atomic saves:** `save_todos` writes a temp file (`.<name>.*.tmp`) in the same directory and renames it over the target with `Path.replace`, so an interrupted save leaves the old file intact and no temp file behind. Don't go back to writing the target in place.
  - **Validation:** `load_todos` → `read_todos` → `check_header` + `parse_row`. The header must have exactly the `FIELDS` columns, each once. Unknown columns are rejected because saving would silently delete them. Ids must be unique.
  - **Output:** `main()` sets `errors="backslashreplace"` on stdout/stderr, so characters that piped or redirected output can't encode print as `\uXXXX` instead of crashing.
- **Commands** (`cli.py`): `build_parser()` defines argparse subparsers (`add`, `list`, `priority`, `done`, `reopen`); each binds its handler via `set_defaults(func=cmd_*)`. Handlers take the parsed `Namespace`, print their own output, and return nothing. `done` and `reopen` share `set_status`.
- **Errors:** `TodoError` is defined in `models.py`; handlers raise `TodoError` for user-facing failures (unknown id, a malformed or non-UTF-8 CSV, or an `OSError` while reading or writing, which `load_todos`/`save_todos` convert to `<path>: cannot read/write file: <reason>`); `main()` catches it, prints `error: ...` to stderr, and returns exit code 1. `main(argv)` accepts an explicit argv list, so tests can call it directly without a subprocess.
- **Ordering/IDs** (`models.py`): `sort_todos` orders by `PRIORITY_RANK` (high → medium → low), then id, and `list` uses it. `next_id` returns `max(existing) + 1`, so ids are never reused unless the highest-id todo is removed (there is no delete command).

## Code & CLI Conventions

- **Type Annotations:** Required on all function signatures. Use modern built-in generics (`list[...]`, `dict[...]`, `X | None`) rather than legacy `typing` imports.
- **Standard Library First:** Prefer `pathlib.Path` over `os.path`, and `subprocess.run(..., check=True)` over `os.system`. Use third-party packages only when necessary.
- **Testing:**
  - Tests mirror the layers: `tests/test_models.py` (pure helpers), `tests/test_storage.py` (`load_todos`/`save_todos` called directly: missing/empty files, malformed CSV, encoding, atomic saves, file-system errors) and `tests/test_cli.py` (commands grouped by `add`, `list`, `priority`, `done`, `reopen`, then missing-CSV, storage errors surfaced through `main`, and subprocess end-to-end). Add new tests to the file for the layer you changed. `tests/conftest.py` holds the shared `csv_path` fixture and the `HEADER` constant (`from conftest import HEADER`).
  - CLI tests call `main(["--path", str(csv_path), ...])` through the `run()` helper and check output with `capsys` (stdout for success messages, stderr for `error: ...`) and the return code (0 ok, 1 `TodoError`). argparse errors such as an invalid priority raise `SystemExit(2)`, so catch them with `pytest.raises(SystemExit)`.
  - Use the `csv_path` fixture (`tmp_path / "todos.csv"`) so tests never write to the real `~/.mini-todolist.csv`. Check stored state with `load_todos` or by reading the CSV, not just printed output.
  - The `cli()` helper in `test_cli.py` runs the real entry point in a subprocess via `sys.executable -c "...mini_todolist.main()"`. Keep those tests few; they are slower.
  - Malformed CSVs are reported as `TodoError` by `load_todos`, which checks the header and then each row through `parse_row`. Storage tests assert the exception message (`<path>: <problem>`) directly; through the CLI every command prints `error: <path>: <problem>` and exits 1 without rewriting the file. Header problems read `malformed header, missing/unexpected/duplicate column(s): ...`. Row problems read `line N: invalid id/priority/status '...'`, `line N: too few/too many fields`, `line N: duplicate id X (also on line M)` or `line N: invalid CSV: ...`. A non-UTF-8 file gives `not valid UTF-8 text`. To add a new kind of malformed input, add a `pytest.param` case to `test_malformed_csv_raises_todo_error` in `test_storage.py`. A zero-byte or header-only file counts as empty.
  - A missing CSV is an empty list: `list` and the id commands never create the file, and `add` creates it along with any missing parent directories.
  - Write non-ASCII test files with `write_text(..., encoding="utf-8")` or `write_bytes`. The default encoding on Windows is cp1252. To test interrupted saves, monkeypatch `csv.DictWriter.writerow` to raise, then check the original bytes survive and no `.tmp` file is left.
  - The suite currently covers 100% of `mini_todolist` (`--cov-report=term-missing` prints any gaps). Keep it that way.
  - Always run `uv run pytest` and verify all tests pass before considering a task complete.
