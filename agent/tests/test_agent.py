import json

import pytest

from app.agent import NEEDS_DETAILS_AR, NEEDS_DETAILS_EN, TOOL_REMINDER, run_agent
from app.guardrails import check_input
from app.tools import ToolArgumentError, normalise_churn_args
from fakes import CUSTOMER, ExtractingLLM, LLMError, ScriptedLLM, churn_tool, reply, tool_call


def test_tool_is_called_and_answer_returned():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]),
                      reply("High churn risk: 80%."))  # number matches the tool
    tool = churn_tool(prediction=1, probability=0.8)

    result = run_agent("Will this customer churn?", llm, [tool])

    assert result.answer == "High churn risk: 80%."
    assert tool.sent == [CUSTOMER]
    assert result.tool_calls[0].result["probability"] == 0.8
    assert result.steps == 2


def test_tool_result_is_sent_back_to_llm():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]), reply("30%"))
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
                      reply("80%", prompt=150, completion=30))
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
    assert result.answer.startswith("According to the churn model")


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


QUESTION = "Will a customer with 12 months tenure, month-to-month, fiber, 85.5 a month and 4 calls churn?"


def test_reminder_when_model_skips_tool():
    llm = ScriptedLLM(reply("Churn risk is 10%."),                 # skipped the tool
                      reply(tool_calls=[tool_call(CUSTOMER)]),     # after the reminder
                      reply("The model says 80%."))
    tool = churn_tool(probability=0.8)

    result = run_agent(QUESTION, llm, [tool])

    assert llm.calls[1]["messages"][-1] == {"role": "user", "content": TOOL_REMINDER}
    assert tool.sent == [CUSTOMER]
    assert result.answer == "The model says 80%."


def test_invented_number_is_never_returned():
    llm = ScriptedLLM(reply("Churn risk is 10%."), reply("I estimate 10% probability."))
    result = run_agent(QUESTION, llm, [churn_tool()])
    assert result.tool_calls == []
    assert result.answer == NEEDS_DETAILS_EN


def test_invented_number_blocked_in_arabic():
    question = "هل رح يترك زبون عقده شهري وفاتورته 85 وعمل 4 مكالمات؟"
    llm = ScriptedLLM(reply("الاحتمال 10%"), reply("الاحتمال 10%"))
    assert run_agent(question, llm, [churn_tool()]).answer == NEEDS_DETAILS_AR


def test_no_reminder_for_general_question():
    llm = ScriptedLLM(reply("Churn is when customers leave; retention reduces it."))
    result = run_agent("What does churn mean?", llm, [churn_tool()])
    assert len(llm.calls) == 1
    assert result.answer.startswith("Churn is")


def test_model_asking_for_missing_field_is_kept():
    llm = ScriptedLLM(reply("What is the contract type?"), reply("What is the contract type?"))
    result = run_agent("Will a customer paying 85 with 4 calls churn?", llm, [churn_tool()])
    assert result.answer == "What is the contract type?"


ARABIC_QUESTION = "هل زبون عقده شهري، صار له 12 شهر، عنده fiber، بيدفع 85.5 وعمل 4 مكالمات، رح يترك؟"


def test_extraction_fallback_calls_the_model():
    llm = ExtractingLLM(CUSTOMER,
                        reply("ما بعرف"),          # skipped the tool
                        reply("ما بعرف"),          # skipped it again after the reminder
                        reply("الزبون غالباً رح يترك (80%)."))   # final answer with the result
    tool = churn_tool(probability=0.8)

    result = run_agent(ARABIC_QUESTION, llm, [tool])

    assert llm.extract_calls == 1
    assert tool.sent == [CUSTOMER]
    assert result.answer == "الزبون غالباً رح يترك (80%)."
    assert llm.calls[-1]["tools"] == []               # final call writes text only
    assert result.prompt_tokens == 50 * 3 + 30


def test_extraction_with_missing_field_asks_user():
    partial = {**CUSTOMER, "contract": None}
    llm = ExtractingLLM(partial, reply("الاحتمال 10%"), reply("الاحتمال 10%"))
    tool = churn_tool()

    result = run_agent(ARABIC_QUESTION, llm, [tool])

    assert tool.sent == []
    assert result.answer == NEEDS_DETAILS_AR


def test_extraction_not_used_when_tool_was_called():
    llm = ExtractingLLM(CUSTOMER, reply(tool_calls=[tool_call(CUSTOMER)]), reply("80%"))
    run_agent(QUESTION, llm, [churn_tool()])
    assert llm.extract_calls == 0


def test_bad_tool_arguments_fall_back_to_extraction():
    bad = {k: v for k, v in CUSTOMER.items() if k != "internet_service"} | {"contract": "fiber"}
    llm = ExtractingLLM(CUSTOMER,
                        reply(tool_calls=[tool_call(bad)]),          # wrong arguments
                        reply("ما هو نوع الإنترنت؟"),                # asks instead of retrying
                        reply("الزبون غالباً رح يترك (80%)."))
    tool = churn_tool(probability=0.8)

    result = run_agent(ARABIC_QUESTION, llm, [tool])

    assert llm.extract_calls == 1
    assert tool.sent == [CUSTOMER]
    assert result.answer == "الزبون غالباً رح يترك (80%)."
    assert [c.error is None for c in result.tool_calls] == [False, True]


def test_arabic_aliases_are_normalised():
    args = {**CUSTOMER, "contract": "شهري", "internet_service": "فايبر"}
    assert normalise_churn_args(args) == CUSTOMER


def test_invented_number_in_final_answer_replaced_by_template():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]),
                      reply("رقم التحويل: 1001. الخسارة: 80%"))
    result = run_agent(ARABIC_QUESTION, llm, [churn_tool(probability=0.8)])
    assert "1001" not in result.answer
    assert result.answer.startswith("حسب موديل الـ churn")
    assert "80%" in result.answer


def test_answer_missing_the_probability_replaced_by_template():
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]), reply("He will probably leave."))
    result = run_agent(QUESTION, llm, [churn_tool(probability=0.8)])
    assert "80%" in result.answer


def test_answer_with_user_numbers_is_kept():
    text = "With 12 months tenure and 4 calls, the churn probability is 80%. Offer a discount."
    llm = ScriptedLLM(reply(tool_calls=[tool_call(CUSTOMER)]), reply(text))
    assert run_agent(QUESTION, llm, [churn_tool(probability=0.8)]).answer == text
