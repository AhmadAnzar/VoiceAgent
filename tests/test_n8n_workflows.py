"""Structural and security rules that every n8n workflow in the repo must satisfy."""

import importlib.util
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / "n8n" / "workflows").glob("*.json"))
CREDENTIALS = {c["id"] for c in json.loads((ROOT / "n8n" / "credentials.example.json").read_text(encoding="utf-8"))}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def triggers(wf, node_type):
    return [n for n in wf["nodes"] if n["type"] == node_type]


def test_there_are_workflows_to_check():
    assert len(WORKFLOWS) >= 8


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_is_well_formed(path):
    wf = load(path)
    assert wf["id"] and wf["name"], "a workflow needs a stable id and a name"
    names = [n["name"] for n in wf["nodes"]]
    assert len(names) == len(set(names)), "node names must be unique"
    ids = [n["id"] for n in wf["nodes"]]
    assert len(ids) == len(set(ids)), "node ids must be unique"
    for source, kinds in wf["connections"].items():
        assert source in names, f"connection from unknown node {source!r}"
        for outputs in kinds.values():
            for branch in outputs:
                for link in branch:
                    assert link["node"] in names, f"{source!r} connects to unknown node {link['node']!r}"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_webhook_requires_authentication(path):
    for node in triggers(load(path), "n8n-nodes-base.webhook"):
        auth = node["parameters"].get("authentication", "none")
        assert auth != "none", f"{path.name}: webhook {node['name']!r} is open to anyone"
        assert node.get("credentials"), f"{path.name}: webhook {node['name']!r} names no credential"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_mcp_endpoint_requires_a_bearer_token(path):
    for node in triggers(load(path), "@n8n/n8n-nodes-langchain.mcpTrigger"):
        assert node["parameters"].get("authentication") == "bearerAuth", f"{path.name}: the MCP server is not protected"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_credentials_used_are_documented_in_the_example_file(path):
    for node in load(path)["nodes"]:
        for ref in (node.get("credentials") or {}).values():
            assert ref["id"] in CREDENTIALS, f"{path.name}: {node['name']!r} uses credential {ref['id']!r} that credentials.example.json does not list"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_secrets_are_hardcoded(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"Bearer [A-Za-z0-9_\-]{20,}", text), "a bearer token is written into the workflow"
    assert not re.search(r"gsk_[A-Za-z0-9]{10,}|[0-9]{8,10}:[A-Za-z0-9_-]{35}", text), "an API key is written into the workflow"


def test_webhook_paths_are_unique_across_workflows():
    seen = {}
    for path in WORKFLOWS:
        for node in triggers(load(path), "n8n-nodes-base.webhook"):
            key = (node["parameters"]["httpMethod"], node["parameters"]["path"])
            assert key not in seen, f"{key} is used by both {seen[key]} and {path.name}"
            seen[key] = path.name


def test_workflow_ids_are_unique():
    ids = [load(p)["id"] for p in WORKFLOWS]
    assert len(ids) == len(set(ids))


def test_the_generator_output_matches_the_committed_dashboard_actions_workflow():
    spec = importlib.util.spec_from_file_location("gen", ROOT / "n8n" / "generators" / "dashboard_actions.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    committed = load(ROOT / "n8n" / "workflows" / "dashboard_actions.json")
    assert gen.build() == committed, "run: python n8n/generators/dashboard_actions.py"
