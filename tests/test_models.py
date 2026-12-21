"""Tests for the pure data model in `mini_todolist.models`."""

import pytest

from mini_todolist.models import Todo, TodoError, find_todo, next_id, sort_todos


def test_todo_status_defaults_to_open() -> None:
    assert Todo(1, "task", "low").status == "open"


def test_find_todo_returns_matching_todo() -> None:
    todos = [Todo(1, "a", "low"), Todo(2, "b", "high")]

    assert find_todo(todos, 2) is todos[1]


def test_find_todo_unknown_id_raises() -> None:
    with pytest.raises(TodoError, match="No todo with id 3"):
        find_todo([Todo(1, "a", "low")], 3)


def test_next_id_of_empty_list_is_one() -> None:
    assert next_id([]) == 1


def test_next_id_is_max_plus_one_even_with_gaps() -> None:
    assert next_id([Todo(5, "five", "low"), Todo(2, "two", "low")]) == 6


def test_sort_todos_orders_by_priority_then_id() -> None:
    todos = [
        Todo(1, "low", "low"),
        Todo(4, "high b", "high"),
        Todo(3, "medium", "medium"),
        Todo(2, "high a", "high"),
    ]

    assert [t.id for t in sort_todos(todos)] == [2, 4, 3, 1]


def test_sort_todos_does_not_modify_input() -> None:
    todos = [Todo(1, "low", "low"), Todo(2, "high", "high")]

    sort_todos(todos)

    assert [t.id for t in todos] == [1, 2]
