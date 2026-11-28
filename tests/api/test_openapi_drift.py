"""The API spec in docs/api/openapi.yaml must describe the endpoints that actually exist.

It is checked against the n8n workflow files (paths, methods, authentication) and the database
(the outcomes a call can have), so the documentation cannot drift from the system.
"""
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = yaml.safe_load((ROOT / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8"))


def webhooks() -> dict[str, dict]:
    """Every webhook the workflows expose: {path: {method, auth}}."""
    found = {}
    for f in sorted((ROOT / "n8n" / "workflows").glob("*.json")):
        for node in json.loads(f.read_text(encoding="utf-8"))["nodes"]:
            if node["type"].endswith(".webhook"):
                p = node["parameters"]
                found["/" + p["path"]] = {"method": p["httpMethod"].lower(), "auth": p.get("authentication")}
    return found


def test_spec_is_valid_openapi_shape():
    assert SPEC["openapi"].startswith("3.")
    for path, ops in SPEC["paths"].items():
        for method, op in ops.items():
            assert op.get("operationId"), f"{method} {path} has no operationId"
            assert op.get("summary"), f"{method} {path} has no summary"
            assert "200" in op["responses"], f"{method} {path} documents no success response"


def test_every_endpoint_is_documented_and_none_is_invented():
    real, documented = webhooks(), SPEC["paths"]
    assert set(documented) == set(real), (
        f"undocumented: {sorted(set(real) - set(documented))}; not real: {sorted(set(documented) - set(real))}"
    )


@pytest.mark.parametrize("path", sorted(webhooks()))
def test_method_matches(path):
    documented = [m for m in SPEC["paths"][path] if m in ("get", "post", "put", "delete", "patch")]
    assert documented == [webhooks()[path]["method"]]


def test_every_endpoint_requires_a_key():
    assert all(w["auth"] == "headerAuth" for w in webhooks().values()), "a webhook is open to anyone"
    default = SPEC.get("security")
    for path, ops in SPEC["paths"].items():
        for method, op in ops.items():
            assert op.get("security", default), f"{method} {path} does not document a key"
            assert "403" in op["responses"], f"{method} {path} does not document the 403"


def test_documented_outcomes_match_the_database():
    migration = (ROOT / "db" / "migrations" / "006_constraints.sql").read_text(encoding="utf-8")
    in_db = set(re.findall(r"'(\w+)'", re.search(r"calls_outcome_known CHECK \((.*?)\),\s*ADD", migration, re.S).group(1))) - {"IS", "NULL"}
    assert set(SPEC["components"]["schemas"]["Outcome"]["enum"]) == in_db


def test_dashboard_actions_document_the_fields_the_sql_reads():
    """Request fields in the spec must be the keys admin_api() reads from the request."""
    sql = (ROOT / "db" / "migrations" / "011_admin_api.sql").read_text(encoding="utf-8")
    read = {
        "/dashboard-slots": {"doctor_id", "date"},
        "/dashboard-book": {"doctor_id", "starts_at", "patient_name", "phone"},
        "/dashboard-cancel": {"appointment_id"},
        "/dashboard-block": {"doctor_id", "from", "to", "reason"},
        "/dashboard-unblock": {"id"},
        "/dashboard-callback-done": {"id"},
        "/dashboard-answer": {"id", "answer", "dismiss"},
    }
    for path, fields in read.items():
        for field in fields:
            assert f"a->>'{field}'" in sql, f"{field} is not read by admin_api"
        op = SPEC["paths"][path]
        if "post" in op:
            props = set(op["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"])
        else:
            props = {p["name"] for p in op["get"]["parameters"]}
        assert props == fields, f"{path}: spec has {sorted(props)}, SQL reads {sorted(fields)}"
