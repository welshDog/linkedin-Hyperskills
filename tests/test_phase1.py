import pytest

from src.brand import default_profile
from src.cli import main
from src.drafter import Drafter, StubLLM
from src.gate import redact, run_gate
from src.models import Idea
from src.outbox import Outbox, OutboxError
from src.platforms import PlatformAdapter, PlatformResult
from src.publisher import PublishOrchestrator

PROFILE = default_profile()


# ---------- gate ----------
@pytest.mark.parametrize("secret", [
    "key AKIAABCDEFGHIJKLMNOP here",
    "token sk-ant-api03-abcdefghijklmnop",
    "ghp_abcdefghijklmnopqrstuvwx",
    "password=hunter2hunter2",
    "see https://discord.com/api/webhooks/123456/abcDEF-ghi_jkl",
    "run on 192.168.1.20 now",
    "db at postgres.internal",
    "-----BEGIN RSA PRIVATE KEY-----",
    "x" + "aB3" * 12,
])
def test_gate_blocks_secrets(secret):
    r = run_gate(secret, "bluesky", idea_text=secret)
    assert not r.passed and any(b.startswith("secret_leak") for b in r.blocks)


def test_gate_findings_never_contain_the_secret_value():
    r = run_gate("password=hunter2hunter2", "bluesky")
    assert "hunter2" not in r.to_json()


def test_commit_sha_is_not_a_secret():
    sha = "da39a3ee5e6b4b0d3255bfef95601890afd80709"
    r = run_gate(f"fix {sha}", "bluesky", idea_text=f"fix {sha}")
    assert not any(b.startswith("secret_leak") for b in r.blocks)


def test_gate_length_limits_per_platform():
    text = "a " * 160  # 320 chars
    assert any(b.startswith("too_long") for b in run_gate(text, "bluesky").blocks)
    assert not any(b.startswith("too_long") for b in run_gate(text, "mastodon").blocks)


def test_gate_unsupported_metric_blocks_but_sourced_metric_passes():
    assert any(b.startswith("unsupported_metric") for b in
               run_gate("We cut load time by 40%", "bluesky", idea_text="We sped up load time").blocks)
    assert run_gate("We cut load time by 40%", "bluesky", idea_text="Load time down 40% after fix").passed


def test_gate_high_claim_and_banned_phrase_block():
    assert "claim_risk:high" in run_gate("guaranteed results", "bluesky").blocks
    assert any(b.startswith("banned_phrase") for b in
               run_gate("a total game-changer", "bluesky", profile=PROFILE).blocks)


def test_gate_empty_blocks():
    assert "empty_draft" in run_gate("   ", "bluesky").blocks


def test_redact_masks_secrets_for_llm_prompts():
    assert "hunter2" not in redact("password=hunter2hunter2 and ok text")
    assert "ok text" in redact("password=hunter2hunter2 and ok text")


# ---------- drafter ----------
def test_drafter_prompt_redacts_secrets_and_stub_fits_limit():
    idea = Idea(text="Fixed login. token=abcd1234efgh5678 oops " + "word " * 100)
    d = Drafter(StubLLM(), PROFILE)
    assert "abcd1234" not in d.build_prompt(idea, "bluesky")
    out = d.draft(idea, ["bluesky", "mastodon"])
    assert len(out["bluesky"][0]) <= 300 and len(out["mastodon"][0]) <= 500


def test_drafter_splits_variants():
    d = Drafter(lambda p: "one\n---\ntwo\n---\nthree", PROFILE, variants=2)
    assert d.draft(Idea(text="x"), ["bluesky"])["bluesky"] == ["one", "two"]


# ---------- outbox ----------
@pytest.fixture
def box(tmp_path):
    return Outbox(str(tmp_path / "t.db"))


class Fake(PlatformAdapter):
    def __init__(self, status="published"):
        super().__init__(platform_id="bluesky", display_name="Fake")
        self.status, self.sent = status, []

    def publish(self, request):
        self.sent.append(request.content)
        return PlatformResult(platform_id="bluesky", status=self.status, message="m")


def orch(fake):
    o = PublishOrchestrator()
    o.register(fake)
    return o


def test_clean_draft_waits_for_approval_blocked_draft_is_rejected(box):
    ok = box.add_draft(Idea(text="Shipped the inbox"), "bluesky", "Shipped the inbox", PROFILE)
    bad = box.add_draft(Idea(text="x"), "bluesky", "password=hunter2hunter2", PROFILE)
    assert box.get(ok)["state"] == "pending_approval"
    assert box.get(bad)["state"] == "rejected"
    with pytest.raises(OutboxError):
        box.approve(bad, "me")


def test_duplicate_draft_is_idempotent(box):
    i = Idea(text="Shipped it")
    assert box.add_draft(i, "bluesky", "Shipped it") == box.add_draft(i, "bluesky", "Shipped it")
    assert len(box.list()) == 1


