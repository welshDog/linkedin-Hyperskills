from src.brand_memory import BrandProfile
from src.claim_safety import ClaimSafetyChecker
from src.content_score import DraftScorer
from src.multipost_architecture import build_default_orchestrator
from src.platforms import DiscordAdapter, PlatformAdapter, PlatformResult, PublishRequest
from src.publisher import PublishOrchestrator


class FakeAdapter(PlatformAdapter):
    def __init__(self):
        super().__init__(platform_id="fake", display_name="Fake")
        self.published = []

    def publish(self, request):
        self.published.append(request.content)
        return PlatformResult(platform_id=self.platform_id, status="published")


def test_default_orchestrator_dry_runs_all_unconfigured_adapters():
    results = build_default_orchestrator().publish(PublishRequest(content="hello"))
    assert {r.platform_id for r in results} == {"linkedin", "discord", "webhook"}
    assert all(r.status == "draft_ready" for r in results)


def test_orchestrator_publishes_once_and_flags_unknown_platform():
    fake = FakeAdapter()
    orch = PublishOrchestrator()
    orch.register(fake)
    results = orch.publish(PublishRequest(content="hi", platform_ids=["fake", "nope"]))
    assert fake.published == ["hi"]
    assert [r.status for r in results] == ["published", "unsupported"]


def test_discord_result_never_contains_webhook_url():
    adapter = DiscordAdapter(webhook_url=None)
    res = adapter.publish(PublishRequest(content="x"))
    assert "webhook_url" not in res.payload


def test_claim_safety_levels():
    c = ClaimSafetyChecker()
    assert c.evaluate("We shipped a fix")["risk"] == "low"
    assert c.evaluate("This is instant")["risk"] == "medium"
    assert c.evaluate("guaranteed results for all")["risk"] == "high"


def test_scorer_bounds_and_brand_profile():
    assert 0 <= DraftScorer().score("short")["score"] <= 100
    assert BrandProfile("a", "b", "c", "d").to_dict()["name"] == "a"
