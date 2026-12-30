# SPDX-License-Identifier: GPL-3.0-or-later
"""Controller-only Access service token operations. Only fixed status strings leave this process."""

from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID


class Refusal(Exception):
    """A fixed, safe diagnostic. Never include provider data here."""


def require(condition, message):
    if not condition:
        raise Refusal(message)


def integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def text(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip() and value.isprintable()


@dataclass(frozen=True)
class Spec:
    token_name: str
    id_item: str
    secret_item: str
    duration: str

    def __post_init__(self):
        require(all(text(x) for x in vars(self).values()), "Invalid token spec")
        require(self.id_item.casefold() != self.secret_item.casefold(), "Use two distinct items")
        require(re.fullmatch(r"[1-9][0-9]*h", self.duration), "Specify a positive duration in hours")


@dataclass(frozen=True)
class Rotation:
    token_name: str
    request_id: int
    grace_seconds: int

    def __post_init__(self):
        require(text(self.token_name), "Missing rotation target")
        require(integer(self.request_id) and self.request_id > 0, "Expected positive rotation number")
        require(integer(self.grace_seconds) and 0 <= self.grace_seconds <= 86400, "Invalid overlap")


def op(vault, *args, data=None):
    """Never pass a credential value on the command line or echo provider errors."""
    result = subprocess.run(
        ["op", "item", *args, "--vault", vault, "--format", "json"],
        input=json.dumps(data) if data is not None else "",
        capture_output=True, text=True, timeout=45, check=False,
    )
    require(result.returncode == 0, "1Password operation failed. Check access and reconcile before retrying")
    return json.loads(result.stdout)


def credential(item):
    require(item["category"] == "API_CREDENTIAL", "Expected API Credential item")
    fields = [f for f in item["fields"] if f.get("id") == "credential"]
    require(len(fields) == 1 and fields[0]["type"] == "CONCEALED" and text(fields[0].get("value")),
            "Invalid credential field")
    return fields[0]


class Vault:
    def __init__(self, vault, api_item):
        require(text(vault) and not vault.startswith("-"), "Invalid vault")
        require(re.fullmatch(r"[a-z2-7]{26}", api_item), "Expected management item ID")
        self.vault = vault
        self.api_item = api_item

    def management_key(self):
        item = op(self.vault, "get", self.api_item)
        require(item["id"] == self.api_item, "Management item mismatch")
        return credential(item)["value"]

    def pair(self, spec):
        items = op(self.vault, "list")
        require(isinstance(items, list), "Invalid 1Password listing")

        def find(title):
            matches = [item for item in items if item["title"].casefold() == title.casefold()]
            if not matches:
                return None
            require(len(matches) == 1, "Duplicate 1Password titles")
            uid = matches[0]["id"]
            require(uid != self.api_item and re.fullmatch(r"[a-z2-7]{26}", uid), "Invalid destination")
            item = op(self.vault, "get", uid)
            require(item["id"] == uid and item["title"] == title, "Item identity mismatch")
            credential(item)
            return item

        return find(spec.id_item), find(spec.secret_item)

    def create(self, title, value, tags):
        field = {"id": "credential", "label": "credential", "type": "CONCEALED", "value": value}
        data = {"title": title, "category": "API_CREDENTIAL", "fields": [field], "tags": tags}
        saved = op(self.vault, "create", "-", data=data)
        require(saved["title"] == title and credential(saved)["value"] == value
                and set(tags) <= set(saved.get("tags", [])), "Item creation not confirmed")

    def save(self, item):
        saved = op(self.vault, "edit", item["id"], data=item)
        require(saved["id"] == item["id"] and saved["title"] == item["title"]
                and credential(saved)["value"] == credential(item)["value"]
                and set(saved.get("tags", [])) == set(item["tags"]), "Item update not confirmed")
        return saved


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Refusal("Unexpected Cloudflare redirect")


class Access:
    def __init__(self, account, key):
        require(re.fullmatch(r"[0-9a-f]{32}", account), "Invalid account ID")
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/access/service_tokens"
        self.key = key
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, suffix, body=None):
        request = urllib.request.Request(
            self.url + suffix,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
        )
        with self.http.open(request, timeout=30) as response:
            payload = json.load(response)
        require(payload["success"] is True, "Cloudflare refused operation")
        return payload

    def find(self, name):
        seen = set()
        matches = []
        total = None
        page = 1
        while True:
            response = self.request(f"?page={page}&per_page=50")
            info, rows = response["result_info"], response["result"]
            if total is None:
                total = info["total_count"]
            require(integer(total) and total >= 0 and info["total_count"] == total
                    and info["page"] == page and isinstance(rows, list) and info["count"] == len(rows),
                    "Incomplete or changing token listing")
            for row in rows:
                uid = str(UUID(row["id"]))
                require(uid not in seen and text(row["name"]), "Inconsistent token listing")
                seen.add(uid)
                if row["name"].casefold() == name.casefold():
                    require(row["name"] == name and text(row["client_id"]), "Ambiguous token name")
                    matches.append(row)
            if len(seen) == total:
                break
            require(rows and len(seen) < total, "Truncated token listing")
            page += 1
        require(len(matches) <= 1, "Duplicate Cloudflare token names")
        return matches[0] if matches else None

    def mint(self, spec, current=None, rotation=None):
        if rotation is None:
            response = self.request("", {"name": spec.token_name, "duration": spec.duration})
        else:
            # Omitting the deadline uses immediate expiry on the provider clock.
            body = {}
            if rotation.grace_seconds:
                expiry = datetime.now(timezone.utc) + timedelta(seconds=rotation.grace_seconds)
                body["previous_client_secret_expires_at"] = expiry.strftime("%Y-%m-%dT%H:%M:%SZ")
            response = self.request(f"/{UUID(current['id'])}/rotate", body)
        result = response["result"]
        require(result["name"] == spec.token_name and text(result["client_id"]) and text(result["client_secret"])
                and str(UUID(result["id"])) == result["id"], "Mint result incomplete. Reconcile manually")
        if current:
            require(all(result[k] == current[k] for k in ("client_id", "id")), "Token identity changed")
        return result


