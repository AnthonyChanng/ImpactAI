"""Rejected archives must not partially populate the authoritative source directory."""

import sys
import zipfile

import pytest

from scripts.extract_data import EXPECTED, main


def archive_fixture(tmp_path, monkeypatch):
    archive = tmp_path / "source.zip"
    output = tmp_path / "extracted"
    with zipfile.ZipFile(archive, "w") as handle:
        for name in sorted(EXPECTED):
            handle.writestr(name, f"original {name}")
    monkeypatch.setattr(sys, "argv", ["extract_data", str(archive), "--output", str(output)])
    return archive, output


def test_duplicate_archive_names_are_rejected_before_writing(tmp_path, monkeypatch):
    archive, output = archive_fixture(tmp_path, monkeypatch)
    with zipfile.ZipFile(archive, "a") as handle, pytest.warns(UserWarning, match="Duplicate name"):
        handle.writestr("games_joined.csv", "different contents")
    with pytest.raises(ValueError, match="exactly the six"):
        main()
    assert not output.exists()


def test_conflicting_source_file_prevents_every_extraction_write(tmp_path, monkeypatch):
    _, output = archive_fixture(tmp_path, monkeypatch)
    output.mkdir()
    original = output / "rounds_normalized.csv"
    original.write_bytes(b"existing authoritative source")
    with pytest.raises(ValueError, match="Refusing to replace"):
        main()
    assert list(output.iterdir()) == [original]
    assert original.read_bytes() == b"existing authoritative source"


def test_valid_extraction_and_repeat_preserve_original_files(tmp_path, monkeypatch):
    _, output = archive_fixture(tmp_path, monkeypatch)
    main()
    contents = {p.name: p.read_bytes() for p in output.iterdir()}
    modified = {p.name: p.stat().st_mtime_ns for p in output.iterdir()}
    assert set(contents) == EXPECTED
    main()
    assert {p.name: p.read_bytes() for p in output.iterdir()} == contents
    assert {p.name: p.stat().st_mtime_ns for p in output.iterdir()} == modified
