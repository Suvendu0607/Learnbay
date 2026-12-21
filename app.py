from flask import Flask, render_template, request, redirect, url_for, flash
from db import init_db, get_order, list_orders, save_review, list_reviews
from rules import evaluate_return_request
from llm import generate_grounded_reply

app = Flask(__name__)
app.secret_key = "dev-secret-key-change-in-prod"

init_db()


@app.route("/", methods=["GET", "POST"])
def index():
    orders = list_orders()
    reviews = list_reviews()

    selected_order_id = "ORD-1001"
    customer_message = "Hi, I would like to return this item and get a refund please."
    review_card = None

    if request.method == "POST":
        action = request.form.get("action")
        selected_order_id = request.form.get("order_id", "").strip()
        customer_message = request.form.get("customer_message", "").strip()

        order = get_order(selected_order_id)
        if not order:
            flash(f"Order '{selected_order_id}' not found in SQLite database.", "error")
            return render_template(
                "index.html",
                orders=orders,
                reviews=reviews,
                selected_order_id=selected_order_id,
                customer_message=customer_message,
                review_card=None
            )

        if action == "evaluate":
            rule_res = evaluate_return_request(order, customer_message)
            draft_reply, model_used = generate_grounded_reply(order, customer_message, rule_res)
            review_card = {
                "order": order,
                "rule_res": rule_res,
                "draft_reply": draft_reply,
                "model_used": model_used
            }

        elif action == "save_decision":
            policy_version = request.form.get("policy_version", "")
            system_decision = request.form.get("system_decision", "")
            final_decision = request.form.get("final_decision", "")
            override_reason = request.form.get("override_reason", "").strip()
            final_reply = request.form.get("final_reply", "").strip()

            if system_decision != final_decision and not override_reason:
                flash("Override reason is required when changing the system recommendation.", "error")
                rule_res = evaluate_return_request(order, customer_message)
                review_card = {
                    "order": order,
                    "rule_res": rule_res,
                    "draft_reply": final_reply,
                    "model_used": "reviewer-edited"
                }
            else:
                save_review(
                    order_id=order.order_id,
                    customer_message=customer_message,
                    policy_version=policy_version,
                    system_decision=system_decision,
                    final_decision=final_decision,
                    override_reason=override_reason,
                    final_reply=final_reply
                )
                flash(f"Review saved for {order.order_id} (Final Decision: {final_decision}).", "success")
                return redirect(url_for("index"))

    return render_template(
        "index.html",
        orders=orders,
        reviews=reviews,
        selected_order_id=selected_order_id,
        customer_message=customer_message,
        review_card=review_card
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)