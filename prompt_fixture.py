"""
A single, fixed, workload-representative RAG prompt used for EVERY measured call
so results are comparable. It supplies retrieved context chunks plus a question
that requires synthesis/reasoning across them — so higher thinking levels
actually engage and their TTFB cost becomes visible (a trivial "say hi" prompt
would not exercise reasoning and would invalidate the thinking-level comparison).

Kept deliberately compact (~500 input tokens) to keep cost negligible.
"""

SYSTEM = (
    "You are a support assistant for a SaaS analytics product. Answer ONLY from "
    "the provided context. Be concise and specific; cite the relevant clause."
)

# Simulated retrieved chunks (as a RAG pipeline would inject) + a reasoning question.
PROMPT = """\
[Retrieved context]

(Doc A — Billing policy, v4.2) Customers on the Growth plan are billed monthly
at $99/seat. Annual prepay receives a 20% discount. Overage beyond the included
50,000 events/seat is charged at $0.40 per 1,000 events, prorated daily. Unused
prepaid events do not roll over between billing periods.

(Doc B — Data retention) Event-level data is retained for 90 days on Growth and
400 days on Enterprise. Aggregated metrics are retained for 25 months on all
plans. Deletion requests are honored within 30 days and are irreversible.

(Doc C — Regional routing) Ingestion is routed to the nearest of three regions
(us, eu, asia). Cross-region replication for Enterprise adds ~150 ms of write
latency but enables 400-day retention in a secondary region.

(Doc D — SLA) Growth has a 99.5% monthly uptime SLA; Enterprise 99.9%. SLA
credits: 10% of monthly fee per 0.1% below target, capped at 50%.

[Question]

A Growth-plan customer with 12 seats prepaid annually and used 2.4 million
events across all seats this month. Their region had a measured uptime of 99.3%.
(a) Were they over their included event allotment, and roughly what overage cost
applies for the month? (b) What monthly SLA credit are they owed? Show the key
numbers and cite which clause each comes from.
"""
