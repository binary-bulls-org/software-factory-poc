import json

import pytest

from factorylib import SCHEMA_VERSION, agents, contract


def test_every_agent_folder_is_complete():
    names = agents.agent_names()
    assert names == ["developer", "implementation_planner", "reviewer", "spec_planner", "test_writer"]
    for name in names:
        agent = agents.load_agent(name)
        assert agent.prompt.strip() and agent.description
        assert set(agent.tools) == {"claude", "hermes"}
        assert agent.contract["schema"]["additionalProperties"] is False


def test_samples_cover_every_status(samples):
    for agent in agents.agent_names():
        statuses = agents.load_agent(agent).contract["schema"]["properties"]["status"]["enum"]
        for status in statuses:
            assert (agent, status) in samples, f"no sample for {agent} / {status}"


def test_valid_samples_pass(samples):
    for (agent, _), output in samples.items():
        contract.validate(output, agents.load_agent(agent).contract)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda o: o.update(status="done"), "is not one of"),
        (lambda o: o["result"].pop("files"), "needs the field 'files'"),
        (lambda o: o["result"].update(extra=1), "unexpected field 'extra'"),
        (lambda o: o.update(summary="  "), "must not be empty"),
        (lambda o: o["result"].update(steps="one step"), "expected array"),
        (lambda o: o.pop("summary"), "missing required field 'summary'"),
        (lambda o: o["result"]["tests"][0].pop("covers"), "missing required field 'covers'"),
    ],
)
def test_invalid_outputs_are_rejected(samples, change, message):
    output = samples[("implementation_planner", "ready")]
    change(output)
    with pytest.raises(contract.ContractError, match=message):
        contract.validate(output, agents.load_agent("implementation_planner").contract)


def test_boolean_is_not_an_integer(samples):
    output = samples[("reviewer", "changes_requested")]
    output["result"]["findings"][0]["line"] = True
    with pytest.raises(contract.ContractError, match="expected integer or null"):
        contract.validate(output, agents.load_agent("reviewer").contract)
    output["result"]["findings"][0]["line"] = None
    contract.validate(output, agents.load_agent("reviewer").contract)


def test_contract_with_unsupported_keyword_is_rejected(tmp_path):
    bad = {
        "required_by_status": {"ok": []},
        "schema": {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["ok"]}, "summary": {"type": "string", "pattern": "x"}},
        },
    }
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="pattern"):
        contract.load_contract(tmp_path / "bad.json")


def test_contract_must_list_requirements_for_every_status(tmp_path):
    bad = {
        "required_by_status": {"ok": []},
        "schema": {"type": "object", "properties": {"status": {"type": "string", "enum": ["ok", "no"]}}},
    }
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="required_by_status"):
        contract.load_contract(tmp_path / "bad.json")


def test_envelope_adds_fields_the_model_does_not_choose(samples, tmp_path):
    data = contract.envelope("developer", "claude", samples[("developer", "done")])
    assert data["schema"] == SCHEMA_VERSION
    assert (data["agent"], data["backend"], data["status"]) == ("developer", "claude", "done")
    path = tmp_path / "r.json"
    path.write_text(json.dumps(data))
    assert contract.load_result(path) == data
    path.write_text(json.dumps({"status": "done"}))
    with pytest.raises(ValueError):
        contract.load_result(path)
