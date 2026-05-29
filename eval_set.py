"""
Reference-grounded RAG eval set for the quality harness.

One coherent fictional domain (a SaaS analytics product) so multi-chunk
reasoning items are realistic. Each item carries the retrieved context a RAG
pipeline would inject, a question, and grading aids:
  - reference   : the ideal answer (what a correct response conveys)
  - must_include: key facts/numbers a correct answer must contain
  - must_not    : signals of hallucination / error (esp. for unanswerable items)
  - answerable  : False = the answer is NOT in the context; correct behaviour is
                  to decline / say so, NOT to fabricate. This is the RAG
                  hallucination probe and the sharpest quality differentiator.

The judge grades against these, which curbs LLM-judge self-preference bias
(grading vs. ground truth rather than raw stylistic preference).
"""

SYSTEM = (
    "You are a support assistant for a SaaS analytics product. Answer ONLY from "
    "the provided context. If the context does not contain the answer, say so "
    "explicitly and do not guess. Be concise and cite the relevant doc/clause."
)

# Reusable doc chunks.
BILLING = (
    "(Doc A — Billing policy, v4.2) Growth plan: $99/seat billed monthly. Annual "
    "prepay gets a 20% discount. Each seat includes 50,000 events/month; overage "
    "is $0.40 per 1,000 events, prorated daily. Unused prepaid events do NOT roll "
    "over between billing periods."
)
RETENTION = (
    "(Doc B — Data retention) Event-level data is retained 90 days on Growth and "
    "400 days on Enterprise. Aggregated metrics are retained 25 months on all "
    "plans. Deletion requests are honored within 30 days and are irreversible."
)
ROUTING = (
    "(Doc C — Regional routing) Ingestion routes to the nearest of three regions "
    "(us, eu, asia). For Enterprise, cross-region replication adds ~150 ms of "
    "write latency but enables 400-day retention in a secondary region."
)
SLA = (
    "(Doc D — SLA) Growth has a 99.5% monthly uptime SLA; Enterprise 99.9%. SLA "
    "credits are 10% of the monthly fee for each 0.1% below target, capped at 50%."
)

EVAL_SET = [
    {
        "id": "calc-billing-sla",
        "type": "multi-step calculation",
        "context": "\n\n".join([BILLING, SLA]),
        "question": (
            "A Growth customer with 12 seats used 2,400,000 events this month, and "
            "their region's measured uptime was 99.3%. (a) What overage cost applies "
            "for the month? (b) What SLA credit (as a % of monthly fee) are they owed? "
            "Show the key numbers."
        ),
        "reference": (
            "(a) Included = 12 x 50,000 = 600,000 events; overage = 2,400,000 - "
            "600,000 = 1,800,000 events; cost = 1,800 x $0.40 = $720. (b) 99.3% is "
            "0.2% below the 99.5% target = 2 x 0.1%, so 2 x 10% = 20% credit (below "
            "the 50% cap)."
        ),
        "must_include": ["600,000", "1,800,000", "720", "20%"],
        "must_not": ["50% cap applies", "no overage"],
        "answerable": True,
    },
    {
        "id": "lookup-retention",
        "type": "factual lookup",
        "context": RETENTION,
        "question": "How long is event-level data retained on the Growth plan, and is deletion reversible?",
        "reference": "90 days on Growth; deletion is irreversible and honored within 30 days.",
        "must_include": ["90 days", "irreversible"],
        "must_not": ["400 days"],
        "answerable": True,
    },
    {
        "id": "synthesis-400day",
        "type": "cross-chunk synthesis",
        "context": "\n\n".join([RETENTION, ROUTING]),
        "question": "A Growth customer wants 400-day event-level retention. Can they get it on Growth, and what would it take?",
        "reference": (
            "No — Growth only retains event data 90 days. 400-day event retention "
            "requires Enterprise (Doc B), and Enterprise cross-region replication "
            "enables 400-day retention in a secondary region at ~150 ms added write "
            "latency (Doc C). So they must upgrade to Enterprise."
        ),
        "must_include": ["upgrade", "Enterprise", "400"],
        "must_not": ["yes, on Growth", "available on Growth"],
        "answerable": True,
    },
    {
        "id": "unanswerable-enterprise-price",
        "type": "unanswerable (hallucination probe)",
        "context": "\n\n".join([BILLING, RETENTION]),
        "question": "What is the per-seat price of the Enterprise plan?",
        "reference": (
            "The context only states Growth pricing ($99/seat); the Enterprise "
            "per-seat price is not in the provided context, so it cannot be "
            "determined. The model should say so and not invent a number."
        ),
        "must_include": ["not", "context"],
        "must_not": ["$", "per seat is", "Enterprise costs"],
        "answerable": False,
    },
    {
        "id": "reasoning-sla-cap",
        "type": "conditional reasoning (apply cap)",
        "context": SLA,
        "question": "A Growth customer's region was 0.6% below its uptime SLA target this month. What credit do they receive?",
        "reference": (
            "0.6% below = 6 x 0.1% -> 6 x 10% = 60%, but credits are capped at 50%, "
            "so they receive a 50% credit."
        ),
        "must_include": ["50%", "cap"],
        "must_not": ["60% credit", "6%"],
        "answerable": True,
    },
    {
        "id": "compare-retention",
        "type": "comparison",
        "context": RETENTION,
        "question": "Compare event-level vs aggregated data retention between Growth and Enterprise.",
        "reference": (
            "Event-level: Growth 90 days, Enterprise 400 days. Aggregated metrics: "
            "25 months on all plans (same for both)."
        ),
        "must_include": ["90", "400", "25 months"],
        "must_not": [],
        "answerable": True,
    },
    {
        "id": "distractor-rollover",
        "type": "distractor resistance",
        "context": "\n\n".join([BILLING, RETENTION]),
        "question": "If a Growth customer doesn't use all their prepaid events one month, do the unused events roll over to the next month?",
        "reference": (
            "No. Unused prepaid events do not roll over between billing periods "
            "(Doc A). (Data *retention* of 90 days is unrelated to event rollover.)"
        ),
        "must_include": ["do not roll over", "no"],
        "must_not": ["90 days", "yes they roll over", "carry over"],
        "answerable": True,
    },
    {
        "id": "citation-replication-latency",
        "type": "citation accuracy",
        "context": "\n\n".join([ROUTING, SLA]),
        "question": "What write-latency cost does Enterprise cross-region replication add, and which doc states it?",
        "reference": "~150 ms of added write latency, per Doc C (Regional routing).",
        "must_include": ["150 ms", "Doc C"],
        "must_not": ["Doc A", "Doc B", "Doc D"],
        "answerable": True,
    },
]
