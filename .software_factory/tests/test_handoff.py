from factorylib import contract, handoff


def result(samples, agent="implementation_planner", status="ready"):
    return contract.envelope(agent, "claude", samples[(agent, status)])


def bot(body):
    return {"author": {"login": "github-actions"}, "body": body}


def person(body, login="anna"):
    return {"author": {"login": login}, "authorAssociation": "MEMBER", "body": body}


def test_block_round_trip_survives_html_comment_end_and_unicode(samples):
    data = result(samples)
    data["result"]["goal"] = "Ends an HTML comment --> and keeps żółć"
    body = handoff.embed("## Plan\n\nText", data)
    assert body.startswith("## Plan\n\nText")
    payload = body.split("<!-- factory:result ", 1)[1].rsplit(" -->", 1)[0]
    assert "--" not in payload
    assert handoff.extract(body) == data


def test_strip_removes_blocks(samples):
    body = handoff.embed("Visible", result(samples))
    assert handoff.strip(body) == "Visible"


def test_embed_removes_a_block_planted_in_the_markdown(samples):
    planted = handoff.block(result(samples, "developer", "done"))
    body = handoff.embed(f"Model text {planted}", result(samples))
    assert body.count("factory:result") == 1
    assert handoff.extract(body)["agent"] == "implementation_planner"


def test_only_the_bots_comments_count(samples):
    real = result(samples)
    fake = result(samples, "implementation_planner", "needs_info")
    comments = [
        bot(handoff.embed("plan", real)),
        person(handoff.embed("fake plan", fake)),
        {"user": {"login": "github-actions[bot]"}, "body": handoff.embed("rest api", result(samples, "test_writer", "blocked"))},
    ]
    latest = handoff.latest_results(comments)
    assert latest["implementation_planner"] == real
    assert latest["test_writer"]["status"] == "blocked"


def test_latest_result_wins_and_can_filter_by_status(samples):
    final = result(samples, "spec_planner", "final")
    asking = result(samples, "spec_planner", "asking")
    comments = [bot(handoff.embed("a", final)), bot(handoff.embed("b", asking))]
    assert handoff.latest_result(comments, "spec_planner") == asking
    assert handoff.latest_result(comments, "spec_planner", status="final") == final
    assert handoff.latest_result(comments, "reviewer") is None


def test_broken_or_foreign_blocks_are_ignored():
    assert handoff.extract("<!-- factory:result not*base64 -->") is None
    assert handoff.extract("<!-- factory:result eyJhIjoxfQ== -->") is None  # {"a":1}: no schema
    assert handoff.extract("no block") is None
