"""The process behind the Run button, answered the way the composer does."""

import json
import os
import socket
import subprocess
import sys
import threading

from talkpipe.app.composer.runner import CHANNEL_VARIABLE, run_command


def test_prompt_asks_the_composer_for_its_lines(tmp_path):
    script = tmp_path / "workflow.script"
    script.write_text("INPUT FROM prompt | print", encoding="utf-8")
    server = socket.create_server(("127.0.0.1", 0))
    asked = []

    def composer():
        lines = [{"value": "first"}, {"value": "second"}, {"cancelled": True}]
        connection, _ = server.accept()
        with connection, connection.makefile("rwb") as f:
            for line in f:
                message = json.loads(line)
                if message["op"] == "hello":
                    answer = {"op": "welcome", "widgets": ["line"]}
                else:
                    asked.append(message["widget"])
                    answer = {"op": "reply", "id": message["id"], **lines.pop(0)}
                f.write(json.dumps(answer).encode() + b"\n")
                f.flush()

    threading.Thread(target=composer, daemon=True).start()
    address = f"127.0.0.1:{server.getsockname()[1]}:token"
    result = subprocess.run(
        [sys.executable, *run_command(str(script), stdin=False)],
        stdin=subprocess.DEVNULL,  # no terminal, as under the composer
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, CHANNEL_VARIABLE: address},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["first", "second"]
    assert asked == ["line", "line", "line"]
