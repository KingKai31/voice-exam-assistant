from tests.test_capture import c  # noqa: F401  (fixture)
from tests.test_flow import say, start


def status(c, sid):  # noqa: F811
    return c.get(f"/exam/{sid}/status").json()


def sts(c, sid):  # noqa: F811
    return [q["status"] for q in status(c, sid)["questions"]]


def test_fresh_session(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    s = status(c, sid)
    assert sts(c, sid) == ["current", "unanswered", "unanswered", "unanswered"]
    assert s["summary"] == "0 of 4 done"
    assert [q["type"] for q in s["questions"]][:2] == ["text", "math"]


def test_answered_unconfirmed_then_confirmed(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "my answer")
    say(c, sid, "agla")  # pending cleared by navigation; answer stays unconfirmed
    assert sts(c, sid) == ["answered-unconfirmed", "current", "unanswered", "unanswered"]
    assert status(c, sid)["counts"]["answered_unconfirmed"] == 1
    say(c, sid, "pichla")
    say(c, sid, "my answer")
    say(c, sid, "haan")
    say(c, sid, "agla")
    assert sts(c, sid)[0] == "confirmed"
    s = status(c, sid)
    assert s["counts"]["done"] == 1 and s["summary"] == "1 of 4 done"


def test_skipped_and_counts(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "agla")
    say(c, sid, "agla")
    assert sts(c, sid) == ["skipped", "skipped", "current", "unanswered"]
    s = status(c, sid)
    assert s["summary"] == "0 of 4 done, 2 skipped"
    assert s["counts"] == {"done": 0, "skipped": 2, "answered_unconfirmed": 0, "unanswered": 4}
    assert s["current"] == 2 and s["total"] == 4


def test_unknown_session(c):  # noqa: F811
    assert c.get("/exam/999999/status").status_code == 404
