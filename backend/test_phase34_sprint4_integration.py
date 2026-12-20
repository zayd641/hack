from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid

BASE = os.getenv("FVR_API_BASE", "http://127.0.0.1:8777")
OWNER = "sprint4-founder"
OTHER = "sprint4-other"


def call(method, path, body=None, identity=OWNER, headers=None):
    request_headers = {"X-Request-ID": "sprint4-" + uuid.uuid4().hex}
    if identity is not None:
        request_headers["X-Dev-Identity"] = identity
    if headers:
        request_headers.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    if data:
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        return error.code, json.loads(raw) if raw else None


def expect(label, status, allowed):
    assert status in allowed, (label, status)
    print(f"{label}: {status}")


def main():
    status, _ = call("GET", "/healthz")
    expect("health", status, {200})
    status, project = call("POST", "/v1/projects", {
        "idea": "Sprint 4 semantic integration test",
        "target_customer": "Student founders",
        "decision_to_validate": "Will founders review evidence before building?",
        "market_context": "Controlled Sprint 4 regression",
        "mode": "fixture",
    })
    expect("create", status, {201})
    project_id = project["project_id"]
    status, _ = call("POST", f"/v1/projects/{project_id}/sources", {
        "title": "Controlled Sprint 4 interviews",
        "text": "Three founders described scattered research notes and no paid validation workflow.",
    })
    expect("source", status, {201})
    status, job = call("POST", f"/v1/projects/{project_id}/analysis-jobs", {"mode": "fixture"}, headers={"Idempotency-Key": "sprint4-" + uuid.uuid4().hex})
    expect("job-create", status, {202})
    for _ in range(80):
        status, job = call("GET", f"/v1/jobs/{job['job_id']}")
        if job["status"] in {"succeeded", "failed"}:
            break
        time.sleep(0.15)
    assert job["status"] == "succeeded", job
    status, assumptions = call("GET", f"/v1/projects/{project_id}/assumptions")
    expect("assumptions", status, {200})
    status, _ = call("POST", f"/v1/projects/{project_id}/checkpoints/assumptions", {"decisions": [{"assumption_id": assumptions[0]["assumption_id"], "action": "accepted"}]})
    expect("checkpoint-1", status, {200})
    status, experiments = call("GET", f"/v1/projects/{project_id}/experiments")
    expect("experiments", status, {200})
    status, findings = call("GET", f"/v1/projects/{project_id}/red-team-findings")
    expect("red-team-findings", status, {200})
    status, analyses = call("GET", f"/v1/projects/{project_id}/adversarial-analysis")
    expect("adversarial-analysis", status, {200})
    finding = findings[0]
    analysis = analyses[0]
    assert finding["provenance"] == "fixture-deterministic"
    assert finding["finding_origin"] == "fixture-generated"
    assert finding["evidence_basis"] == "direct evidence"
    assert finding["assumption_relationship"] == "supporting"
    assert finding["validation_status"] == "not independently validated"
    assert finding["structural_validation_status"] == "structurally validated"
    assert finding["evidence_references"][0]["exact_excerpt"]
    assert analysis["provenance"] == "hypothetical"
    assert analysis["finding_origin"] == "unknown"
    assert analysis["evidence_basis"] == "hypothesis"
    assert analysis["assumption_relationship"] == "insufficient"
    assert analysis["validation_status"] == "not independently validated"
    print("semantic-dimensions: valid")
    status, _ = call("GET", f"/v1/projects/{project_id}/red-team-findings", identity=OTHER)
    expect("cross-owner-findings", status, {404})
    status, checkpoint = call("POST", f"/v1/projects/{project_id}/checkpoints/experiment", {"experiment_id": experiments[0]["experiment_id"], "action": "approved"})
    expect("checkpoint-2", status, {200})
    status, brief = call("GET", f"/v1/projects/{project_id}/decision-brief")
    expect("decision-brief", status, {200})
    assert len(brief["content"]) > 100
    result = {
        "project_id": project_id,
        "finding_origin": finding["finding_origin"],
        "finding_evidence_basis": finding["evidence_basis"],
        "finding_assumption_relationship": finding["assumption_relationship"],
        "finding_validation_status": finding["validation_status"],
        "analysis_origin": analysis["finding_origin"],
        "analysis_evidence_basis": analysis["evidence_basis"],
        "analysis_assumption_relationship": analysis["assumption_relationship"],
        "evidence_reference_count": len(finding["evidence_references"]),
        "final_status": checkpoint["status"],
        "brief_chars": len(brief["content"]),
    }
    with open("phase34_sprint4_integration_result.json", "w", encoding="utf-8") as output:
        json.dump(result, output, indent=2)
    print("PASS", json.dumps(result))


if __name__ == "__main__":
    main()
