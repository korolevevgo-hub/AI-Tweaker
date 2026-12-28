"""Protect genuine failures without flagging an unused WebView preconnection."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ai_agent_cleaner.server import Handler


def _connection(*reads):
    handler = Handler.__new__(Handler)
    handler.rfile = Mock()
    handler.rfile.readline.side_effect = list(reads)
    handler.server = SimpleNamespace(logs=Mock())
    handler.close_connection = False
    return handler


@pytest.mark.parametrize("error", [ConnectionResetError, ConnectionAbortedError])
def test_unused_preconnection_has_no_failed_operation(error):
    handler = _connection(error())
    handler.handle_one_request()
    assert handler.close_connection
    handler.server.logs.record.assert_called_once_with("activity", "connection.abandoned")


@pytest.mark.parametrize("error", [ConnectionResetError, ConnectionAbortedError])
def test_an_interrupted_request_still_reports_the_error(error):
    handler = _connection(b"POST /api/workspace HTTP/1.1\r\n", error())
    with pytest.raises(error):
        handler.handle_one_request()
    handler.server.logs.record.assert_not_called()


def test_non_transport_read_failures_are_not_suppressed():
    handler = _connection(OSError("unexpected"))
    with pytest.raises(OSError):
        handler.handle_one_request()
