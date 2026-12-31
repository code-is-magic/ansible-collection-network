# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the real traefik_route_file role against a stand-in for Traefik's API."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import yaml

NAME = "traefik_route_file"
SOURCE = Path(__file__).resolve().parents[1] / "roles" / NAME
OLD, NEW = "http://old.example.com:8080", "http://new.example.com:8080"


def route(url):
    return {
        "http": {
            "routers": {"app": {"rule": "Host(`app.example.com`)", "service": "app", "tls": {}}},
            "services": {"app": {"loadBalancer": {"servers": [{"url": url}], "passHostHeader": True}}},
        }
    }


class Proxy(BaseHTTPRequestHandler):
    """Answers as Traefik does, from the route file as it is now, or with the old address if it is deaf."""

    file: Path
    deaf = False

    def do_GET(self):
        url = OLD
        if not self.deaf:
            services = yaml.safe_load(self.file.read_text())["http"]["services"]
            url = services["app"]["loadBalancer"]["servers"][0]["url"]
        found = self.path == "/api/http/services/app@file"
        body = {"loadBalancer": {"servers": [{"url": url}]}, "status": "enabled"} if found else {}
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_args):
        pass


def expect(condition, message):
    if not condition:
        raise SystemExit(f"{NAME}: {message}")


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copytree(SOURCE, root / "roles" / NAME)
        routes = root / "dynamic"
        routes.mkdir()
        file, other = routes / "app.yml", routes / "other.yml"
        before = "# written by another tool\n" + yaml.safe_dump(route(OLD))
        file.write_text(before)
        other.write_text("http: {}\n")
        Proxy.file = file
        server = HTTPServer(("127.0.0.1", 0), Proxy)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def run(url, *args):
            """The role's exit code, and whether it reported a change."""
            play = {
                "hosts": "localhost",
                "connection": "local",
                "gather_facts": False,
                "tasks": [{"ansible.builtin.include_role": {"name": NAME}}],
                "vars": {
                    "traefik_route_file_name": "app.yml",
                    "traefik_route_file_dir": str(routes),
                    "traefik_route_file_api_url": f"http://127.0.0.1:{server.server_port}",
                    "traefik_route_file_retries": 1,
                    "traefik_route_file_content": route(url),
                },
            }
            (root / "test.yml").write_text(yaml.safe_dump([play]))
            env = {"PATH": os.environ["PATH"], "HOME": directory, "LANG": "C.UTF-8"}
            argv = ["ansible-playbook", "test.yml", *args]
            done = subprocess.run(argv, env=env, cwd=root, capture_output=True, text=True, check=False)
            print(done.stdout, done.stderr)
            return done.returncode, "changed=0" not in done.stdout

        expect(run(OLD) == (0, False), "a file that means the same must stay")
        expect(run(NEW, "--check", "--diff") == (0, True), "a preview must report the difference")
        expect(file.read_text() == before, "neither run may write")

        expect(run(NEW) == (0, True), "a new address must be written")
        expect(yaml.safe_load(file.read_text()) == route(NEW), "the file must hold the new route")
        kept = [each for each in routes.iterdir() if each not in (file, other)]
        expect(len(kept) == 1 and kept[0].read_text() == before, "the previous file must be kept")
        expect(kept[0].suffix not in (".yml", ".yaml", ".toml"), "Traefik must not load the old file")
        expect(other.read_text() == "http: {}\n", "another file must stay")
        expect(run(NEW) == (0, False), "a second run must change nothing")

        expect(run(OLD) == (0, True), "the way back must be written")
        Proxy.deaf = True
        expect(run(NEW)[0] != 0, "a proxy that keeps the old address must fail the run")


if __name__ == "__main__":
    main()
