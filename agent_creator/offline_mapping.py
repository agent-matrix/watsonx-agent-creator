"""Offline configuration mapping, deliberately independent of generator and IBM imports."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

REVISION = "sha256:18bfec6295e870d71f3e73a8a8d6f27156be28c8610d075c358682f7a2d48cb1"
READERS = {"pdf_reader": ("knowledge_search", "policy.read"), "sql_query": ("query_table", "tickets.read")}
ENV_NAMES = ["AGENT_LLM_BASE_URL", "AGENT_LLM_MODEL", "AGENT_LLM_API_KEY"]
PROVIDER_NAMES = {"endpoint": "WATSONX_URL", "api_key": "WATSONX_APIKEY", "project": "PROJECT_ID"}


@dataclass(frozen=True)
class OwnerReview:
    """Independent version selection, never loaded from candidate files."""

    tenant: str
    version: int
    model: str
    spec_hash: str
    archive_digest: str
    manifest_digest: str
    base_commit: str
    locks: dict[str, str]


class Unsupported(ValueError):
    def __init__(self, fields):
        self.fields = sorted(set(fields))
        super().__init__("Missing or incompatible mappings for " + ", ".join(self.fields))


def _digest(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load(solution, files, scope, owner, provider):
    errors = []
    expected = {"version", "spec_hash", "archive_digest", "manifest_digest", "base_commit",
                "solution_revision", "allowed_files", "acceptance_ids", "environment_names", "locks"}
    if set(scope) != expected:
        errors.append("handoff fields")
    if provider != PROVIDER_NAMES:
        errors.append("provider reference names")
    if any(scope.get(k) != getattr(owner, k) for k in (
        "version", "spec_hash", "archive_digest", "manifest_digest", "base_commit", "locks"
    )):
        errors.append("review binding")
    if type(owner.version) is not int or type(scope["version"]) is not int or owner.version < 1:
        errors.append("agent version")
    if (not re.fullmatch(r"[a-f0-9]{40}", owner.base_commit)
            or not re.fullmatch(r"[a-z0-9-]+/[A-Za-z0-9._-]+", owner.model)
            or not all(re.fullmatch("sha256:[a-f0-9]{64}", digest)
                       for digest in (owner.spec_hash, owner.manifest_digest, owner.archive_digest))):
        errors.append("model or revision")
    if set(owner.locks) != {"Dockerfile", "requirements.txt", "constraints.txt"} or any(
        _digest(files[key]) != digest for key, digest in owner.locks.items()
    ):
        errors.append("runtime locks")
    body = {k: v for k, v in solution.items() if k != "approval"}
    revision = _digest(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    if (revision != REVISION or scope["solution_revision"] != REVISION
            or solution["approval"] != {"revision": REVISION, "ref": "fixture:support-001"}):
        errors.append("approved solution")
    if (solution["data_boundary"] != {"tenant_id": owner.tenant, "classification": "synthetic", "egress": "none"}
            or solution["allowed_files"] != scope["allowed_files"]):
        errors.append("tenant or file scope")
    if [case["id"] for case in solution["acceptance_cases"]] != scope["acceptance_ids"]:
        errors.append("acceptance IDs")
    tools = solution["tools"]
    if [tool["id"] for tool in tools] != list(READERS):
        errors.append("unsupported tool ID")
    if (solution["required_scopes"] != [v[1] for v in READERS.values()]
            or any(t["required_scopes"] != [READERS.get(t["id"], (None, None))[1]] for t in tools)):
        errors.append("tool scopes")

    manifest = json.loads(files["agent.manifest.json"])
    spec_text = files["src/support_assistant/agent.spec.json"]
    spec = json.loads(spec_text)
    if _digest(spec_text) != owner.spec_hash or manifest["spec_hash"] != owner.spec_hash:
        errors.append("spec hash")
    if spec["llm"]["model"] != owner.model or spec["llm"]["provider"] != "openai":
        errors.append("pinned model")
    if (spec["metadata"]["bundle_digest"] != owner.manifest_digest
            or spec["metadata"]["agent_version"] != str(owner.version)):
        errors.append("linked version")
    if spec["permissions"] != {"network": False, "external_write": False, "require_approval": []}:
        errors.append("runtime permissions")
    if (manifest["entrypoint"] != "python -m support_assistant"
            or manifest["tools"] != [{"id": k, "template": v[0]} for k, v in READERS.items()]
            or [(t["id"], t["template"]) for t in spec["tools"]] != [(k, v[0]) for k, v in READERS.items()]):
        errors.append("runtime or template")
    if (scope["environment_names"] != ENV_NAMES or manifest["tool_secrets"]
            or manifest["required_env"] + manifest["optional_env"] != ENV_NAMES):
        errors.append("environment names")
    if errors:
        raise Unsupported(errors)
    return {
        "schema": "matrix.watsonx.offline/v1", "deployment_authorized": False,
        "runtime": "python -m support_assistant", "agent_version": owner.version, "model_id": owner.model,
        "secret_references": PROVIDER_NAMES.copy(), "environment_names": ENV_NAMES.copy(),
        "tools": [{"id": key, "template": value[0], "scope": value[1]} for key, value in READERS.items()],
        "acceptance_ids": list(scope["acceptance_ids"]), "boundary": solution["data_boundary"].copy(),
        "references": {k: scope[k] for k in ("spec_hash", "solution_revision", "archive_digest",
                                            "manifest_digest", "base_commit")},
        "locks": dict(owner.locks),
    }


def map_reviewed(solution, files, scope, *, owner: OwnerReview, provider: dict) -> dict:
    try:
        return _load(solution, files, scope, owner, provider)
    except Unsupported:
        raise
    except (KeyError, AttributeError, IndexError, TypeError, ValueError):
        raise Unsupported(["incomplete input"]) from None
