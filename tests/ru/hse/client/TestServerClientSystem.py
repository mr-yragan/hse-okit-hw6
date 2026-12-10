import os
import threading
import time
from pathlib import Path
from random import randint
from subprocess import PIPE, Popen

import pytest
import requests

from ru.hse.client.Client import Client


def _wait_server_ready(process: Popen, url: str, timeout_s: float = 20.0) -> None:
    ready_event = threading.Event()
    output_lines: list[str] = []

    def _drain(stream) -> None:
        if stream is None:
            return
        for line in stream:
            output_lines.append(line.rstrip())
            if "Server is running on" in line:
                ready_event.set()

    for stream in (process.stdout, process.stderr):
        t = threading.Thread(target=_drain, args=(stream,), daemon=True)
        t.start()

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if process.poll() is not None:
            logs = "\n".join(output_lines[-20:])
            raise RuntimeError(
                f"Server exited early with code {process.returncode}:\n{logs}"
            )
        if ready_event.is_set():
            try:
                resp = requests.get(url, timeout=1.0)
                if resp.status_code == 200:
                    return
            except requests.RequestException:
                pass
        time.sleep(0.1)

    logs = "\n".join(output_lines[-20:])
    raise RuntimeError(
        f"Server did not become ready at {url} within {timeout_s}s:\n{logs}"
    )


class TestServerClientSystem:
    @pytest.fixture(scope="module", autouse=True)
    def server_for_tests(self):
        server_url = os.getenv("SERVER_URL")
        if server_url:
            yield "external-server"
            return

        project_root = Path(__file__).resolve().parents[4]
        server_dir = project_root / "server"
        jar_path = server_dir / "HomeTask04Java.jar"

        process = Popen(
            ["java", "-jar", jar_path.name],
            cwd=str(server_dir),
            stdin=PIPE,
            stdout=PIPE,
            stderr=PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        _wait_server_ready(process, "http://localhost:7000", timeout_s=20.0)

        yield "local-server"

        try:
            if process.stdin:
                process.stdin.write("stop\n")
                process.stdin.flush()
        except Exception:
            pass

        try:
            process.wait(timeout=5)
        except Exception:
            try:
                process.terminate()
                process.wait(timeout=3)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass

    def setup_method(self):
        self.client = Client(os.getenv("SERVER_URL", "http://localhost:7000"), None)

    def test_client_register_success(self):
        # arrange
        rand_value = randint(0, 2000)
        login = f"loginRegisterCorrect_{rand_value}"

        # act
        account = self.client.register(login, "somePassword")

        # assert
        assert account is not None
        assert account.active_session is not None

        self.client.logout(account)

    def test_client_login_success(self):
        # arrange
        rand_value = randint(0, 2000)
        login = f"loginCorrectForRelogin_{rand_value}"
        account = self.client.register(login, "somePassword")
        self.client.logout(account)

        # act
        account = self.client.login(login, "somePassword")

        # assert
        assert account is not None
        assert account.active_session is not None

        self.client.logout(account)
