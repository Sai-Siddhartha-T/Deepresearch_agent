import asyncio

from research.critic import review_report, saved_analysis


def test_private_hybrid_review_links_opposing_passages(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Local passages must stay local")

    monkeypatch.setattr("research.critic.ResearchLLM", forbidden)
    a, b = "Cobalt trial produced 90 tonnes.", "Cobalt trial produced 70 tonnes."
    findings = [{"claim": c, "verified": True, "quote": c, "source_ids": [i]}
                for c, i in [(a, "S1"), (b, "S2")]]
    sources = [{"id": "S1", "document_id": "file"}, {"id": "S2"}]
    analysis = asyncio.run(review_report(f"- {a}\n\n- {b}", findings, sources, "hybrid"))
    assert [r["line"] for r in analysis["reviews"]] == [1, 3]
    assert analysis["reviews"][0]["opposingSources"] == ["S2"]
    assert analysis["delta"][0]["kind"] == "contradicts"
    assert saved_analysis({"analysis": analysis}) == {"analysis": analysis}

def test_model_critic_can_downgrade_a_cited_inference(monkeypatch):
    from research.critic import Verdict

    class Critic:
        def __init__(self, **kwargs):
            pass

        def _agent(self, *args):
            return self

        async def _run(self, agent, prompt):
            assert "Production rose" in prompt
            return [Verdict(claimId="C1", status="weak",
                            criticNote="The passage does not establish causation.")]

    monkeypatch.setattr("research.critic.ResearchLLM", Critic)
    report = asyncio.run(review_report("- Training caused growth.", [
        {"claim": "Training caused growth.", "quote": "Production rose", "verified": True,
         "source_ids": ["S1"]}], [{"id": "S1", "content": "Production rose"}], "web"))
    assert report["provider"] == "model critic"
    assert report["reviews"][0]["status"] == "weak"
    assert report["delta"] is None
