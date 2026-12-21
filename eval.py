from db import init_db, get_order
from rules import evaluate_return_request
from llm import generate_grounded_reply

init_db()

SAME_MSG = "I would like to return this item and get a full refund."

TEST_CASES = [
    {
        "name": "1. Within 30-day Web window (v2.0)",
        "order_id": "ORD-1001",
        "message": SAME_MSG,
        "expected_version": "v2.0",
        "expected_decision": "APPROVE_RETURN"
    },
    {
        "name": "2. Expired 30-day Web window (v2.0) - same message, older delivery",
        "order_id": "ORD-1002",
        "message": SAME_MSG,
        "expected_version": "v2.0",
        "expected_decision": "DENY_RETURN"
    },
    {
        "name": "3. Exact Day-30 Boundary Case",
        "order_id": "ORD-1003",
        "message": SAME_MSG,
        "expected_version": "v2.0",
        "expected_decision": "APPROVE_RETURN"
    },
    {
        "name": "4. Missing Delivery Date -> Manual Review",
        "order_id": "ORD-1004",
        "message": SAME_MSG,
        "expected_version": "v2.0",
        "expected_decision": "MANUAL_REVIEW"
    },
    {
        "name": "5. Non-Returnable Category (Perishables)",
        "order_id": "ORD-1005",
        "message": SAME_MSG,
        "expected_version": "v2.0",
        "expected_decision": "DENY_RETURN"
    },
    {
        "name": "6. Legacy 2025 Order -> Policy v1.0",
        "order_id": "ORD-1006",
        "message": SAME_MSG,
        "expected_version": "v1.0",
        "expected_decision": "DENY_RETURN"
    },
    {
        "name": "7. Damage Claim -> Request Photo Evidence",
        "order_id": "ORD-1001",
        "message": "The headphones arrived cracked and broken.",
        "expected_version": "v2.0",
        "expected_decision": "REQUEST_EVIDENCE"
    }
]


def check_draft_contradiction(decision: str, draft: str) -> bool:
    """Returns True if draft contradicts the rule engine decision."""
    text = draft.lower()
    if decision == "DENY_RETURN" and ("return request is eligible" in text or "approved your return" in text):
        return True
    if decision == "APPROVE_RETURN" and ("cannot approve" in text or "ineligible" in text):
        return True
    return False


def run_eval():
    passed = 0
    for tc in TEST_CASES:
        order = get_order(tc["order_id"])
        res = evaluate_return_request(order, tc["message"])
        draft, model = generate_grounded_reply(order, tc["message"], res)

        ver_ok = res.policy_version == tc["expected_version"]
        dec_ok = res.decision == tc["expected_decision"]
        no_contradiction = not check_draft_contradiction(res.decision, draft)

        ok = ver_ok and dec_ok and no_contradiction
        if ok:
            passed += 1

        print(f"[{'PASS' if ok else 'FAIL'}] {tc['name']}")
        print(f"   Order: {tc['order_id']} | Policy: {res.policy_version} (expected {tc['expected_version']}) | Decision: {res.decision} (expected {tc['expected_decision']}) | Model: {model}")

    print(f"\nEvaluation Score: {passed}/{len(TEST_CASES)} passed.")


if __name__ == "__main__":
    run_eval()