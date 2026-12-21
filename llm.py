import os
from dotenv import load_dotenv
from openai import OpenAI
from db import OrderRecord
from rules import RuleEvaluationResult

load_dotenv()


def _fallback_draft(order: OrderRecord, rule_res: RuleEvaluationResult) -> str:
    """Deterministic fallback reply if no LLM API key or local Ollama server is running."""
    clause_ids = ", ".join(c["clause_id"] for c in rule_res.cited_clauses)
    reason_text = " ".join(rule_res.reasons)

    if rule_res.decision == "APPROVE_RETURN":
        return (
            f"Hi {order.customer_name},\n\n"
            f"Thank you for reaching out regarding your order {order.order_id} ({order.product_name}). "
            f"Your return request is eligible under Policy {rule_res.policy_version} ({clause_ids}). "
            f"{reason_text}\n\n"
            f"Please reply to confirm you are ready to ship the item back, and we will send your prepaid return instructions.\n\n"
            f"Best regards,\nCustomer Support"
        )
    if rule_res.decision == "REQUEST_EVIDENCE":
        return (
            f"Hi {order.customer_name},\n\n"
            f"Thank you for contacting us about order {order.order_id} ({order.product_name}). "
            f"Under Policy {rule_res.policy_version} ({clause_ids}), we can review this once we verify the reported condition. "
            f"{reason_text}\n\n"
            f"Could you please reply with clear photos showing the issue so we can proceed?\n\n"
            f"Best regards,\nCustomer Support"
        )
    if rule_res.decision == "MANUAL_REVIEW":
        return (
            f"Hi {order.customer_name},\n\n"
            f"Thank you for reaching out about order {order.order_id} ({order.product_name}). "
            f"We are currently verifying the delivery status of your shipment before confirming return eligibility under Policy {rule_res.policy_version} ({clause_ids}). "
            f"A specialist will update you shortly.\n\n"
            f"Best regards,\nCustomer Support"
        )
    return (
        f"Hi {order.customer_name},\n\n"
        f"Thank you for contacting us regarding order {order.order_id} ({order.product_name}). "
        f"Unfortunately, we cannot approve a return for this order under Policy {rule_res.policy_version} ({clause_ids}). "
        f"{reason_text}\n\n"
        f"Please let us know if you have any questions about this policy.\n\n"
        f"Best regards,\nCustomer Support"
    )


def generate_grounded_reply(
    order: OrderRecord,
    customer_message: str,
    rule_res: RuleEvaluationResult
) -> tuple[str, str]:
    """
    Returns (draft_reply, model_used).
    Supports OpenAI API (OPENAI_API_KEY) or local Ollama (OLLAMA_BASE_URL).
    """
    ollama_url = os.getenv("OLLAMA_BASE_URL")  # e.g., http://localhost:11434/v1
    openai_key = os.getenv("OPENAI_API_KEY")

    if not ollama_url and not openai_key:
        return _fallback_draft(order, rule_res), "deterministic-fallback"

    if ollama_url:
        client = OpenAI(base_url=ollama_url, api_key="ollama")
        model_name = os.getenv("OLLAMA_MODEL", "llama3.2")
    else:
        client = OpenAI(api_key=openai_key)
        model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    clauses_text = "\n".join(
        f"- [{c['clause_id']}] {c['title']}: {c['text']}"
        for c in rule_res.cited_clauses
    )

    system_prompt = (
        "You are a customer support assistant drafting a refund/return response. "
        "STRICT RULES:\n"
        "1. You MUST obey the locked Decision provided by the rule engine. Never approve a denied return or deny an approved return.\n"
        "2. Ground your explanation strictly in the Order Facts and Cited Policy Clauses provided.\n"
        "3. Do not invent dates, refund amounts, or policy rules.\n"
        "4. Cite the relevant Policy Version and Clause ID(s) naturally.\n"
        "5. Keep the tone polite, clear, and concise."
    )

    user_prompt = f"""
Customer Message: "{customer_message}"

Order Facts:
- Order ID: {order.order_id}
- Customer: {order.customer_name}
- Product: {order.product_name} (Category: {order.product_category})
- Purchase Channel: {order.purchase_channel}
- Order Date: {order.order_date}
- Delivery Date: {order.delivery_date or 'UNKNOWN / NOT DELIVERED'}
- Order Total: ${order.order_total:.2f}

Locked Rule Engine Outcome:
- Decision: {rule_res.decision}
- Policy Version: {rule_res.policy_version}
- Reasons: {'; '.join(rule_res.reasons)}

Cited Policy Clauses:
{clauses_text}

Draft the customer response email now:
""".strip()

    try:
        resp = client.chat.completions.create(
            model=model_name,
            temperature=0.2,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ]
        )
        return resp.choices[0].message.content.strip(), model_name
    except Exception:
        return _fallback_draft(order, rule_res), "deterministic-fallback (LLM unreachable)"