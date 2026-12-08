"""The Copilot package is not validated by the Microsoft toolkit here, so check what can be checked offline:
files parse, cross-references resolve, every plugin function is an OpenAPI operation, and the one
irreversible function has a confirmation card and its own narrower scope."""

from __future__ import annotations

import json
import re

from .conftest import ROOT

CP = ROOT / "copilot"


def test_manifest_agent_and_plugin_reference_existing_files():
    manifest = json.loads((CP / "manifest.json").read_text(encoding="utf-8"))
    agent_file = manifest["copilotAgents"]["declarativeAgents"][0]["file"]
    agent = json.loads((CP / agent_file).read_text(encoding="utf-8"))
    assert (CP / "instruction.txt").exists() and "instruction.txt" in agent["instructions"]
    plugin = json.loads((CP / agent["actions"][0]["file"]).read_text(encoding="utf-8"))
    assert (CP / plugin["runtimes"][0]["spec"]["url"]).exists()


def test_every_plugin_function_is_an_openapi_operation():
    plugin = json.loads((CP / "ai-plugin.json").read_text(encoding="utf-8"))
    names = {f["name"] for f in plugin["functions"]}
    assert names == set(plugin["runtimes"][0]["run_for_functions"])
    text = (CP / "openapi.yaml").read_text(encoding="utf-8")
    assert names == set(re.findall(r"operationId: (\w+)", text))


def test_irreversible_action_needs_confirmation_and_its_own_scope():
    plugin = json.loads((CP / "ai-plugin.json").read_text(encoding="utf-8"))
    decide = next(f for f in plugin["functions"] if f["name"] == "decideApproval")
    assert decide["capabilities"]["confirmation"]["type"] == "AdaptiveCard"
    text = (CP / "openapi.yaml").read_text(encoding="utf-8")
    block = text.split("operationId: decideApproval", 1)[1].split("requestBody", 1)[0]
    assert "Approvals.Decide" in block
