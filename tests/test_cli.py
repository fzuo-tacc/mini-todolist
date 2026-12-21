"""Tests for the mini-todolist commands.

Most tests call `main(argv)` directly and read output with `capsys`; a couple
run the CLI in a subprocess to check the real entry point end to end. Every
test passes `--path` pointing into `tmp_path` so the real
`~/.mini-todolist.csv` is never touched.
"""

import csv
import subprocess
import sys
from pathlib import Path

import pytest

from mini_todolist import Todo, TodoError, load_todos, main, save_todos

HEADER = "id,description,priority,status\n"


@pytest.fixture
def csv_path(tmp_path: Path) -> Path:
    return tmp_path / "todos.csv"


def run(csv_path: Path, *args: str) -> int:
    return main(["--path", str(csv_path), *args])


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


# --- add --------------------------------------------------------------------


def test_add_creates_todo_with_default_priority(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(csv_path, "add", "Write slides") == 0

    assert capsys.readouterr().out == "Added #1: Write slides (low)\n"
    assert read_rows(csv_path) == [
        {"id": "1", "description": "Write slides", "priority": "low", "status": "open"}
    ]


def test_add_with_priority_and_increments_id(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "First")
    assert run(csv_path, "add", "Second", "--priority", "high") == 0

    assert capsys.readouterr().out.splitlines()[-1] == "Added #2: Second (high)"
    assert [t.id for t in load_todos(csv_path)] == [1, 2]
    assert load_todos(csv_path)[1].priority == "high"


def test_add_uses_max_id_plus_one(csv_path: Path) -> None:
    save_todos(csv_path, [Todo(5, "five", "low"), Todo(2, "two", "low")])

    run(csv_path, "add", "next")

    assert load_todos(csv_path)[-1].id == 6


def test_add_preserves_commas_and_quotes_in_description(csv_path: Path) -> None:
    description = 'Buy eggs, milk, and "good" bread'

    run(csv_path, "add", description)

    assert load_todos(csv_path)[0].description == description


def test_add_rejects_invalid_priority(csv_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        run(csv_path, "add", "x", "--priority", "urgent")

    assert exc.value.code == 2
    assert not csv_path.exists()


# --- list -------------------------------------------------------------------


def test_list_sorts_by_priority_then_id(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "low one")
    run(csv_path, "add", "high one", "-p", "high")
    run(csv_path, "add", "medium one", "-p", "medium")
    run(csv_path, "add", "another high", "-p", "high")
    capsys.readouterr()

    assert run(csv_path, "list") == 0

    assert capsys.readouterr().out == (
        "ID  Status  Priority  Description\n"
        "--  ------  --------  ------------\n"
        " 2  open    high      high one\n"
        " 4  open    high      another high\n"
        " 3  open    medium    medium one\n"
        " 1  open    low       low one\n"
    )


def test_list_shows_done_status(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "task")
    run(csv_path, "done", "1")
    capsys.readouterr()

    run(csv_path, "list")

    assert capsys.readouterr().out.splitlines()[-1] == " 1  done    low       task"


def test_list_empty_file_with_header_only(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path.write_text(HEADER)

    assert run(csv_path, "list") == 0

    assert capsys.readouterr().out == "No todos.\n"


# --- priority ---------------------------------------------------------------


def test_priority_changes_priority(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "task")
    capsys.readouterr()

    assert run(csv_path, "priority", "1", "high") == 0

    assert capsys.readouterr().out == "Set #1 priority to high\n"
    assert load_todos(csv_path)[0].priority == "high"


def test_priority_unknown_id_errors(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "task")
    capsys.readouterr()

    assert run(csv_path, "priority", "99", "high") == 1

    assert capsys.readouterr().err == "error: No todo with id 99\n"
    assert load_todos(csv_path)[0].priority == "low"


# --- done -------------------------------------------------------------------


def test_done_marks_todo_done(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "task")
    run(csv_path, "add", "other")
    capsys.readouterr()

    assert run(csv_path, "done", "1") == 0

    assert capsys.readouterr().out == "Marked #1 as done\n"
    assert [t.status for t in load_todos(csv_path)] == ["done", "open"]


def test_done_unknown_id_errors(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "task")
    capsys.readouterr()

    assert run(csv_path, "done", "2") == 1

    assert capsys.readouterr().err == "error: No todo with id 2\n"


# --- reopen -----------------------------------------------------------------


def test_reopen_marks_todo_open(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(csv_path, "add", "task")
    run(csv_path, "done", "1")
    capsys.readouterr()

    assert run(csv_path, "reopen", "1") == 0

    assert capsys.readouterr().out == "Reopened #1\n"
    assert load_todos(csv_path)[0].status == "open"


def test_reopen_unknown_id_errors(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(csv_path, "reopen", "1") == 1

    assert capsys.readouterr().err == "error: No todo with id 1\n"


# --- CSV does not exist yet -------------------------------------------------


def test_missing_csv_list_says_no_todos_and_creates_nothing(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(csv_path, "list") == 0

    assert capsys.readouterr().out == "No todos.\n"
    assert not csv_path.exists()


def test_missing_csv_add_creates_file_and_parent_dirs(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "todos.csv"

    assert run(path, "add", "first") == 0

    assert path.read_text().splitlines() == [HEADER.strip(), "1,first,low,open"]


@pytest.mark.parametrize(
    "args", [("priority", "1", "high"), ("done", "1"), ("reopen", "1")]
)
def test_missing_csv_id_commands_error_and_create_nothing(
    csv_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    assert run(csv_path, *args) == 1

    assert capsys.readouterr().err == "error: No todo with id 1\n"
    assert not csv_path.exists()


# --- malformed CSV ----------------------------------------------------------
# `load_todos` validates the file and raises TodoError, so every command reports
# a malformed CSV as `error: <path>...` on stderr with exit code 1.


def test_malformed_zero_byte_file_is_treated_as_empty(
    csv_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path.write_text("")

    assert run(csv_path, "list") == 0

    assert capsys.readouterr().out == "No todos.\n"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(
            "id,description,priority\n1,task,low\n",
            "malformed header, missing column(s): status",
            id="missing-column",
        ),
        pytest.param(
            # Without a header the first data row is taken as the field names.
            "1,task,low,open\n2,other,high,open\n",
            "malformed header, missing column(s): id, description, priority, status",
            id="no-header",
        ),
        pytest.param(
            HEADER + "1,task,low,open\nabc,task,low,open\n",
            "line 3: invalid id 'abc'",
            id="non-integer-id",
        ),
        pytest.param(
            HEADER + "1,task,urgent,open\n",
            "line 2: invalid priority 'urgent'",
            id="unknown-priority",
        ),
        pytest.param(
            HEADER + "1,task,low,closed\n",
            "line 2: invalid status 'closed'",
            id="unknown-status",
        ),
        pytest.param(
            HEADER + "1,task,low\n",
            "line 2: too few fields",
            id="short-row",
        ),
        pytest.param(
            HEADER + "1,eggs, milk,low,open\n",
            "line 2: too many fields",
            id="long-row",
        ),
    ],
)
def test_malformed_csv_reports_error(
    csv_path: Path,
    capsys: pytest.CaptureFixture[str],
    content: str,
    message: str,
) -> None:
    csv_path.write_text(content)

    assert run(csv_path, "list") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"error: {csv_path}: {message}\n"


def test_malformed_load_todos_raises_todo_error(csv_path: Path) -> None:
    csv_path.write_text(HEADER + "abc,task,low,open\n")

    with pytest.raises(TodoError, match="invalid id 'abc'"):
        load_todos(csv_path)


@pytest.mark.parametrize(
    "args",
    [("add", "new"), ("priority", "1", "high"), ("done", "1"), ("reopen", "1")],
)
def test_malformed_csv_errors_and_is_not_overwritten(
    csv_path: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    original = HEADER + "1,task,urgent,open\n"
    csv_path.write_text(original)

    assert run(csv_path, *args) == 1

    assert "invalid priority 'urgent'" in capsys.readouterr().err
    assert csv_path.read_text() == original


# --- end-to-end via the installed entry point -------------------------------


def cli(csv_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    code = "import sys, mini_todolist; sys.exit(mini_todolist.main())"
    return subprocess.run(
        [sys.executable, "-c", code, "--path", str(csv_path), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_subprocess_round_trip(csv_path: Path) -> None:
    assert cli(csv_path, "add", "Write slides", "-p", "high").returncode == 0
    assert cli(csv_path, "done", "1").returncode == 0

    result = cli(csv_path, "list")

    assert result.returncode == 0
    assert result.stdout.splitlines()[-1] == " 1  done    high      Write slides"


def test_cli_subprocess_error_exit_code(csv_path: Path) -> None:
    result = cli(csv_path, "done", "7")

    assert result.returncode == 1
    assert result.stderr == "error: No todo with id 7\n"
    assert result.stdout == ""


def test_cli_subprocess_malformed_csv_has_no_traceback(csv_path: Path) -> None:
    csv_path.write_text(HEADER + "abc,task,low,open\n")

    result = cli(csv_path, "list")

    assert result.returncode == 1
    assert result.stderr == f"error: {csv_path}: line 2: invalid id 'abc'\n"
