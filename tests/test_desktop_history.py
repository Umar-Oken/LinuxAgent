from __future__ import annotations

import os

from storage.desktop_history import DesktopHistory


def test_desktop_history_persists_messages_and_tool_names(tmp_path):
    history = DesktopHistory(tmp_path / "history.sqlite3")
    conversation_id = history.create_conversation()
    history.add_message(conversation_id, "user", "Check my system status.")
    history.add_message(conversation_id, "assistant", "System status is available.")
    history.add_activity(conversation_id, "[step] Vosita: get_system_status", "running")

    record = history.load_conversation(conversation_id)
    assert record is not None
    assert [message["role"] for message in record["messages"]] == ["user", "assistant"]
    assert record["messages"][0]["content"] == "Check my system status."
    assert record["activity"][0]["label"] == "[step] Vosita: get_system_status"
    history.update_activity(
        conversation_id,
        "[step] Vosita: get_system_status",
        "completed",
    )
    updated = history.load_conversation(conversation_id)
    assert updated is not None
    assert updated["activity"][0]["status"] == "completed"
    assert os.stat(history.path).st_mode & 0o777 == 0o600


def test_desktop_history_delete_cascades_and_validates_input(tmp_path):
    history = DesktopHistory(tmp_path / "history.sqlite3")
    conversation_id = history.create_conversation()
    history.add_message(conversation_id, "user", "A request")

    assert history.delete_conversation(conversation_id)
    assert history.load_conversation(conversation_id) is None
    assert not history.delete_conversation(conversation_id)

    try:
        history.add_message(conversation_id, "tool", "not a chat role")
    except ValueError as error:
        assert "role" in str(error)
    else:
        raise AssertionError("invalid roles must be rejected")
