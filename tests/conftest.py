"""Shared fixtures for the mini-todolist tests."""

from pathlib import Path

import pytest

HEADER = "id,description,priority,status\n"


@pytest.fixture
def csv_path(tmp_path: Path) -> Path:
    """A CSV path inside `tmp_path`, so tests never touch `~/.mini-todolist.csv`."""
    return tmp_path / "todos.csv"
