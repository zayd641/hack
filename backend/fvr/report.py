from __future__ import annotations

from .models import Assumption, Evidence, Experiment, Finding, Session, Source


def build_decision_brief(session: Session, sources: list[Source], evidence: list[Evidence], assumptions: list[Assumption], findings: list[Finding], experiments: list[Experiment], adversarial=None) -> str:
    source_by_id = {s.source_id: s for s in sources}
    evidence_by_id = {e.evidence_id: e for e in evidence}
    lines = [
        "# Founder Validation Red Team decision brief",
        "",
        "> This brief records founder-reviewed reasoning. It does not prove market demand or replace founder judgment.",
        "",
        "## Business idea and target customer",
        f"- **Idea:** {session.idea}",
        f"- **Target customer:** {session.target_customer}",
        f"- **Decision being validated:** {session.decision_to_validate}",
        f"- **Mode:** {session.mode}",
        "",
        "## Founder-reviewed assumption ledger",
    ]
    for a in assumptions:
        lines.extend([f"### {a.category}: {a.statement}", f"- Founder decision: **{a.founder_decision}**", f"- Priority calculation: impact {a.impact} × uncertainty {a.uncertainty} = **{a.risk_score}**", f"- Evidence status: **{a.evidence_status}**", f"- Evidence gap: {a.missing_evidence or 'None recorded'}", ""])
    lines.append("## Source register")
    for s in sources:
        lines.extend([f"- **{s.page_title or s.url}** — {s.url}", f"  - Retrieved: {s.retrieval_date.isoformat()}; published: {s.publication_date or 'unknown'}", f"  - Publisher: {s.publisher or 'unknown'}; type: {s.source_type}; geographic relevance: {s.geographic_relevance}", f"  - Classification: {s.primary_or_secondary}; {s.promotional_or_empirical}; limitations: {s.known_limitations or 'unknown'}", f"  - Status: {s.extraction_status}; founder relevance flag: {s.user_relevance_flag}"])
    lines.extend(["", "## Supporting evidence", ""])
    for e in evidence:
        if e.relationship == "supporting":
            s = source_by_id.get(e.source_id)
            lines.append(f"- **[{e.evidence_id}] {s.page_title if s else 'Unknown source'}:** “{e.exact_excerpt}” — supports the claim: {e.related_business_claim}. Semantic support: {e.validation_status}.")
    lines.extend(["", "## Contradicting evidence", ""])
    for e in evidence:
        if e.relationship == "contradicting":
            s = source_by_id.get(e.source_id)
            lines.append(f"- **[{e.evidence_id}] {s.page_title if s else 'Unknown source'}:** “{e.exact_excerpt}” — contradicts or challenges the claim: {e.related_business_claim}. Semantic support: {e.validation_status}.")
    lines.extend(["", "## Red-team findings", ""])
    for f in findings:
        refs = ", ".join(str(i) for i in f.evidence_ids) or "none"
        lines.append(f"- **{f.finding_type}:** {f.statement} Evidence records: {refs}. Semantic assessment: {f.semantic_support_label}.")
    lines.extend(["", "## Adversarial assumption analysis", ""])
    for a in adversarial or []:
        lines.extend([f"- **Counterargument:** {a.strongest_counterargument}", f"  - Alternative explanation: {a.alternative_explanation}", f"  - Potential biases: {'; '.join(a.potential_biases)}", f"  - Falsifying evidence: {a.falsifying_evidence}", f"  - Missing information: {a.missing_information}", f"  - Practical experiment: {a.practical_experiment}", f"  - Founder assessment: {a.founder_assessment}"])
    lines.extend(["", "## Proposed experiments", ""])
    for e in experiments:
        lines.extend([f"### {e.proposed_activity}", f"- Objective: {e.objective}", f"- Target participant: {e.target_participant}", f"- Recruitment: {e.recruitment_approach}", f"- Execution steps: {'; '.join(e.execution_steps)}", f"- Validation question: {e.validation_question}", f"- Success signal: {e.success_signal}", f"- Failure signal: {e.failure_signal}", f"- Effort: {e.estimated_effort_minutes} minutes", f"- Potential biases: {'; '.join(e.potential_biases)}", f"- Result implication: {e.result_implication}", f"- Status: {e.human_approval_status}", ""])
    lines.extend(["## Unresolved questions", "", "- What do real target customers say about the problem’s priority?", "- What alternatives do they use today, and what would make them change?", "- What evidence would change the founder’s current decision?", "", "## What would change my mind?", "", "The founder should define a customer-observed signal that would move the decision from test to revise or stop. Public research alone does not establish willingness to pay.", "", "## Sources and limitations", "", "This report uses only the persisted source and evidence records from this session. Missing publication dates remain unknown. The fixture is synthetic and not population-level evidence. Retrieved web content may be promotional, geographically narrow, outdated, or unrepresentative. Citation integrity confirms record and excerpt lineage; it does not guarantee semantic truth."])
    return "\n".join(lines) + "\n"
