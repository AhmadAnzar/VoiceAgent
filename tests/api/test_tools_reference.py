"""docs/agent-tools.md is generated from the tools workflow; it must not be stale."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("tools_reference", ROOT / "n8n" / "generators" / "tools_reference.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


def test_reference_is_up_to_date():
    committed = (ROOT / "docs" / "agent-tools.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == gen.render(), "run: python n8n/generators/tools_reference.py"


def test_every_tool_is_documented_with_its_parameters():
    names = {t["name"] for t in gen.tools()}
    workflow = json.loads((ROOT / "n8n" / "workflows" / "clinic_tools.json").read_text(encoding="utf-8"))
    expected = {n["name"] for n in workflow["nodes"] if n["type"].endswith(("postgresTool", "vectorStorePGVector"))}
    assert names == expected
    for tool in gen.tools():
        assert tool["description"].strip(), f"{tool['name']} has no description"
        assert tool["params"], f"{tool['name']}: no parameters found, did the $fromAI format change?"


def test_postgres_tool_parameters_match_their_query_placeholders():
    """A tool with N placeholders ($1..$N) in its SQL must expose exactly N parameters."""
    import re

    workflow = json.loads((ROOT / "n8n" / "workflows" / "clinic_tools.json").read_text(encoding="utf-8"))
    by_name = {t["name"]: t for t in gen.tools()}
    for node in workflow["nodes"]:
        if node["type"].endswith("postgresTool"):
            placeholders = {int(x) for x in re.findall(r"\$(\d+)", node["parameters"]["query"])}
            assert placeholders == set(range(1, len(by_name[node["name"]]["params"]) + 1)), node["name"]
