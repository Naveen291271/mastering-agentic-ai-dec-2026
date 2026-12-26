"""Test setup: an isolated runtime folder, offline mode (no AI calls, no cost), tracing off."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="duespilot-test-")
os.environ["DUESPILOT_RUNTIME"] = _tmp
os.environ["DUESPILOT_DB"] = os.path.join(_tmp, "test.db")
os.environ["DUESPILOT_OFFLINE"] = "1"
os.environ["LANGSMITH_TRACING"] = "false"

import pytest  # noqa: E402


@pytest.fixture()
def demo():
    from duespilot import store

    store.reset_demo()
    return store
