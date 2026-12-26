"""Stub of the Kubernetes API and of Pubgrade, for `tests/updater.sh`.

Serves the pod list of one namespace over HTTPS, as the Kubernetes API does,
and records the reports that the updater sends to Pubgrade, over HTTP. Uses the
standard library only.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import sys
import threading

PODS_PATH = "/api/v1/namespaces/builds/pods"


def make_pod(name: str, phase: str) -> dict[str, object]:
    """Create a build pod as Pubgrade does.

    Args:
        name: Identifier of the build.
        phase: Phase of the pod.

    Returns:
        The pod, as in responses of the Kubernetes API.
    """
    env = {"REPOSITORYID": "repo", "BUILDNAME": name, "ACCESSTOKEN": f"token-{name}"}
    return {
        "metadata": {"name": name, "namespace": "builds"},
        "spec": {
            "containers": [
                {
                    "name": "build",
                    "env": [{"name": key, "value": env[key]} for key in env],
                }
            ]
        },
        "status": {"phase": phase},
    }


class Handler(BaseHTTPRequestHandler):
    """Common parts of both stubs."""

    directory: Path

    def respond(self, status: int, content: object) -> None:
        """Send a JSON response.

        Args:
            status: HTTP status code.
            content: Content of the body.
        """
        body = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Kubernetes(Handler):
    """The Kubernetes API, which wants the service account's token."""

    def do_GET(self) -> None:
        """List the pods: one build that succeeded, and one that still runs."""
        token = (self.directory / "token").read_text(encoding="utf-8")
        # The scheme is case-insensitive; the Kubernetes client sends `bearer`
        scheme, _, credentials = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or credentials != token:
            self.respond(401, {"message": "Unauthorized"})
        elif self.path.partition("?")[0] != PODS_PATH:
            self.respond(404, {"message": "Not found"})
        else:
            pods = [make_pod("done", "Succeeded"), make_pod("running", "Running")]
            self.respond(200, {"kind": "PodList", "apiVersion": "v1", "items": pods})


class Pubgrade(Handler):
    """Pubgrade, which records each report as a line of `reports`."""

    def do_PUT(self) -> None:
        """Record the path, access token and body of a report."""
        body = self.rfile.read(int(self.headers["Content-Length"]))
        report = {
            "path": self.path,
            "token": self.headers["X-Project-Access-Token"],
            "body": json.loads(body),
        }
        with (self.directory / "reports").open("a", encoding="utf-8") as file:
            file.write(json.dumps(report) + "\n")
        self.respond(200, {"id": report["body"]["id"]})


def main(directory: Path) -> None:
    """Serve both stubs on free ports of localhost until stopped.

    Args:
        directory: Has the service account's `token` and the certificate
            (`ca.crt`, `tls.key`) of the Kubernetes API; gets the ports of the
            Kubernetes API and of Pubgrade (`ports`) and the `reports`.
    """
    Handler.directory = directory
    kubernetes = ThreadingHTTPServer(("127.0.0.1", 0), Kubernetes)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(directory / "ca.crt", directory / "tls.key")
    kubernetes.socket = context.wrap_socket(kubernetes.socket, server_side=True)
    pubgrade = ThreadingHTTPServer(("127.0.0.1", 0), Pubgrade)
    threading.Thread(target=kubernetes.serve_forever, daemon=True).start()
    # Renamed when complete, as the caller waits for the file
    ports = directory / "ports.tmp"
    ports.write_text(
        f"{kubernetes.server_port} {pubgrade.server_port}\n", encoding="utf-8"
    )
    ports.rename(directory / "ports")
    pubgrade.serve_forever()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
