"""chatterlang_serve's browser assets are packaged and served by the server itself."""

import json
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from talkpipe.app import chatterlang_serve
from talkpipe.app.server_common import STATIC_DIR


def test_serve_static_assets_served():
    client = TestClient(chatterlang_serve.ChatterlangServer().app)
    for path, content_type in [
        ("/static/serve/common.js", "javascript"),
        ("/static/serve/stream.js", "javascript"),
        ("/static/serve/index.js", "javascript"),
        ("/static/serve/stream.css", "text/css"),
        ("/static/serve/index.css", "text/css"),
        ("/static/serve/vendor/marked.min.js", "javascript"),
        ("/static/serve/vendor/purify.min.js", "javascript"),
    ]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert content_type in response.headers["content-type"], path


def test_vendored_markdown_libraries_are_real_and_licensed():
    """Guard against placeholder files: the real bundles are tens of KB and
    announce themselves, and their licenses ship alongside."""
    vendor = STATIC_DIR / "serve" / "vendor"
    marked = (vendor / "marked.min.js").read_text(encoding="utf-8")
    purify = (vendor / "purify.min.js").read_text(encoding="utf-8")
    assert len(marked) > 20_000
    assert "marked" in marked[:200]
    assert len(purify) > 20_000
    assert "DOMPurify" in purify[:200]
    licenses = (vendor / "LICENSES.txt").read_text(encoding="utf-8")
    assert "MIT" in licenses
    assert "Apache" in licenses


def test_templates_are_packaged():
    for name in ("stream.html", "index.html"):
        template = chatterlang_serve.TEMPLATE_DIR / name
        assert template.is_file(), name
        assert "cdn.jsdelivr.net" not in template.read_text(encoding="utf-8")


_COLLECT_FORM_DATA_HARNESS = """
const fs = require("fs");
const vm = require("vm");
const fields = JSON.parse(process.argv[2]);
const elements = {};
for (const f of fields) elements[f.name] = f;
const form = {
  elements,
  querySelectorAll: (sel) =>
    sel === 'input[type="checkbox"][name]'
      ? fields.filter((f) => f.type === "checkbox")
      : [],
};
class FormData {
  constructor(form) { this.form = form; }
  *entries() {
    for (const f of fields) {
      if (f.type === "checkbox" && !f.checked) continue;
      yield [f.name, f.type === "checkbox" ? "on" : f.value];
    }
  }
}
const window = {};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), { window, FormData });
process.stdout.write(JSON.stringify(window.TalkpipeServe.collectFormData(form)));
"""


def _collect_form_data(fields):
    """Run common.js's collectFormData under Node against a stub form."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [
            node,
            "-e",
            _COLLECT_FORM_DATA_HARNESS,
            str(STATIC_DIR / "serve" / "common.js"),
            json.dumps(fields),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def test_collect_form_data_sends_unchecked_checkbox_as_false():
    data = _collect_form_data(
        [
            {"name": "topic", "type": "text", "value": "pipelines"},
            {"name": "word_count", "type": "number", "value": "500"},
            {"name": "include_citations", "type": "checkbox", "checked": False},
            {"name": "apiKey", "type": "password", "value": "secret"},
        ]
    )
    assert data == {"topic": "pipelines", "word_count": 500, "include_citations": False}


def test_collect_form_data_sends_checked_checkbox_as_true():
    data = _collect_form_data(
        [{"name": "include_citations", "type": "checkbox", "checked": True}]
    )
    assert data == {"include_citations": True}
