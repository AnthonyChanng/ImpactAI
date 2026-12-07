"""Database failures keep a stable client response and leave their cause in the server log."""

import asyncio
import json
import logging
from types import SimpleNamespace

from sqlalchemy.exc import OperationalError

from backend.app.main import database_error


def test_database_errors_are_logged_with_their_cause(caplog):
    request = SimpleNamespace(method="GET", url=SimpleNamespace(path="/api/players"))
    cause = OperationalError(
        "SELECT count(*) ...",
        {},
        Exception("could not resize shared memory segment: No space left on device"),
    )
    with caplog.at_level(logging.ERROR, logger="backend.app.main"):
        response = asyncio.run(database_error(request, cause))
    assert response.status_code == 503
    assert json.loads(response.body)["error"]["message"].startswith("Database unavailable")
    [record] = caplog.records
    assert record.getMessage() == "Database error on GET /api/players"
    assert "No space left on device" in caplog.text
