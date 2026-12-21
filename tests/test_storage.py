"""Tests for CSV loading and saving in `mini_todolist.storage`.

These call `load_todos` / `save_todos` directly. Every test uses the
`csv_path` fixture (or `tmp_path`) so the real `~/.mini-todolist.csv` is never
touched.
"""

import csv
import re
from pathlib import Path

import pytest
from conftest import HEADER

from mini_todolist.models import Todo, TodoError
from mini_todolist.storage import load_todos, save_todos

# --- missing / empty files ----------------------------------------------------


def test_missing_file_loads_as_empty_and_is_not_created(csv_path: Path) -> None:
    assert load_todos(csv_path) == []
    assert not csv_path.exists()


@pytest.mark.parametrize("content", ["", HEADER], ids=["zero-byte", "header-only"])
def test_empty_file_loads_as_empty(csv_path: Path, content: str) -> None:
    csv_path.write_text(content)

    assert load_todos(csv_path) == []


# --- round trip ---------------------------------------------------------------


def test_save_then_load_round_trips(csv_path: Path) -> None:
    todos = [Todo(2, "two", "high", "done"), Todo(1, "one", "low")]

    save_todos(csv_path, todos)

    assert load_todos(csv_path) == todos


def test_save_preserves_commas_and_quotes(csv_path: Path) -> None:
    description = 'Buy eggs, milk, and "good" bread'

    save_todos(csv_path, [Todo(1, description, "low")])

    assert load_todos(csv_path)[0].description == description


def test_save_creates_parent_directories(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "todos.csv"

    save_todos(path, [Todo(1, "first", "low")])

    assert path.read_text().splitlines() == [HEADER.strip(), "1,first,low,open"]


def test_column_order_in_header_does_not_matter(csv_path: Path) -> None:
    csv_path.write_text("status,id,priority,description\nopen,1,low,task\n")

    assert load_todos(csv_path) == [Todo(1, "task", "low", "open")]


# --- malformed CSV ------------------------------------------------------------
# `load_todos` validates the file and raises TodoError naming the path and, where
# it applies, the line.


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
        pytest.param(
            # Rejected, because saving would silently drop the extra column.
            "id,description,priority,status,notes\n1,task,low,open,keep me\n",
            "malformed header, unexpected column(s): 'notes'",
            id="unexpected-column",
        ),
        pytest.param(
            "id,description,priority,status,status\n1,task,low,open,done\n",
            "malformed header, duplicate column(s): status",
            id="duplicate-column",
        ),
        pytest.param(
            HEADER + "1,a,low,open\n2,b,low,open\n1,c,low,open\n",
            "line 4: duplicate id 1 (also on line 2)",
            id="duplicate-id",
        ),
        pytest.param(
            HEADER + "1," + "x" * 200_000 + ",low,open\n",
            "line 2: invalid CSV: field larger than field limit (131072)",
            id="field-too-large",
        ),
        pytest.param(
            # cp1252/Latin-1 bytes, as older versions wrote on Windows.
            HEADER.encode() + b"1,caf\xe9,low,open\n",
            "not valid UTF-8 text",
            id="not-utf8",
        ),
    ],
)
def test_malformed_csv_raises_todo_error(
    csv_path: Path, content: str | bytes, message: str
) -> None:
    if isinstance(content, bytes):
        csv_path.write_bytes(content)
    else:
        csv_path.write_text(content, encoding="utf-8")

    with pytest.raises(TodoError) as exc:
        load_todos(csv_path)

    assert str(exc.value) == f"{csv_path}: {message}"


# --- encoding -----------------------------------------------------------------
# Files are always UTF-8, whatever the platform's default encoding is.


def test_non_ascii_description_is_saved_as_utf8(csv_path: Path) -> None:
    description = "Tea ☕, café, 日本語 🎉"

    save_todos(csv_path, [Todo(1, description, "low")])

    assert description.encode("utf-8") in csv_path.read_bytes()
    assert load_todos(csv_path)[0].description == description


def test_utf8_bom_from_excel_is_accepted(csv_path: Path) -> None:
    csv_path.write_bytes(b"\xef\xbb\xbf" + HEADER.encode() + b"1,task,low,open\n")

    todos = load_todos(csv_path)

    assert todos == [Todo(1, "task", "low", "open")]

    # Saving writes plain UTF-8 without the BOM.
    save_todos(csv_path, todos)
    assert csv_path.read_bytes().startswith(b"id,")


# --- atomic saving ------------------------------------------------------------


def test_save_leaves_no_temp_files(csv_path: Path) -> None:
    save_todos(csv_path, [Todo(1, "one", "low")])
    save_todos(csv_path, [Todo(1, "one", "low", "done")])

    assert [p.name for p in csv_path.parent.iterdir()] == ["todos.csv"]


@pytest.mark.parametrize("exc", [KeyboardInterrupt, OSError(28, "No space left")])
def test_interrupted_save_keeps_old_file(
    csv_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    exc: BaseException | type[BaseException],
) -> None:
    save_todos(csv_path, [Todo(1, "important", "high")])
    original = csv_path.read_bytes()

    def fail(*_args: object) -> None:
        raise exc

    monkeypatch.setattr(csv.DictWriter, "writerow", fail)
    expected = TodoError if isinstance(exc, OSError) else KeyboardInterrupt
    with pytest.raises(expected):
        save_todos(csv_path, [Todo(1, "important", "high"), Todo(2, "new", "low")])

    assert csv_path.read_bytes() == original
    assert [p.name for p in csv_path.parent.iterdir()] == ["todos.csv"]


# --- file system errors -------------------------------------------------------


def test_load_path_is_a_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(
        TodoError, match=f"^{re.escape(str(tmp_path))}: cannot read file: "
    ):
        load_todos(tmp_path)


def test_save_parent_is_a_file_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    path = blocker / "todos.csv"

    with pytest.raises(TodoError, match="cannot write file: "):
        save_todos(path, [Todo(1, "x", "low")])
