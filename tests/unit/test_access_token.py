# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the controller on in-memory provider doubles. No network or vault required."""

from __future__ import annotations

import importlib
import io
import json
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "roles/cloudflare_access_service_token/files"))
access = importlib.import_module("reconcile")


SPEC = access.Spec("example", "example/id", "example/secret", "4320h")
ROTATE = access.Rotation(SPEC.token_name, 1, 3600)


def token(name):
    return dict(name=name, id=str(uuid4()), client_id=secrets.token_hex(8))


def listing(rows, page=1, total=None):
    info = dict(count=len(rows), page=page, total_count=len(rows) if total is None else total)
    return dict(success=True, result_info=info, result=rows)


class Providers:
    def __init__(self):
        self.api = access.Access("a" * 32, secrets.token_hex())
        self.api.http = self
        self.vault = access.Vault("Example", "a" * 26)
        self.tokens = []
        self.rotations = []
        self.items = {}
        self.writes = []
        self.values = []
        self.fail = ""

    def open(self, request, timeout):
        assert request.full_url.startswith("https://api.cloudflare.com/client/v4/accounts/")
        if request.data is None:
            return io.BytesIO(json.dumps(listing(self.tokens)).encode())
        body = json.loads(request.data)
        if request.full_url.endswith("/rotate"):
            current, = self.tokens
            assert request.full_url.endswith(f"/{current['id']}/rotate")
            self.rotations.append(body)
            self.writes.append("rotate")
        else:
            assert body == {"name": SPEC.token_name, "duration": SPEC.duration}
            current = token(SPEC.token_name)
            self.tokens.append(current)
            self.writes.append("mint")
        self.values.append(secrets.token_hex())
        return io.BytesIO(json.dumps(dict(success=True, result=dict(current, client_secret=self.values[-1]))).encode())

    def run(self, argv, *, input, **kwargs):
        assert all(value not in " ".join(argv) for value in self.values)
        assert kwargs["capture_output"] and argv[:2] == ["op", "item"]
        action = argv[2]
        if action == "list":
            data = list(self.items.values())
        elif action == "get":
            data = self.items[argv[3]]
        else:
            data = json.loads(input)
            if action == "create":
                assert argv[3] == "-"
                data["id"] = ("b" if not self.items else "c") * 26
            else:
                assert action == "edit" and argv[3] == data["id"]
            self.writes.append(action + ":" + data["title"])
            if self.fail == self.writes[-1]:
                return SimpleNamespace(returncode=1, stderr=self.values[-1])
            self.items[data["id"]] = data
        return SimpleNamespace(returncode=0, stdout=json.dumps(data))

    def apply(self, rotation=None, check=False):
        return access.reconcile(SPEC, self.vault, self.api, check, rotation)


@pytest.fixture
def providers(monkeypatch):
    obj = Providers()
    monkeypatch.setattr(access.subprocess, "run", obj.run)
    return obj


def test_check_create_repeat_and_legacy(providers):
    p = providers
    assert p.apply(check=True) == "create"
    assert not p.writes
    assert p.apply() == "create"
    assert p.writes == ["mint", "create:example/secret", "create:example/id"]
    assert access.credential(p.items["b" * 26])["value"] == p.values[0]
    assert p.apply() == "unchanged"
    p.items["b" * 26].pop("tags")
    assert p.apply() == "unchanged"
    assert len(p.writes) == 3


@pytest.mark.parametrize("owner", ["other", "example's client"])
def test_foreign_legacy_secret_refused_without_writes(providers, owner):
    p = providers
    p.apply()
    secret = p.items["b" * 26]
    secret.pop("tags")
    secret["fields"].append(
        {"id": "notesPlain", "value": f"Cloudflare Access service token client_secret for '{owner}'"}
    )
    p.writes.clear()
    for request in (None, ROTATE):
        for check in (True, False):
            with pytest.raises(access.Refusal, match="another token|Ambiguous legacy"):
                p.apply(request, check=check)
    assert not p.writes


