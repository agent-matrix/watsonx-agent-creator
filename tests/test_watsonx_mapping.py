import json
import os
import socket
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from agent_creator.offline_mapping import PROVIDER_NAMES, OwnerReview, Unsupported, map_reviewed


def test_mapping_import_stays_offline():
    assert "agent_creator.generator" not in sys.modules
    assert "ibm_watsonx_ai" not in sys.modules


@pytest.fixture
def paired(monkeypatch):
    if not os.getenv("MATRIX_FIXTURES"):
        pytest.skip("requires reviewed solution pipeline")
    model = "ibm/granite-13b-instruct-v2"
    base = "c" * 40
    roots = Path(os.environ["MATRIX_FIXTURES"])
    root = roots / "definitions"
    monkeypatch.syspath_prepend(str(root / "tools"))
    monkeypatch.syspath_prepend(str(roots / "builder/services/api"))
    from matrix_designer.support import OUTCOMES, SupportBrief, draft, reviewed_export
    from solution_manifest import load_solution

    brief = SupportBrief("support-assistant", OUTCOMES, "tenant-example", "none", "support-v1", "fixture-reader", 0)
    example = load_solution(root / "examples/schemas/valid/solution-manifest-v1.json")
    row = draft(brief, example)
    review = {"design_digest": row["bundle"]["provenance"]["design_digest"], "solution": {
        "solution_id": "support-assistant", "decision": "approved", "ref": "fixture:support-001",
        "revision": "sha256:18bfec6295e870d71f3e73a8a8d6f27156be28c8610d075c358682f7a2d48cb1",
    }}
    export = reviewed_export(row, review=review)
    from app.services.support_bundle import build
    artifact = build(export, review=review, at="2030-01-01T00:00:00Z", signature_ref="fixture:detached-01")
    from agent_generator.application.solution_export import READERS, Review, preview, export_project
    from agent_generator.application.runtime_project import spec_hash
    operator = Review("one", "tenant-example", 1, model, **artifact.reference, base_commit=base, readers=READERS)
    kwargs = dict(owner="one", review=operator, version=1, model=model)
    digest = spec_hash(preview(artifact, **kwargs))
    files, scope = export_project(artifact, **kwargs, approved_spec_hash=digest)
    owner = OwnerReview("tenant-example", 1, model, digest, **artifact.reference,
                        base_commit=base, locks=scope["locks"].copy())
    fake = Mock(side_effect=AssertionError("network or API client forbidden"))
    monkeypatch.setitem(sys.modules, "ibm_watsonx_ai", type("FakeSDK", (), {"APIClient": fake}))
    monkeypatch.setattr(socket.socket, "connect", fake)
    yield example, files, scope, owner
    fake.assert_not_called()


def test_round_trip_exact_solution(paired):
    solution, files, scope, owner = paired
    result = map_reviewed(solution, files, scope, owner=owner, provider=PROVIDER_NAMES)
    raw = json.dumps(result, sort_keys=True)
    assert json.loads(raw) == result
    assert result["references"] == {k: scope[k] for k in result["references"]}
    assert result["locks"] == scope["locks"]
    assert result["deployment_authorized"] is False
    assert result["acceptance_ids"] == ["policy-citation", "ticket-summary"]
    assert [t["scope"] for t in result["tools"]] == ["policy.read", "tickets.read"]
    assert result["model_id"] == owner.model
    assert result["secret_references"] == PROVIDER_NAMES and "https://" not in raw
    assert "agent_creator.generator" not in sys.modules


@pytest.mark.parametrize("change", ["write", "tool", "model", "provider", "tenant", "field", "lock", "hash", "case"])
def test_mapping_drift(paired, change):
    solution, files, scope, owner = paired
    refs = PROVIDER_NAMES.copy()
    if change == "write":
        solution["tools"][0]["required_scopes"].append("tickets.write")
    if change == "tool":
        solution["tools"][1]["id"] = "send"
    if change == "model":
        owner = replace(owner, model="other/model")
    if change == "provider":
        del refs["project"]
    if change == "tenant":
        owner = replace(owner, tenant="other")
    if change == "field":
        scope["deploy"] = True
    if change == "lock":
        files["constraints.txt"] += "drift"
    if change == "hash":
        scope["spec_hash"] = "sha256:" + "d" * 64
    if change == "case":
        scope["acceptance_ids"].pop()
    with pytest.raises(Unsupported) as exc:
        map_reviewed(solution, files, scope, owner=owner, provider=refs)
    assert exc.value.fields
    if change == "tool":
        assert "unsupported tool ID" in exc.value.fields
