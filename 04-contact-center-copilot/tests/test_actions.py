import pytest

from copilot.actions import MockCrm, PolicyError, allowed_actions, check, credit_limit

T1 = frozenset({"tier1"})
BILL = frozenset({"tier1", "billing"})
SUP = frozenset({"tier1", "supervisor"})


def code(fn):
    with pytest.raises(PolicyError) as e:
        fn()
    return e.value.code


def test_least_privilege_catalog():
    assert "apply_credit" not in allowed_actions(T1)
    assert "apply_credit" in allowed_actions(BILL)
    assert credit_limit(T1) == 0 and credit_limit(BILL) == 50 and credit_limit(SUP) == 100
    assert credit_limit(frozenset({"retention"})) == 25


def test_policy_rules():
    assert code(lambda: check("launch_rocket", T1, "CUST-1", None)) == "unknown_action"
    assert code(lambda: check("apply_credit", T1, "CUST-1", 5)) == "forbidden"
    assert code(lambda: check("create_case", T1, None, None)) == "no_customer"
    assert code(lambda: check("apply_credit", BILL, "CUST-1", None)) == "amount_required"
    assert code(lambda: check("apply_credit", BILL, "CUST-1", 60)) == "over_limit"
    assert code(lambda: check("create_case", T1, "CUST-1", 5)) == "unexpected_amount"
    assert check("apply_credit", SUP, "CUST-1", 60).name == "apply_credit"
    assert check("escalate_supervisor", T1, None, None).name == "escalate_supervisor"


def test_mock_crm_references():
    crm = MockCrm()
    a = crm.execute("create_case", "CUST-1", {})
    b = crm.execute("apply_credit", "CUST-1", {"amount": 10})
    assert a["reference"].startswith("CS") and b["reference"].startswith("CR")
    assert a["reference"] != b["reference"] and len(crm.records) == 2
