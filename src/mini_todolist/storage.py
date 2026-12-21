"""CSV persistence for todos: validated loading and atomic saving."""

import csv
import tempfile
from dataclasses import asdict
from pathlib import Path

from mini_todolist.models import FIELDS, PRIORITIES, STATUSES, Todo, TodoError

DEFAULT_PATH = Path.home() / ".mini-todolist.csv"


def load_todos(path: Path) -> list[Todo]:
    """Read all todos from the UTF-8 CSV at `path`; a missing or empty file means no todos.

    A leading byte-order mark (as Excel writes) is ignored. Raises TodoError if
    the file can't be read or is malformed, naming the file and, where it
    applies, the line.
    """
    if not path.exists():
        return []
    try:
        with path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            try:
                return read_todos(reader, path)
            except csv.Error as e:
                # line_num counts the lines read before the one that failed.
                raise TodoError(
                    f"{path}: line {reader.line_num + 1}: invalid CSV: {e}"
                ) from None
    except UnicodeDecodeError:
        raise TodoError(f"{path}: not valid UTF-8 text") from None
    except OSError as e:
        raise TodoError(f"{path}: cannot read file: {e.strerror}") from None


def read_todos(reader: csv.DictReader[str], path: Path) -> list[Todo]:
    """Check the header and every row of `reader`, returning the todos."""
    if reader.fieldnames is None:
        return []
    check_header(list(reader.fieldnames), path)
    todos: list[Todo] = []
    first_line: dict[int, int] = {}
    for row in reader:
        where = f"{path}: line {reader.line_num}"
        todo = parse_row(row, where)
        if todo.id in first_line:
            raise TodoError(
                f"{where}: duplicate id {todo.id} (also on line {first_line[todo.id]})"
            )
        first_line[todo.id] = reader.line_num
        todos.append(todo)
    return todos


def check_header(fieldnames: list[str], path: Path) -> None:
    """Require exactly the columns in FIELDS, each once, in any order.

    Unknown columns are rejected rather than ignored, because saving rewrites
    the file with FIELDS only and would silently delete them.
    """
    problem = f"{path}: malformed header"
    missing = [name for name in FIELDS if name not in fieldnames]
    if missing:
        raise TodoError(f"{problem}, missing column(s): {', '.join(missing)}")
    unexpected = [name for name in fieldnames if name not in FIELDS]
    if unexpected:
        names = ", ".join(repr(name) for name in unexpected)
        raise TodoError(f"{problem}, unexpected column(s): {names}")
    duplicated = [name for name in FIELDS if fieldnames.count(name) > 1]
    if duplicated:
        raise TodoError(f"{problem}, duplicate column(s): {', '.join(duplicated)}")


def parse_row(row: dict[str | None, str | None], where: str) -> Todo:
    """Turn one CSV row into a Todo, or raise TodoError describing the problem."""
    if None in row:
        raise TodoError(f"{where}: too many fields")
    values = {name: row[name] for name in FIELDS}
    if None in values.values():
        raise TodoError(f"{where}: too few fields")
    try:
        todo_id = int(values["id"])
    except ValueError:
        raise TodoError(f"{where}: invalid id {values['id']!r}") from None
    if values["priority"] not in PRIORITIES:
        raise TodoError(f"{where}: invalid priority {values['priority']!r}")
    if values["status"] not in STATUSES:
        raise TodoError(f"{where}: invalid status {values['status']!r}")
    return Todo(
        id=todo_id,
        description=values["description"],
        priority=values["priority"],
        status=values["status"],
    )


def save_todos(path: Path, todos: list[Todo]) -> None:
    """Write all todos to the CSV at `path` as UTF-8, replacing its contents.

    The data goes to a temporary file in the same directory that is then
    renamed over `path`, so an interrupted save leaves the old file intact.
    Raises TodoError if the file can't be written.
    """

    def failed(e: OSError) -> TodoError:
        return TodoError(f"{path}: cannot write file: {e.strerror}")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        )
    except OSError as e:
        raise failed(e) from None
    tmp_path = Path(tmp_file.name)
    try:
        with tmp_file as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            for todo in todos:
                writer.writerow(asdict(todo))
        tmp_path.replace(path)
    except BaseException as e:
        tmp_path.unlink(missing_ok=True)
        if isinstance(e, OSError):
            raise failed(e) from None
        raise
