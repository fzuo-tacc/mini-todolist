"""A minimal todo list command-line tool backed by a CSV file."""

import argparse
import csv
import io
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_PATH = Path.home() / ".mini-todolist.csv"
PRIORITIES = ("high", "medium", "low")
PRIORITY_RANK = {name: rank for rank, name in enumerate(PRIORITIES)}
STATUSES = ("open", "done")
FIELDS = ("id", "description", "priority", "status")


class TodoError(Exception):
    """Raised for user-facing errors such as an unknown todo id."""


@dataclass
class Todo:
    id: int
    description: str
    priority: str
    status: str = "open"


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


def find_todo(todos: list[Todo], todo_id: int) -> Todo:
    """Return the todo with `todo_id`, or raise TodoError."""
    for todo in todos:
        if todo.id == todo_id:
            return todo
    raise TodoError(f"No todo with id {todo_id}")


def cmd_add(args: argparse.Namespace) -> None:
    todos = load_todos(args.path)
    next_id = max((t.id for t in todos), default=0) + 1
    todo = Todo(id=next_id, description=args.description, priority=args.priority)
    todos.append(todo)
    save_todos(args.path, todos)
    print(f"Added #{todo.id}: {todo.description} ({todo.priority})")


def cmd_list(args: argparse.Namespace) -> None:
    todos = load_todos(args.path)
    if not todos:
        print("No todos.")
        return
    ordered = sorted(todos, key=lambda t: (PRIORITY_RANK[t.priority], t.id))
    print(format_table(ordered))


def format_table(todos: list[Todo]) -> str:
    """Render todos as an aligned text table with a header row."""
    headers = ("ID", "Status", "Priority", "Description")
    rows = [(str(t.id), t.status, t.priority, t.description) for t in todos]
    widths = [max(len(row[i]) for row in [headers, *rows]) for i in range(len(headers))]

    def line(cells: tuple[str, ...]) -> str:
        # Right-align the ID column; left-align everything else.
        parts = [
            cell.rjust(w) if i == 0 else cell.ljust(w)
            for i, (cell, w) in enumerate(zip(cells, widths))
        ]
        return "  ".join(parts).rstrip()

    separator = "  ".join("-" * w for w in widths)
    return "\n".join([line(headers), separator, *(line(r) for r in rows)])


def cmd_priority(args: argparse.Namespace) -> None:
    todos = load_todos(args.path)
    todo = find_todo(todos, args.id)
    todo.priority = args.priority
    save_todos(args.path, todos)
    print(f"Set #{todo.id} priority to {todo.priority}")


def set_status(args: argparse.Namespace, status: str) -> Todo:
    todos = load_todos(args.path)
    todo = find_todo(todos, args.id)
    todo.status = status
    save_todos(args.path, todos)
    return todo


def cmd_done(args: argparse.Namespace) -> None:
    todo = set_status(args, "done")
    print(f"Marked #{todo.id} as done")


def cmd_reopen(args: argparse.Namespace) -> None:
    todo = set_status(args, "open")
    print(f"Reopened #{todo.id}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mini-todolist", description="A minimal todo list."
    )
    parser.add_argument(
        "--path",
        type=Path,
        default=DEFAULT_PATH,
        help=f"CSV file to store todos (default: {DEFAULT_PATH})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="add a new todo")
    p_add.add_argument("description", help="what needs doing")
    p_add.add_argument(
        "-p", "--priority", choices=PRIORITIES, default="low", help="default: low"
    )
    p_add.set_defaults(func=cmd_add)

    p_list = sub.add_parser("list", help="list todos by descending priority")
    p_list.set_defaults(func=cmd_list)

    p_prio = sub.add_parser("priority", help="change a todo's priority")
    p_prio.add_argument("id", type=int, help="todo id")
    p_prio.add_argument("priority", choices=PRIORITIES)
    p_prio.set_defaults(func=cmd_priority)

    p_done = sub.add_parser("done", help="mark a todo as done")
    p_done.add_argument("id", type=int, help="todo id")
    p_done.set_defaults(func=cmd_done)

    p_reopen = sub.add_parser("reopen", help="mark a todo as open again")
    p_reopen.add_argument("id", type=int, help="todo id")
    p_reopen.set_defaults(func=cmd_reopen)

    return parser


def main(argv: list[str] | None = None) -> int:
    # When output is piped or redirected on Windows it is encoded as cp1252, so
    # print characters it can't represent (e.g. emoji) as escapes, not crash.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except TodoError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0
