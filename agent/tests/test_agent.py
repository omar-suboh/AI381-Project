import json

import pytest

from app.agent import run_agent
from app.guardrails import check_input
from app.tools import ToolArgumentError, normalise_churn_args
from fakes import CUSTOMER, LLMError, ScriptedLLM, churn_tool, reply, tool_call


def test_tool_is_called_and_answer_returned():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]),
                      reply("High churn risk: 80%."))
    tool = churn_tool(prediction=1, probability=0.8)

    result = run_agent("Will this customer churn?", llm, [tool])

    assert result.answer == "High churn risk: 80%."
    assert tool.sent == [CUSTOMER]
    assert result.tool_calls[0].result["probability"] == 0.8
    assert result.steps == 2


def test_tool_result_is_sent_back_to_llm():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]), reply("done"))
    run_agent("churn?", llm, [churn_tool(probability=0.3, prediction=0)])

    second_call = llm.calls[1]["messages"]
    tool_message = second_call[-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_name"] == "predict_churn"
    assert json.loads(tool_message["content"])["probability"] == 0.3


def test_no_tool_needed():
    llm = ScriptedLLM(reply("Churn means a customer leaves."))
    tool = churn_tool()
    result = run_agent("What is churn?", llm, [tool])

    assert result.answer == "Churn means a customer leaves."
    assert result.tool_calls == []
    assert tool.sent == []


def test_tokens_are_summed_over_steps():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)], prompt=100, completion=20),
                      reply("ok", prompt=150, completion=30))
    result = run_agent("churn?", llm, [churn_tool()])
    assert (result.prompt_tokens, result.completion_tokens) == (250, 50)


def test_string_arguments_and_aliases_are_normalised():
    args = json.dumps({**CUSTOMER, "contract": "Monthly", "internet_service": "Fibre",
                       "tenure_months": "12", "support_calls": 4.0})
    assert normalise_churn_args(args) == CUSTOMER


@pytest.mark.parametrize("bad", [
    {k: v for k, v in CUSTOMER.items() if k != "support_calls"},   # missing field
    {**CUSTOMER, "monthly_charges": -5},                            # negative
    {**CUSTOMER, "contract": "weekly"},                             # unknown category
    {**CUSTOMER, "tenure_months": "a lot"},                         # not a number
])
def test_invalid_arguments_rejected(bad):
    with pytest.raises(ToolArgumentError):
        normalise_churn_args(bad)


def test_invalid_arguments_reported_to_llm_not_sent_to_api():
    bad = {**CUSTOMER, "contract": "weekly"}
    llm = ScriptedLLM(reply(tool_calls=[tool_call(bad)]), reply("Which contract type?"))
    tool = churn_tool()

    result = run_agent("churn?", llm, [tool])

    assert tool.sent == []
    assert "invalid arguments" in result.tool_calls[0].error
    assert "error" in json.loads(llm.calls[1]["messages"][-1]["content"])
    assert result.answer == "Which contract type?"


def test_churn_api_failure_is_handled():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]), reply("The model is down."))
    result = run_agent("churn?", llm, [churn_tool(fail=ConnectionError("refused"))])

    assert "tool failed" in result.tool_calls[0].error
    assert result.answer == "The model is down."


def test_unknown_tool_is_reported():
    llm = ScriptedLLM(reply(tool_calls=[tool_call({}, name="delete_database")]), reply("no"))
    result = run_agent("hi", llm, [churn_tool()])
    assert result.tool_calls[0].error == "unknown tool: delete_database"


def test_max_steps_falls_back_to_last_tool_result():
    looping = [reply(tool_calls=[tool_call(CUSTOMER)]) for _ in range(3)]
    result = run_agent("churn?", ScriptedLLM(*looping), [churn_tool(1, 0.8)], max_steps=3)
    assert "likely to churn" in result.answer and "80%" in result.answer


def test_llm_error_propagates():
    with pytest.raises(LLMError):
        run_agent("hi", ScriptedLLM(LLMError("down")), [churn_tool()])


@pytest.mark.parametrize("text,reason", [("   ", "empty_input"), ("x" * 11, "input_too_long")])
def test_input_guard_blocks(text, reason):
    result = check_input(text, max_chars=10)
    assert not result.allowed and result.reason == reason


def test_input_guard_allows_and_strips():
    result = check_input("  hello  ", max_chars=10)
    assert result.allowed and result.text == "hello"
