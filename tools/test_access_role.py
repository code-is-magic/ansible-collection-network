# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the real Ansible tasks against a disposable stdin verifier, never the real controller."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

NAME = "cloudflare_access_service_token"
SOURCE = Path(__file__).resolve().parents[1] / "roles" / NAME
PLAY = """---
- hosts: localhost
  connection: local
  gather_facts: false
  vars:
    cloudflare_access_service_token_account_id: example
    cloudflare_access_service_token_api_item: reference
    cloudflare_access_service_token_vault: example
    cloudflare_access_service_token_spec:
      token_name: example
      id_item: example/id
      secret_item: example/secret
      duration: 24h
    cloudflare_access_service_token_rotation:
      token_name: example
      request_id: 1
      grace_seconds: 3600
  tasks:
    - ansible.builtin.include_role:
        name: cloudflare_access_service_token
    - ansible.builtin.include_role:
        name: cloudflare_access_service_token
        tasks_from: rotate
"""
PROBE = """
import json
import sys
from pathlib import Path
data = json.load(sys.stdin)
assert data["spec"]["token_name"] == "example"
assert data["vault"] == "example" and data["api_item"] == "reference"
assert type(data["check"]) is bool
with Path(__file__).with_name("calls").open("a") as out:
    print(data["check"], data.get("rotation", {}).get("request_id", "-"), file=out)
print("rotate" if "rotation" in data else "unchanged")
"""


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        role = root / "roles" / NAME
        for part in ("tasks", "meta"):
            shutil.copytree(SOURCE / part, role / part)
        files = role / "files"
        files.mkdir()
        (files / "reconcile.py").write_text(PROBE)
        (root / "test.yml").write_text(PLAY)
        env = {"PATH": os.environ["PATH"], "HOME": directory, "LANG": "C.UTF-8"}
        for args in (["--check"], []):
            subprocess.run(["ansible-playbook", "test.yml", *args], env=env, cwd=root, check=True)
        if (files / "calls").read_text().splitlines() != ["True -", "True 1", "False -", "False 1"]:
            raise SystemExit("Unsafe role action or check-mode routing")


if __name__ == "__main__":
    main()
