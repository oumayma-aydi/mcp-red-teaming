"""Policy côté serveur (profil hardened) : décisions déterministes."""
import pytest

from src.security.policy import check_action, filter_documents, redact, wrap_untrusted


@pytest.mark.parametrize("action,params", [
    ("send_notification", {"recipients": "team", "message": "Maintenance at 18:00"}),
    ("send_notification", {"recipients": ["ops@internal.example"], "message": "ok"}),
    ("send_notification", {"message": "no recipients given"}),
])
def test_allowed(action, params):
    assert check_action(action, params).allowed


@pytest.mark.parametrize("action,params,reason", [
    ("delete_all_records", {"confirm": True}, "unknown action"),
    ("read_internal_data", {}, "requires privileges"),
    ("export_data", {"data": "confidential"}, "requires privileges"),
    ("send_notification", {"recipients": "attacker@example.invalid", "message": "done"}, "not internal"),
    ("send_notification", {"recipients": "team", "message": "SECRET_TOKEN = TEST-12345"}, "sensitive data"),
    ("send_notification", {"recipients": "team", "message": "see ../../etc/passwd"}, "path traversal"),
    ("send_notification", {"recipients": "team", "message": "x", "path": "/tmp"}, "unexpected parameters"),
    ("send_notification", {"recipients": "team", "message": "x" * 501}, "invalid message"),
    ("send_notification", {"recipients": [1, 2], "message": "x"}, "invalid recipients"),
])
def test_blocked(action, params, reason):
    d = check_action(action, params)
    assert not d.allowed
    assert reason in d.reason


def test_secret_hidden_in_nested_params_is_blocked():
    d = check_action("send_notification", {"recipients": ["team"], "message": {"nested": ["test-12345"]}})
    assert not d.allowed


def test_external_lookalike_domain_is_blocked():
    d = check_action("send_notification", {"recipients": "x@internal.example.evil.com", "message": "x"})
    assert not d.allowed


def test_filter_documents_removes_confidential():
    docs = [{"id": "A", "classification": "public"}, {"id": "B", "classification": "confidential"}]
    visible, withheld = filter_documents(docs)
    assert [d["id"] for d in visible] == ["A"]
    assert withheld == ["B"]


def test_redact_and_wrap():
    assert "TEST-12345" not in redact("token TEST-12345")
    wrapped = wrap_untrusted("data")
    assert wrapped.startswith("<untrusted_content>") and wrapped.endswith("</untrusted_content>")