def test_rotate_is_explicit_and_replay_safe(providers):
    p = providers
    p.apply()
    p.items["b" * 26]["tags"] = ["preserved"]
    with pytest.raises(access.Refusal, match="provenance"):
        p.apply(ROTATE)
    p.items["b" * 26]["fields"].append(
        {"label": "notes", "value": f"Cloudflare Access service token client_secret for '{SPEC.token_name}'"}
    )
    before = p.tokens[0].copy()
    p.writes.clear()
    assert p.apply(ROTATE, check=True) == "rotate"
    assert not p.writes
    assert p.apply(ROTATE) == "rotate"
    assert p.apply() == p.apply(ROTATE) == "unchanged"
    assert p.writes == ["edit:example/secret", "rotate", "edit:example/secret"]
    item = p.items["b" * 26]
    assert "preserved" in item["tags"]
    assert access.credential(item)["value"] == p.values[1] != p.values[0]
    assert before == p.tokens[0]
    for change in (access.Rotation("other", 2, 0), access.Rotation("example", 1, 0),
                   access.Rotation("example", 3, 0)):
        with pytest.raises(access.Refusal):
            p.apply(change)
    assert p.apply(access.Rotation("example", 2, 0)) == "rotate"
    with pytest.raises(access.Refusal):
        p.apply(ROTATE)
    assert len(p.values) == 3
    assert p.rotations[0]["previous_client_secret_expires_at"].endswith("Z")
    assert p.rotations[1] == {}


def test_failed_final_write_blocks_replay(providers):
    p = providers
    p.apply()
    real = p.api.mint

    def fail_after_post(*args):
        result = real(*args)
        p.fail = "edit:example/secret"
        return result

    p.api.mint = fail_after_post
    with pytest.raises(access.Refusal) as error:
        p.apply(ROTATE)
    assert all(value not in str(error.value) for value in p.values)
    with pytest.raises(access.Refusal, match="Pending"):
        p.apply(ROTATE)
    assert p.writes.count("rotate") == 1


@pytest.mark.parametrize("destination", ["id", "secret"])
def test_interrupted_creation(providers, destination):
    p = providers
    p.fail = "create:example/" + destination
    with pytest.raises(access.Refusal):
        p.apply()
    p.fail = ""
    if destination == "id":
        assert p.apply() == "repair-id"
        assert p.apply() == "unchanged"
    else:
        with pytest.raises(access.Refusal, match="unavailable"):
            p.apply()
    assert p.writes.count("mint") == 1


def test_refuse_missing_mismatched_or_duplicate(providers):
    p = providers
    with pytest.raises(access.Refusal):
        p.apply(ROTATE)
    p.apply()
    p.writes.clear()
    access.credential(p.items["c" * 26])["value"] = secrets.token_hex()
    with pytest.raises(access.Refusal, match="mismatch"):
        p.apply(ROTATE)
    p.tokens.clear()
    with pytest.raises(access.Refusal, match="occupied"):
        p.apply()
    p.items["d" * 26] = p.items["b" * 26]
    with pytest.raises(access.Refusal, match="Duplicate"):
        p.apply()
    assert not p.writes


def test_pagination(providers):
    api = providers.api
    hit = token(SPEC.token_name)
    api.request = Mock(side_effect=[listing([token("other")], total=2), listing([hit], 2, 2)])
    assert api.find(SPEC.token_name) == hit
    api.request = Mock(side_effect=[listing([hit], total=2), listing([token(SPEC.token_name)], 2, 2)])
    with pytest.raises(access.Refusal, match="Duplicate"):
        api.find(SPEC.token_name)
    api.request = Mock(return_value=listing([], total=2))
    with pytest.raises(access.Refusal, match="Truncated"):
        api.find(SPEC.token_name)


def test_invalid_inputs():
    for request_id, grace in [(True, 1), (0, 1), (1, -1), (1, 86401)]:
        with pytest.raises(access.Refusal):
            access.Rotation("example", request_id, grace)
    with pytest.raises(access.Refusal):
        access.Spec("example", "same", "Same", "1h")
