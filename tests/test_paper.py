from tests.test_capture import c  # noqa: F401  (fixture)
from tests.test_flow import say, start


def paper(c, sid):  # noqa: F811
    return c.get(f"/exam/{sid}/paper").json()


def test_paper_has_questions_and_focus(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    p = paper(c, sid)
    assert p["title"] and p["instructions"] and len(p["questions"]) == 6
    assert p["focus"] == {"index": 0, "number": 1, "total": 6}
    assert [q["focused"] for q in p["questions"]] == [True] + [False] * 5
    assert p["questions"][4]["options"][1]["id"] == "B"
    assert p["summary"] == "0 of 6 done" and p["locked"] is False


def test_focus_and_live_answer_follow_flow(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "lightning is light")
    q = paper(c, sid)["questions"][0]
    assert q["answer"]["text"] == "lightning is light" and q["answer"]["confirmed"] is False
    say(c, sid, "haan")
    assert paper(c, sid)["questions"][0]["answer"]["confirmed"] is True
    say(c, sid, "agla")
    assert paper(c, sid)["focus"]["number"] == 2


def test_points_and_mcq_shown(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    say(c, sid, "point one light is fast")
    say(c, sid, "next point sound is slow")
    a = paper(c, sid)["questions"][0]["answer"]
    assert a["dictating"] is True and len(a["points"]) == 2
    r = c.post(f"/exam/{sid}/goto", data={"number": 5})
    assert r.json()["state"]["current"] == 4 and "Question 5" in r.json()["speak"]
    say(c, sid, "option b")
    assert paper(c, sid)["questions"][4]["answer"]["option_id"] == "B"


def test_goto_kind_and_errors(c):  # noqa: F811
    sid = start(c)["state"]["session_id"]
    assert c.post(f"/exam/{sid}/goto", data={"kind": "mcq"}).json()["state"]["current"] == 4
    assert c.post(f"/exam/{sid}/goto", data={"kind": "theory"}).json()["state"]["current"] == 0
    assert "no question 9" in c.post(f"/exam/{sid}/goto", data={"number": 9}).json()["speak"].lower()
    assert c.post(f"/exam/{sid}/goto").status_code == 422
    assert c.get("/exam/999999/paper").status_code == 403  # token of another session


def test_paper_page_served(c):  # noqa: F811
    r = c.get("/paper")
    assert r.status_code == 200 and "Live Exam Paper" in r.text
