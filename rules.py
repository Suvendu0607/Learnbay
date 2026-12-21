import json
from datetime import datetime, date
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
from db import OrderRecord

with open("policies.json", "r", encoding="utf-8") as f:
    POLICY_DATA = json.load(f)


class RuleEvaluationResult(BaseModel):
    policy_version: str
    version_reason: str
    decision: str  # "APPROVE_RETURN" | "DENY_RETURN" | "MANUAL_REVIEW" | "REQUEST_EVIDENCE"
    days_since_delivery: Optional[int]
    allowed_window_days: Optional[int]
    reasons: List[str]
    cited_clauses: List[Dict[str, str]]
    requires_evidence: bool


def select_policy_version(order: OrderRecord) -> tuple[str, str]:
    """Deterministic rule: orders before 2026-01-01 use v1.0; >= 2026-01-01 use v2.0."""
    order_dt = datetime.strptime(order.order_date, "%Y-%m-%d").date()
    cutoff = date(2026, 1, 1)
    if order_dt < cutoff:
        return "v1.0", f"Order placed on {order.order_date} (before 2026-01-01 cutoff) -> Policy v1.0 applies."
    return "v2.0", f"Order placed on {order.order_date} (on/after 2026-01-01 cutoff) -> Policy v2.0 applies."


def evaluate_return_request(
    order: OrderRecord,
    customer_message: str,
    as_of_date: Optional[date] = None
) -> RuleEvaluationResult:
    eval_date = as_of_date or datetime.utcnow().date()
    version, version_reason = select_policy_version(order)
    policy = POLICY_DATA["versions"][version]

    # Filter relevant policy clauses by channel
    relevant_clauses = [
        c for c in policy["clauses"]
        if c["channel"] in ("ALL", order.purchase_channel)
        and c["region"] in ("ALL", order.region)
    ]

    # Determine allowed return window
    if version == "v1.0":
        allowed_days = policy["return_window_days"]
    else:
        allowed_days = policy["channel_windows"].get(order.purchase_channel, 30)

    reasons: List[str] = []
    msg_lower = customer_message.lower()

    # Check if customer claims damage/defect requiring photo evidence
    requires_evidence = any(kw in msg_lower for kw in policy["evidence_keywords"])

    # Rule 1: Missing delivery date -> NEVER substitute order_date
    if not order.delivery_date:
        reasons.append(
            f"Delivery date is missing (order status: {order.order_status}). "
            "Cannot compute return window from order date; human review or delivery confirmation required."
        )
        return RuleEvaluationResult(
            policy_version=version,
            version_reason=version_reason,
            decision="MANUAL_REVIEW",
            days_since_delivery=None,
            allowed_window_days=allowed_days,
            reasons=reasons,
            cited_clauses=relevant_clauses,
            requires_evidence=requires_evidence
        )

    delivery_dt = datetime.strptime(order.delivery_date, "%Y-%m-%d").date()
    days_elapsed = (eval_date - delivery_dt).days

    # Rule 2: Non-returnable product category check
    if order.product_category in policy["non_returnable_categories"]:
        if requires_evidence and version == "v1.0":
            reasons.append(
                f"Category '{order.product_category}' is normally non-returnable, but transit damage is claimed under v1.0; photo evidence required."
            )
            return RuleEvaluationResult(
                policy_version=version,
                version_reason=version_reason,
                decision="REQUEST_EVIDENCE",
                days_since_delivery=days_elapsed,
                allowed_window_days=allowed_days,
                reasons=reasons,
                cited_clauses=relevant_clauses,
                requires_evidence=True
            )
        reasons.append(
            f"Product category '{order.product_category}' is listed as non-returnable under Policy {version}."
        )
        return RuleEvaluationResult(
            policy_version=version,
            version_reason=version_reason,
            decision="DENY_RETURN",
            days_since_delivery=days_elapsed,
            allowed_window_days=allowed_days,
            reasons=reasons,
            cited_clauses=relevant_clauses,
            requires_evidence=requires_evidence
        )

    # Rule 3: Return window boundary check (inclusive: days_elapsed <= allowed_days)
    if days_elapsed > allowed_days:
        reasons.append(
            f"Delivered {days_elapsed} days ago ({order.delivery_date}), exceeding the {allowed_days}-day window for {order.purchase_channel} under Policy {version}."
        )
        return RuleEvaluationResult(
            policy_version=version,
            version_reason=version_reason,
            decision="DENY_RETURN",
            days_since_delivery=days_elapsed,
            allowed_window_days=allowed_days,
            reasons=reasons,
            cited_clauses=relevant_clauses,
            requires_evidence=requires_evidence
        )

    # Rule 4: Within window, check if evidence is needed for damage/defect
    if requires_evidence:
        reasons.append(
            f"Order is within the {allowed_days}-day window ({days_elapsed} days since delivery), "
            "but customer mentions damage/defect—photo proof is required before issuing a refund."
        )
        return RuleEvaluationResult(
            policy_version=version,
            version_reason=version_reason,
            decision="REQUEST_EVIDENCE",
            days_since_delivery=days_elapsed,
            allowed_window_days=allowed_days,
            reasons=reasons,
            cited_clauses=relevant_clauses,
            requires_evidence=True
        )

    # Rule 5: Eligible for return
    reasons.append(
        f"Delivered {days_elapsed} days ago ({order.delivery_date}), which is within the {allowed_days}-day return window for {order.purchase_channel} under Policy {version}."
    )
    return RuleEvaluationResult(
        policy_version=version,
        version_reason=version_reason,
        decision="APPROVE_RETURN",
        days_since_delivery=days_elapsed,
        allowed_window_days=allowed_days,
        reasons=reasons,
        cited_clauses=relevant_clauses,
        requires_evidence=False
    )