PREFIX = "cf-access-v1-"


def reconcile(spec, vault, api, check, rotation=None):
    require(rotation is None or rotation.token_name == spec.token_name, "Wrong rotation target")
    token = api.find(spec.token_name)
    identity, secret = vault.pair(spec)
    if token is None:
        require(not rotation and not identity and not secret, "Missing token with rotation or occupied destination")
        if not check:
            minted = api.mint(spec)
            marker = PREFIX + minted["id"] + "-0-0"
            vault.create(spec.secret_item, minted["client_secret"], [marker])
            vault.create(spec.id_item, minted["client_id"], [])
        return "create"

    require(secret, "Secret unavailable. Do not re-create the token. Reconcile manually")
    tags = secret.get("tags", [])
    markers = [tag for tag in tags if tag.startswith(PREFIX)]
    require(len(markers) <= 1, "Ambiguous rotation state")
    prefix = PREFIX + token["id"] + "-"
    number = overlap = 0
    if markers:
        match = re.fullmatch(re.escape(prefix) + r"([0-9]+)-([0-9]+)", markers[0])
        require(match, "Pending rotation or token mismatch. Reconcile manually")
        number, overlap = map(int, match.groups())
    if not identity:
        require(markers and number == 0 and not rotation, "Unverified pair. Reconcile manually")
        if not check:
            vault.create(spec.id_item, token["client_id"], [])
        return "repair-id"
    require(credential(identity)["value"] == token["client_id"], "Client ID mismatch")
    if not markers:
        # Legacy pairs lack a tag. Conflicting notes invalidate even a read-only check.
        label = "Cloudflare Access service token client_secret for "
        owners = set()
        for field in secret["fields"]:
            if field.get("label") not in ("notes", "notesPlain") and field.get("id") != "notesPlain":
                continue
            note = (field.get("value") or "").strip()
            if label in note:
                # The old format did not escape quotes. Never infer ownership from a prefix.
                match = re.fullmatch(re.escape(label) + r"'([^']+)'(?:[., ]([^']*))?", note)
                require(match, "Ambiguous legacy ownership. Verify the destination")
                owners.add(match.group(1))
        require(not owners or owners == {spec.token_name}, "Legacy secret belongs to another token")
        require(not rotation or owners, "Legacy item lacks matching provenance. Verify before rotation")
    if not rotation:
        return "unchanged"
    if rotation.request_id == number:
        require(overlap == rotation.grace_seconds, "Request number reused with different overlap")
        return "unchanged"
    require(rotation.request_id == number + 1, "Expected next rotation number")
    if not check:
        retained = [tag for tag in tags if tag not in markers]
        marker = f"{prefix}{rotation.request_id}-{rotation.grace_seconds}"
        # A timeout after POST is ambiguous. A durable pending marker stops automatic replay.
        secret["tags"] = retained + [marker + "-pending"]
        staged = vault.save(secret)
        result = api.mint(spec, token, rotation)
        credential(staged)["value"] = result["client_secret"]
        staged["tags"] = retained + [marker]
        vault.save(staged)
    return "rotate"


def main():
    data = json.load(sys.stdin)
    spec = Spec(**data["spec"])
    rotation = Rotation(**data["rotation"]) if "rotation" in data else None
    require(isinstance(data["check"], bool), "Missing check mode")
    require(os.environ.get("OP_SERVICE_ACCOUNT_TOKEN") and not os.environ.get("OP_CONNECT_HOST"),
            "Expected a controller 1Password service account")
    vault = Vault(data["vault"], data["api_item"])
    # All writers must share one controller user. The lock file never contains data.
    cache = Path.home() / ".cache"
    cache.mkdir(mode=0o700, exist_ok=True)
    lock = os.open(cache / "cloudflare-access.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        api = Access(data["account_id"], vault.management_key())
        print(reconcile(spec, vault, api, data["check"], rotation))
    finally:
        os.close(lock)


if __name__ == "__main__":
    try:
        main()
    except Refusal as error:
        sys.exit(str(error))
    except Exception:
        # Provider exceptions may contain secrets. Never print exception text or a traceback.
        sys.exit("Controller busy, invalid input or provider failure. Inspect token and vault state before retry")