def test_illegal_transitions_rejected(box):
    d = box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    with pytest.raises(OutboxError):
        box._move(d, "published", "x")  # cannot skip approval
    box.approve(d, "me")
    with pytest.raises(OutboxError):
        box.approve(d, "me")


def test_unapproved_draft_is_never_published(box):
    box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    f = Fake()
    assert box.publish_approved(orch(f), live=True) == []
    assert f.sent == []


def test_dry_run_sends_nothing_and_changes_nothing(box):
    d = box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    box.approve(d, "me")
    f = Fake()
    assert box.publish_approved(orch(f))[0]["outcome"] == "would_publish"
    assert f.sent == [] and box.get(d)["state"] == "approved"


def test_live_publishes_exactly_once(box):
    d = box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    box.approve(d, "me")
    f = Fake()
    box.publish_approved(orch(f), live=True)
    box.publish_approved(orch(f), live=True)
    assert f.sent == ["Shipped it"] and box.get(d)["state"] == "published"


def test_kill_switch_blocks_everything(box):
    d = box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    box.approve(d, "me")
    box.set_kill_switch(True)
    f = Fake()
    assert box.publish_approved(orch(f), live=True)[0]["outcome"] == "kill_switch_on"
    assert f.sent == []
    box.set_kill_switch(False)
    box.publish_approved(orch(f), live=True)
    assert f.sent == ["Shipped it"]


def test_rate_cap(box):
    f = Fake()
    for n in range(3):
        d = box.add_draft(Idea(text=f"Shipped {n}"), "bluesky", f"Shipped {n}")
        box.approve(d, "me")
    rep = box.publish_approved(orch(f), live=True, daily_cap=2)
    assert [r["outcome"] for r in rep] == ["published", "published", "rate_capped"]
    assert len(f.sent) == 2


def test_failure_marks_failed_and_not_configured_stays_approved(box):
    d = box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    box.approve(d, "me")
    box.publish_approved(orch(Fake("failed")), live=True)
    assert box.get(d)["state"] == "failed"
    box.retry(d, "me")
    box.publish_approved(orch(Fake("draft_ready")), live=True)
    assert box.get(d)["state"] == "approved"


def test_edit_regates_and_audit_trail(box):
    d = box.add_draft(Idea(text="Shipped it"), "bluesky", "Shipped it")
    assert box.edit(d, "Shipped it today", "me").passed
    box.edit(d, "token=abcdef123456", "me")
    assert box.get(d)["state"] == "rejected"
    states = [a["to_state"] for a in box.audit(d)]
    assert states[0] == "drafted" and states[-1] == "rejected"


# ---------- CLI end to end ----------
def test_cli_flow(tmp_path):
    db, lines = str(tmp_path / "c.db"), []
    run = lambda *a: main(["--db", db, *a], out=lines.append)
    assert run("draft", "--note", "Shipped the inbox watcher", "--platforms", "bluesky") == 0
    assert run("approve", "1") == 0
    assert run("publish") == 0
    assert any("would_publish" in l for l in lines)
    assert run("approve", "1") == 1  # already approved -> clean error, not a traceback
    assert run("kill", "on") == 0
    assert run("publish", "--live") == 0
    assert any("kill_switch_on" in l for l in lines)


def test_blocked_secret_is_never_persisted(box):
    d = box.add_draft(Idea(text="deploy notes"), "bluesky", "done, password=hunter2hunter2", PROFILE)
    e = box.add_draft(Idea(text="token=zzzz9999yyyy8888"), "bluesky", "all good", PROFILE)
    dump = "|".join(box.conn.iterdump())
    assert "hunter2" not in dump and "zzzz9999" not in dump
    assert box.get(d)["state"] == "rejected" and box.get(e)["state"] == "pending_approval"
    box.edit(e, "now with api_key=qqqq1111wwww2222", "me")
    assert "qqqq1111" not in "|".join(box.conn.iterdump())


def test_cli_text_mode_needs_evidence_for_numbers(tmp_path):
    db, lines = str(tmp_path / "e.db"), []
    run = lambda *a: main(["--db", db, *a], out=lines.append)
    run("draft", "--text", "Cut build time by 90%", "--platforms", "bluesky")
    assert any("unsupported_metric" in l for l in lines)
    lines.clear()
    run("draft", "--text", "Cut build time by 90%", "--evidence", "build went 10m to 1m, 90% faster", "--platforms", "bluesky")
    assert not any("BLOCK" in l for l in lines)


def test_cli_missing_id_is_clean_error(tmp_path):
    lines = []
    assert main(["--db", str(tmp_path / "m.db"), "show", "99"], out=lines.append) == 1
    assert "not found" in lines[0]
