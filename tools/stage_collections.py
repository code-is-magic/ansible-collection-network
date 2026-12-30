# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage collection checks during a Galaxy outage (Richard-Lynch/template-core#542)."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Source:
    repo: str
    commit: str
    sha256: str


# Exact public GitHub source archives verified against the Git trees in
# https://github.com/Richard-Lynch/template-core/issues/538. Keep the full closure.
SOURCES = (
    Source(  # ansible.posix 2.1.0
        "ansible.posix",
        "e54b8bf68f583f2324861a8cb113d4f1bb20f3de",
        "28c56f5ce65a5e804edf85d3ae0429376e2ba359e256f00ebe3bb02125110d0a",
    ),
    Source(  # ansible.utils 6.0.0
        "ansible.utils",
        "eb547851578a57801dfd142984c63ab30ba5aea4",
        "d7d44462344137bbfcba71c42da13e370585548531cf5aad0e2ab506c460390c",
    ),
    Source(  # community.docker 5.0.3
        "community.docker",
        "908c23a3c371262f232fa25bdbd6e147e37d5055",
        "3d69d5ab6365e26912031a7b9e72e81ff952e718955ce53d1e2ed8ef26de8e8b",
    ),
    Source(  # community.general 13.5.2
        "community.general",
        "f48609fcd539cb4dbecddbaaec4f3e1bcca86225",
        "37166047b47bb6bfcf6d88b6ba125bc11324faa2f641ea55ea116264a14ee549",
    ),
    Source(  # community.library_inventory_filtering_v1 1.1.5
        "community.library_inventory_filtering",
        "5f70dd8678885157cb186e8b64382a30cab3e12f",
        "7f90a2c9cf4d7835a2339bad700be5771020fff37e7ac6dc9879cff86a58e0cc",
    ),
)


def source_tree(source: Source, scratch: Path) -> Path:
    """Authenticate the entire archive before extracting anything from it."""
    url = f"https://codeload.github.com/ansible-collections/{source.repo}/legacy.tar.gz/{source.commit}"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(16 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != source.sha256:
        raise SystemExit(f"Source digest mismatch for {source.repo} at {source.commit}")
    directory = scratch / source.repo
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(directory, filter="data")
    (tree,) = directory.iterdir()
    return tree


def common_release(scratch: Path) -> Path:
    """Use the published collection, preserving its upstream digest."""
    target = scratch / "richard_lynch-common-1.2.0.tar.gz"
    url = "https://github.com/code-is-magic/ansible-collection-common/releases/download/v1.2.0/"
    with urllib.request.urlopen(url + target.name, timeout=60) as response:
        data = response.read(16 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != "65c2b54f9629b90ef714aca8f3eb947529463fb25c9d2d5bfc247b4cb88bcf94":
        raise SystemExit("Collection digest mismatch for richard_lynch.common")
    target.write_bytes(data)
    return target


def main() -> None:
    # Limit cleanup to the devcontainer's own dedicated scratch directory.
    workspace = Path.home() / ".cache" / "ansible-network-check"
    if os.environ.get("ANSIBLE_WORKSPACE") != str(workspace):
        raise SystemExit("Use make ansible-stage with this checkout's collection workspace")
    if workspace.is_symlink() or (workspace.exists() and not (workspace / ".staged").is_file()):
        raise SystemExit(f"Refusing to replace an unmanaged directory: {workspace}")
    dependencies = yaml.safe_load((ROOT / "galaxy.yml").read_text())["dependencies"]
    wanted = [f"{name}:{constraint}" for name, constraint in dependencies.items()]
    with tempfile.TemporaryDirectory() as tmp:
        sources = [str(source_tree(source, Path(tmp))) for source in SOURCES]
        sources.append(str(common_release(Path(tmp))))
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True, mode=0o700)
        (workspace / ".staged").touch()
        install = ["ansible-galaxy", "collection", "install", "--offline", "-p", str(workspace)]
        # Install all sources together for transitive resolution, then confirm
        # the collection's original ranges against the isolated installation.
        subprocess.run([*install, *sources], check=True)
        if wanted:
            subprocess.run([*install, *wanted], check=True)


if __name__ == "__main__":
    main()
