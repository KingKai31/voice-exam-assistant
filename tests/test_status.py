from tests.test_capture import c  # noqa: F401  (fixture)
from tests.test_flow import say, start


def status(c, sid):  # noqa: F811
    return c.get(f"/exam/{sid}/status").json()


def sts(c, sid):  # noqa: F811
    return [q["status"] for q in status(c, sid)["questions"]]


def test_fresh_session(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    s = status(c, sid)
    assert sts(c, sid) == ["current"] + ["unanswered"] * 6
    assert s["summary"] == "0 of 7 done"
    assert [q["type"] for q in s["questions"]][:2] == ["text", "math"]


def test_answered_unconfirmed_then_confirmed(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "my answer")
    say(c, sid, "agla")  # pending cleared by navigation; answer stays unconfirmed
    assert sts(c, sid) == ["answered-unconfirmed", "current"] + ["unanswered"] * 5
    assert status(c, sid)["counts"]["answered_unconfirmed"] == 1
    say(c, sid, "pichla")
    say(c, sid, "my answer")
    say(c, sid, "haan")
    say(c, sid, "agla")
    assert sts(c, sid)[0] == "confirmed"
    s = status(c, sid)
    assert s["counts"]["done"] == 1 and s["summary"] == "1 of 7 done"


def test_skipped_and_counts(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    for _ in range(4):
        say(c, sid, "agla")
    say(c, sid, "skip")  # MCQ skip marks Q5 skipped and moves to Q6
    assert sts(c, sid) == ["unanswered"] * 4 + ["skipped", "current", "unanswered"]
    s = status(c, sid)
    assert s["summary"] == "0 of 7 done, 1 skipped"
    assert s["counts"] == {"done": 0, "skipped": 1, "answered_unconfirmed": 0, "unanswered": 7}
    assert s["current"] == 5 and s["total"] == 7
    assert s["questions"][4]["type"] == "mcq"


def test_unknown_session(c):  # noqa: F811
    assert c.get("/exam/999999/status").status_code == 401
