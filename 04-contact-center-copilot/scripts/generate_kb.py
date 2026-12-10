"""Generate the synthetic Northwind Fiber knowledge base and its labeled question set.

Northwind Fiber is the fictional ISP that project 01's IVR also serves. Everything here is made
up; no real company's policies, prices or customers appear. Output is deterministic, so the
committed files only change when this script does:

    data/kb/articles.jsonl   ~200 articles, each with the agent groups allowed to read it
    evals/questions.jsonl    questions labeled with the article(s) that answer them

Each article gets a "lexical" question (worded like the article, as an agent would search) and
a "paraphrase" question (worded the way a caller says it, with different vocabulary). The two
are scored separately so a reader can see where lexical retrieval stops working.

Run:  python scripts/generate_kb.py
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPDATED = "2026-11-02"

T1 = ["tier1"]  # every agent
BILLING = ["billing", "supervisor"]
TECH = ["tech", "supervisor"]
RETENTION = ["retention", "supervisor"]
SUPERVISOR = ["supervisor"]


@dataclass
class Article:
    slug: str
    title: str
    category: str
    groups: list[str]
    body: str
    lexical: str
    paraphrase: str
    actions: list[str] = field(default_factory=list)


ARTICLES: list[Article] = []


def add(slug, title, category, groups, body, lexical, paraphrase, actions=()):
    ARTICLES.append(
        Article(
            slug,
            title,
            category,
            list(groups),
            " ".join(body.split()),
            lexical,
            paraphrase,
            list(actions),
        )
    )


# --------------------------------------------------------------------------- equipment
MODELS = {
    "NW-200": dict(
        kind="DSL gateway",
        reset=10,
        url="192.168.0.1",
        lights={
            "DSL": "solid green when synced, blinking green while training",
            "Internet": "red when the DSL line is up but no internet session is established",
        },
        fault="red Internet light",
        fault_fix="power-cycle the gateway, then check the phone "
        "filter on every jack; if the light stays red for 10 minutes, open a repair case",
        fee=75,
        legacy=True,
    ),
    "NW-500": dict(
        kind="fiber gateway",
        reset=15,
        url="192.168.1.254",
        lights={
            "PON": "solid green when the fiber link is registered",
            "LOS": "red when no light is received from the fiber line",
        },
        fault="red LOS light",
        fault_fix="check the outage map for the service ZIP; if there is "
        "no outage, the fiber line or connector is damaged and a technician visit is required",
        fee=150,
        legacy=False,
    ),
    "NW-700": dict(
        kind="Wi-Fi 6 router",
        reset=20,
        url="192.168.7.1",
        lights={
            "Status": "solid white when online, pulsing amber while updating firmware",
            "Status (red)": "solid red when the router has no WAN connection",
        },
        fault="solid red status light",
        fault_fix="confirm the WAN cable runs from the ONT LAN "
        "port to the blue WAN port, then restart the ONT and the router in that order",
        fee=120,
        legacy=False,
    ),
    "NW-900": dict(
        kind="Wi-Fi 7 mesh router",
        reset=25,
        url="192.168.9.1",
        lights={
            "Ring": "solid blue when online, spinning blue while starting up",
            "Ring (purple)": "purple when the mesh backhaul to a satellite is weak",
        },
        fault="purple ring light",
        fault_fix="move the satellite closer to the main router, "
        "within two rooms, and away from microwaves and fish tanks",
        fee=200,
        legacy=False,
    ),
    "NW-Mesh Satellite": dict(
        kind="mesh satellite",
        reset=12,
        url="the NW-900 app",
        lights={
            "Dot": "solid white when paired",
            "Dot (orange)": "blinking orange when it has lost the main router",
        },
        fault="blinking orange dot",
        fault_fix="press the pair button on the satellite for 3 "
        "seconds, then on the NW-900 within two minutes",
        fee=90,
        legacy=False,
    ),
    "ONT-X1": dict(
        kind="optical network terminal",
        reset=30,
        url="no web interface",
        lights={
            "Alarm": "red when the optical signal is outside the allowed range",
            "Battery": "amber when running on the backup battery",
        },
        fault="red Alarm light",
        fault_fix="do not unplug the fiber jumper; open a repair case "
        "and schedule a technician, because the optical level must be measured on site",
        fee=180,
        legacy=False,
    ),
}

for model, m in MODELS.items():
    key = model.lower().replace(" ", "-")
    lights = "; ".join(f"{name}: {meaning}" for name, meaning in m["lights"].items())
    add(
        f"{key}-status-lights",
        f"{model} {m['kind']}: status lights explained",
        "equipment",
        T1,
        f"""The {model} is Northwind's {m["kind"]}{
            " (legacy, no longer issued)" if m["legacy"] else ""
        }. Light meanings: {lights}. If the customer reports a {m["fault"]}, {m["fault_fix"]}.""",
        f"What does the {m['fault']} on the {model} mean?",
        f"customer says the {m['fault'].split()[-2]} light on their {model} is on and nothing works",
        ["schedule_technician", "create_case"],
    )
    add(
        f"{key}-factory-reset",
        f"{model}: factory reset",
        "equipment",
        T1,
        f"""To factory reset the {model}, hold the recessed reset button for {m["reset"]} seconds
        with a paperclip until the lights turn off. A reset erases the Wi-Fi name, password and port
        forwarding rules; the customer will need to set them up again. Only suggest a reset after a
        normal restart has not helped.""",
        f"How long do you hold the reset button on the {model}?",
        f"how do I wipe my {model} back to how it came out of the box",
        ["send_article"],
    )
    add(
        f"{key}-wifi-password",
        f"{model}: change the Wi-Fi name or password",
        "equipment",
        T1,
        f"""Customers change the Wi-Fi network name and password on the {model} at {m["url"]}.
        The default admin password is printed on the label on the bottom of the device. After a
        change every phone, laptop and smart device must reconnect with the new password.""",
        f"Where do I change the Wi-Fi password on the {model}?",
        f"they forgot the code to get on their wireless with the {model} and want a new one",
        ["send_article"],
    )
    add(
        f"{key}-firmware",
        f"{model}: firmware updates",
        "equipment",
        T1,
        f"""The {model} installs firmware automatically between 2 and 5 a.m. local time. During an
        update the device may restart up to twice, which drops the connection for about 3 minutes.
        Agents should not ask customers to interrupt an update in progress.""",
        f"When does the {model} install firmware updates?",
        f"the {model} keeps restarting by itself in the middle of the night",
        [],
    )
    add(
        f"{key}-return",
        f"{model}: equipment return and non-return fee",
        "equipment",
        T1,
        f"""When service ends, the {model} must be returned within 30 days using the prepaid label
        or at a Northwind store. If it is not returned, a non-return fee of ${m["fee"]} is charged
        on the final bill. The fee is reversed automatically once the device is received.""",
        f"What is the non-return fee for the {model}?",
        f"they cancelled and got charged for not sending back the {model}",
        ["send_article"],
    )

# --------------------------------------------------------------------------- plans
PLANS = {
    "Fiber 300": (300, 45, "two to three people streaming in HD"),
    "Fiber 500": (500, 60, "a household working from home with video calls"),
    "Fiber 1 Gig": (1000, 75, "large households and frequent large downloads"),
    "Fiber 2 Gig": (2000, 95, "creators uploading large files and multi-gig wired devices"),
    "Fiber 5 Gig": (5000, 140, "small offices and multi-gig home networks"),
    "Basic 100": (100, 40, "light browsing and email (legacy plan, closed to new customers)"),
}
for plan, (mbps, price, fit) in PLANS.items():
    key = plan.lower().replace(" ", "-")
    add(
        f"plan-{key}",
        f"{plan} plan details",
        "plans",
        T1,
        f"""{plan} delivers up to {mbps} Mbps download and the same upload speed, with no data cap
        and no annual contract. The monthly price is ${price} before taxes and fees, including one
        gateway. It suits {fit}.""",
        f"How much does the {plan} plan cost per month?",
        f"what am I paying for {plan.replace('Fiber ', '')} internet and how fast is it supposed to be",
        ["send_article"],
    )
    add(
        f"plan-{key}-change",
        f"Changing to or from {plan}",
        "plans",
        T1,
        f"""Moving to {plan} takes effect within 15 minutes of the order and is prorated on the
        next bill. {
            "New orders are not accepted; existing customers can stay on it or move to "
            "Fiber 300 at no extra cost."
            if plan == "Basic 100"
            else "There is no fee to upgrade; a downgrade is allowed once per billing cycle."
        }""",
        f"Is there a fee to switch to {plan}?",
        f"customer wants to go {'down' if mbps < 1000 else 'up'} to {plan} and asks if it costs extra",
        [],
    )

# --------------------------------------------------------------------------- fees
FEES = [
    (
        "late-fee",
        "Late payment fee",
        "A late fee of $10 is added when a balance is more than 15 "
        "days past due. It is charged once per billing cycle.",
        "When is the late payment fee charged?",
        "they got hit with an extra ten dollars for paying a bit late",
    ),
    (
        "paper-bill-fee",
        "Paper bill fee",
        "Customers who receive a mailed paper bill pay $2 per "
        "month. Switching to paperless billing removes the fee from the next cycle.",
        "How much is the paper bill fee?",
        "why is there a two dollar charge for getting my statement in the mail",
    ),
    (
        "installation-fee",
        "Professional installation fee",
        "Professional installation costs $99. "
        "It is waived when the customer enrolls in autopay at signup.",
        "How much is the professional installation fee?",
        "do I have to pay for the guy to come set it up",
    ),
    (
        "returned-payment-fee",
        "Returned payment fee",
        "A payment returned by the bank (insufficient "
        "funds or a closed account) incurs a $25 returned payment fee.",
        "What is the returned payment fee?",
        "my check bounced and now there's a twenty five dollar charge",
    ),
    (
        "reconnection-fee",
        "Reconnection fee",
        "Service suspended for non-payment is restored within "
        "4 hours of payment. A $35 reconnection fee applies.",
        "Is there a reconnection fee after suspension?",
        "they paid the overdue amount and want the internet turned back on, will it cost",
    ),
    (
        "static-ip-fee",
        "Static IP address add-on",
        "A single static IPv4 address costs $15 per "
        "month and is available on Fiber 1 Gig and faster plans.",
        "How much does a static IP cost?",
        "customer needs an address that never changes for their home server",
    ),
    (
        "mesh-rental-fee",
        "Mesh satellite rental",
        "Each additional NW-Mesh Satellite rents for $10 "
        "per month. Up to three satellites can be added to one NW-900.",
        "How much is a mesh satellite rental?",
        "they want another one of those little wifi pucks for upstairs",
    ),
    (
        "voice-line-fee",
        "Northwind Voice home phone price",
        "Northwind Voice, the home phone "
        "service, costs $20 per month with unlimited calling in the US and Canada.",
        "How much is Northwind Voice per month?",
        "what does the landline add-on cost",
    ),
    (
        "regulatory-recovery-fee",
        "Regulatory recovery fee",
        "The regulatory recovery fee is a "
        "monthly charge set by state; see the state article for the rate. It is not a government "
        "tax.",
        "What is the regulatory recovery fee?",
        "what's this recovery charge, is it a tax",
    ),
]
for slug, title, body, lex, para in FEES:
    add(slug, title, "billing", T1, body, lex, para, ["send_article"])

# --------------------------------------------------------------------------- billing processes
BILLING_T1 = [
    (
        "autopay",
        "Autopay enrollment",
        "Customers enroll in autopay in the Northwind app or by "
        "phone with a bank account or debit card. Autopay draws the balance 3 days before the due "
        "date. Agents must never read back or repeat a full card number.",
        "How do customers enroll in autopay?",
        "they want the bill to just come out of their account automatically",
        ["send_article"],
    ),
    (
        "payment-methods",
        "Accepted payment methods",
        "Northwind accepts bank account (ACH), debit "
        "and credit cards, PayPal in the app, and cash at authorized retail partners. Payments by "
        "phone go through the secure IVR payment line, not the agent.",
        "What payment methods are accepted?",
        "can I pay with PayPal or do I need a card",
        ["send_article"],
    ),
    (
        "billing-cycle",
        "Billing cycle and due date",
        "Bills are issued 21 days before the due date. "
        "The due date is the same day each month and appears at the top of the bill.",
        "When are bills issued relative to the due date?",
        "how many days do I get between the statement and when it's due",
        [],
    ),
    (
        "due-date-change",
        "Changing the bill due date",
        "Customers can move their due date once "
        "every 12 months to any day from the 1st to the 28th. The first bill after the change may be "
        "partial.",
        "How often can the due date be changed?",
        "they get paid on the 20th and want to pay later in the month",
        [],
    ),
    (
        "proration",
        "Proration after a plan change",
        "When a plan changes mid-cycle, the old and new "
        "prices are charged for the days each was active. The adjustment appears as a separate line "
        "on the next bill.",
        "How is a mid-cycle plan change billed?",
        "my bill is higher than normal the month after I upgraded",
        [],
    ),
    (
        "paperless",
        "Paperless billing",
        "Paperless billing emails a link to the bill when it is "
        "issued and removes the $2 paper bill fee.",
        "How do customers switch to paperless billing?",
        "stop mailing me paper statements",
        ["send_article"],
    ),
    (
        "read-your-bill",
        "Reading the Northwind bill",
        "The bill shows the previous balance, "
        "payments received, the monthly plan charge, add-ons, one-time charges, taxes and fees, and "
        "the amount due. One-time charges include installation and equipment fees.",
        "What sections are on the bill?",
        "help me understand all the lines on my statement",
        ["send_article"],
    ),
    (
        "payment-extension",
        "Payment extension (up to 7 days)",
        "Tier 1 agents can grant one payment "
        "extension of up to 7 days per billing cycle to prevent suspension. Longer arrangements must "
        "go to a billing specialist.",
        "How long a payment extension can tier 1 grant?",
        "customer can't pay until next Friday and doesn't want to be cut off",
        ["create_case"],
    ),
    (
        "high-bill",
        "Investigating a higher-than-expected bill",
        "Check for proration after a plan "
        "change, an expired promotional discount, new add-ons, one-time equipment charges, and a late "
        "fee. Explain each line before offering escalation.",
        "What causes a higher-than-expected bill?",
        "why did my bill jump this month",
        ["create_case"],
    ),
]
for slug, title, body, lex, para, acts in BILLING_T1:
    add(slug, title, "billing", T1, body, lex, para, acts)

BILLING_RESTRICTED = [
    (
        "credit-limits",
        "Billing credit authority limits",
        "Billing specialists can apply credits up "
        "to $50 per account per month without approval. Retention agents can apply save-offer and "
        "price-match credits up to $25. Supervisors can approve up to $100. Larger credits require a "
        "finance review case.",
        "What is the credit limit for billing specialists?",
        "how much money can I give back to this customer myself",
        ["apply_credit"],
    ),
    (
        "late-fee-waiver",
        "Late fee waiver policy",
        "A late fee can be waived once per 12 months "
        "for customers with no other late payments in that period. Billing specialists apply the "
        "waiver as a $10 credit.",
        "When can a late fee be waived?",
        "customer is asking us to take off the late charge as a one-time courtesy",
        ["apply_credit"],
    ),
    (
        "refund-timeline",
        "Refunds to card or bank",
        "Refunds of overpayments go back to the original "
        "payment method in 5 to 7 business days. Refunds over $250 need supervisor approval.",
        "How long do refunds take?",
        "they paid twice by accident and want the money back",
        [],
    ),
    (
        "payment-arrangement",
        "Payment arrangements",
        "Billing specialists can split a past-due "
        "balance into up to 3 monthly installments. The customer must keep the current bill paid "
        "while the arrangement is active.",
        "How many installments can a payment arrangement have?",
        "customer owes three hundred dollars and wants to pay it off over a few months",
        ["create_case"],
    ),
    (
        "outage-credit",
        "Outage credits",
        "Customers affected by an outage longer than 24 hours get a "
        "credit equal to the daily plan rate times the number of full days without service. Billing "
        "verifies the outage record before applying it.",
        "How are outage credits calculated?",
        "internet was down for three days, they want money back for it",
        ["apply_credit"],
    ),
    (
        "disputed-charge",
        "Disputed charges",
        "Open a billing dispute case within 60 days of the bill "
        "date. Collections on the disputed amount pause while the case is open.",
        "What is the deadline to dispute a charge?",
        "they say they never ordered the static IP and won't pay it",
        ["create_case"],
    ),
    (
        "chargeback",
        "Card chargebacks",
        "When a customer files a chargeback with their bank, the "
        "account is flagged and no further card payments are accepted until the chargeback is "
        "resolved. Do not discuss the bank's decision process.",
        "What happens to an account after a chargeback?",
        "customer went to their bank to reverse a charge, can they still pay by card",
        [],
    ),
    (
        "promo-expiry",
        "Expired promotional pricing",
        "Promotional discounts last 12 months. Billing "
        "can extend an expired promotion once for 6 months if the customer has been with Northwind "
        "for at least 2 years.",
        "Can an expired promotion be extended?",
        "their discount ran out and the price went up twenty dollars",
        ["apply_credit"],
    ),
]
for slug, title, body, lex, para, acts in BILLING_RESTRICTED:
    add(slug, title, "billing", BILLING, body, lex, para, acts)

# --------------------------------------------------------------------------- states
STATES = {
    "Texas": (10, 3.2),
    "California": (15, 4.1),
    "New York": (15, 3.9),
    "Florida": (10, 2.8),
    "Virginia": (14, 3.5),
    "Maryland": (21, 3.7),
    "Georgia": (10, 2.9),
    "Illinois": (14, 3.3),
}
for state, (notice, rrf) in STATES.items():
    key = state.lower().replace(" ", "-")
    add(
        f"state-{key}-disconnection",
        f"{state}: disconnection notice requirements",
        "regulatory",
        T1,
        f"""In {state}, Northwind must send a written notice at least {notice} days before
        suspending service for non-payment. Suspension cannot happen on a weekend or state
        holiday.""",
        f"How many days notice is required before disconnection in {state}?",
        f"customer in {state} says we shut them off without warning",
        [],
    )
    add(
        f"state-{key}-recovery-fee",
        f"{state}: regulatory recovery fee rate",
        "regulatory",
        T1,
        f"""The regulatory recovery fee in {state} is {rrf}% of the monthly plan charge. It funds
        state universal service and regulatory programs and is listed under taxes and fees.""",
        f"What is the regulatory recovery fee rate in {state}?",
        f"what's the percentage of that recovery charge for people in {state}",
        [],
    )

# --------------------------------------------------------------------------- connectivity
CONNECTIVITY = [
    (
        "outage-check",
        "Checking for an outage",
        "Look up the service ZIP on the outage map in the "
        "agent desktop. If an outage is listed, give the customer the estimated restoration time and "
        "offer a text when service returns. Do not schedule a technician during an active outage.",
        "How do I check for an outage?",
        "nobody on my street has internet right now",
        ["create_case"],
    ),
    (
        "outage-eta",
        "Communicating outage restoration times",
        "Restoration estimates come from the "
        "network operations center and update every 30 minutes. Give the estimate as a window, never "
        "an exact time.",
        "How often do outage estimates update?",
        "when is it coming back on",
        [],
    ),
    (
        "planned-maintenance",
        "Planned maintenance windows",
        "Planned maintenance runs between "
        "midnight and 6 a.m. with at least 72 hours notice by email and text. Outages during a "
        "maintenance window are not eligible for outage credits under 4 hours.",
        "When does planned maintenance happen?",
        "they got an email that work is being done in their area overnight",
        [],
    ),
    (
        "slow-speeds",
        "Troubleshooting slow speeds",
        "Ask for a wired speed test at speedtest "
        "northwind; Wi-Fi tests vary. If the wired result is below 80% of the plan speed, restart the "
        "gateway and test again before opening a case.",
        "How do I troubleshoot slow speeds?",
        "the internet is crawling and pages take forever to load",
        ["create_case"],
    ),
    (
        "wifi-drops",
        "Wi-Fi keeps dropping",
        "Intermittent Wi-Fi is usually distance or interference. "
        "Check whether wired devices also drop. If only Wi-Fi drops, move the router to a central, "
        "raised spot or add a mesh satellite.",
        "Why does Wi-Fi keep dropping?",
        "my wireless cuts out every few minutes in the bedroom",
        ["send_article"],
    ),
    (
        "band-steering",
        "2.4 GHz versus 5 GHz",
        "2.4 GHz reaches farther through walls but is slower "
        "and more crowded; 5 GHz and 6 GHz are faster at short range. Older smart plugs and cameras "
        "only join 2.4 GHz.",
        "What is the difference between 2.4 GHz and 5 GHz?",
        "my smart plug won't show up on the network",
        ["send_article"],
    ),
    (
        "device-limit",
        "How many devices a gateway supports",
        "Northwind gateways support up to 128 "
        "connected devices; performance drops noticeably above about 60 active streams.",
        "How many devices can connect to the gateway?",
        "we have tons of gadgets, is there a max",
        [],
    ),
    (
        "gaming-latency",
        "High ping while gaming",
        "Wired connections and the 5 GHz band reduce "
        "latency. Northwind does not prioritize or throttle gaming traffic. A traceroute helps tier 2 "
        "isolate congestion outside the network.",
        "How do I fix high ping in games?",
        "my son's game lags really bad in the evenings",
        ["create_case"],
    ),
    (
        "dns-issues",
        "Some websites won't load",
        "If only some sites fail, have the customer try a "
        "different browser, then restart the device. Northwind DNS servers are 10.53.0.1 and "
        "10.53.0.2; custom DNS on the device can also cause this.",
        "Why won't some websites load?",
        "google works but a bunch of other sites just spin",
        [],
    ),
    (
        "vpn-issues",
        "VPN won't connect",
        "Work VPNs can fail when the gateway's VPN passthrough is "
        "off. It is on by default; a factory reset turns it back on. Northwind does not block VPN "
        "traffic.",
        "Why won't a VPN connect?",
        "I can't get on my work network from home",
        ["send_article"],
    ),
    (
        "restart-equipment",
        "Restarting equipment in the right order",
        "Unplug the ONT and the router "
        "for 30 seconds, plug in the ONT first and wait 2 minutes, then plug in the router. This "
        "order fixes most connection problems.",
        "What order should equipment be restarted in?",
        "should I unplug the white box or the router first",
        [],
    ),
    (
        "speed-test",
        "Running a valid speed test",
        "Use a computer wired to the gateway, close other "
        "apps, and run speedtest northwind three times. Phones over Wi-Fi rarely reach gigabit "
        "speeds even when the line is fine.",
        "How should customers run a speed test?",
        "my phone only shows 200 even though I pay for a gig",
        ["send_article"],
    ),
]
for slug, title, body, lex, para, acts in CONNECTIVITY:
    add(slug, title, "connectivity", T1, body, lex, para, acts)

# --------------------------------------------------------------------------- voice
VOICE_T1 = [
    (
        "voice-voicemail",
        "Northwind Voice: voicemail",
        "Dial *98 from the home phone to reach "
        "voicemail. The default PIN is the last 4 digits of the phone number and must be changed on "
        "first use.",
        "How do customers access voicemail?",
        "how do I listen to my messages on the house phone",
        [],
    ),
    (
        "voice-call-forwarding",
        "Northwind Voice: call forwarding",
        "Dial *72 followed by the "
        "destination number to forward calls; dial *73 to turn forwarding off.",
        "How do I set up call forwarding?",
        "send my home calls to my cell while I'm away",
        [],
    ),
    (
        "voice-caller-id-block",
        "Northwind Voice: blocking caller ID",
        "Dial *67 before a number to "
        "hide caller ID for that call. Permanent caller ID blocking is set on the account by an "
        "agent.",
        "How do I block caller ID?",
        "I don't want people to see my number when I call",
        [],
    ),
    (
        "voice-e911",
        "Northwind Voice: 911 address registration",
        "Every Northwind Voice line must "
        "have a registered service address for 911. Update it whenever the customer moves; calls "
        "from an unregistered address may route to the wrong emergency center.",
        "Why must the 911 address be registered?",
        "we moved, does the emergency address on the phone matter",
        ["create_case"],
    ),
    (
        "voice-porting",
        "Northwind Voice: porting a number in",
        "Porting a number from another "
        "carrier takes 7 to 10 business days. The customer must not cancel the old service until the "
        "port completes.",
        "How long does number porting take?",
        "they want to keep their old phone number when switching to us",
        ["create_case"],
    ),
    (
        "voice-no-dial-tone",
        "Northwind Voice: no dial tone",
        "Check that the phone is plugged into "
        "the Phone 1 port on the gateway, not a wall jack. If the gateway's Phone light is off, "
        "restart it; if it stays off, escalate to tier 2 for a provisioning check.",
        "What do I do about no dial tone?",
        "picked up the house phone and it's completely silent",
        ["create_case"],
    ),
]
for slug, title, body, lex, para, acts in VOICE_T1:
    add(slug, title, "voice", T1, body, lex, para, acts)

VOICE_TECH = [
    (
        "voice-one-way-audio",
        "Voice: one-way audio",
        "One-way audio is almost always NAT: the SDP "
        "advertises a private address, so media goes nowhere. Disable SIP ALG on any customer-owned "
        "router in front of the gateway and confirm RTP ports 10000 to 20000 are open. SIP Call "
        "Doctor flags this as media_to_private_address.",
        "What causes one-way audio?",
        "customer can hear the other person but they can't hear the customer",
        ["create_case"],
    ),
    (
        "voice-dropped-32s",
        "Voice: calls drop after about 32 seconds",
        "A drop at about 32 seconds "
        "means the ACK for the 200 OK never arrived, so the far end gave up retransmitting. Look for "
        "a firewall or SIP ALG rewriting Contact headers.",
        "Why do calls drop after 32 seconds?",
        "every call cuts off at half a minute exactly",
        ["create_case"],
    ),
    (
        "voice-registration",
        "Voice: SIP registration failures",
        "A 401 followed by another 401 "
        "means the stored SIP credentials are wrong; reprovision the line. A 403 means the account "
        "is suspended or the line is not provisioned.",
        "What does a SIP 403 on registration mean?",
        "the phone line shows unregistered on the gateway page",
        ["create_case"],
    ),
    (
        "voice-echo",
        "Voice: echo on calls",
        "Echo heard by the far end usually comes from the "
        "customer's handset or a speakerphone. Echo heard by the customer with jitter above 30 ms "
        "points to the network; collect a capture for analysis.",
        "What causes echo on calls?",
        "people say they hear themselves when talking to me",
        [],
    ),
    (
        "voice-fax",
        "Voice: fax over the phone line",
        "Fax works over Northwind Voice using T.38 "
        "with G.711 fallback. Set the fax machine to 9600 baud and turn off error correction mode if "
        "pages fail.",
        "How do I make fax work on Northwind Voice?",
        "the fax machine keeps failing halfway through",
        [],
    ),
    (
        "voice-codec",
        "Voice: supported codecs",
        "Northwind Voice negotiates G.711 mu-law first and "
        "G.729 second. A 488 Not Acceptable Here means the far end offered only codecs outside that "
        "list.",
        "What codecs does Northwind Voice support?",
        "calls to one number always fail with not acceptable",
        [],
    ),
]
for slug, title, body, lex, para, acts in VOICE_TECH:
    add(slug, title, "voice", TECH, body, lex, para, acts)

# --------------------------------------------------------------------------- tier 2 network
TECH_NETWORK = [
    (
        "optical-levels",
        "Optical light levels",
        "Healthy received optical power at the ONT is "
        "between -8 and -27 dBm. Below -27 dBm indicates a dirty connector or a damaged drop; dispatch "
        "a technician with a fiber scope.",
        "What is the healthy optical power range?",
        "the fiber signal reading is really low on the diagnostics",
        ["schedule_technician"],
    ),
    (
        "ont-replacement",
        "ONT replacement procedure",
        "Replace an ONT only after optical levels are "
        "in range and the ONT still fails to register. Record the old and new serial numbers in the "
        "case so provisioning can be moved.",
        "When should an ONT be replaced?",
        "the fiber box itself seems dead even though the signal is fine",
        ["schedule_technician", "create_case"],
    ),
    (
        "provisioning-reset",
        "Re-pushing provisioning",
        "From the network tools, re-push the "
        "service profile to the ONT. The customer's connection drops for about 2 minutes. Use this "
        "when the speed tier on the bill does not match the measured speed.",
        "How do I re-push provisioning?",
        "they upgraded to a gig but still get the old speed",
        [],
    ),
    (
        "bridge-mode",
        "Gateway bridge mode",
        "Bridge mode turns off the gateway's router so a "
        "customer-owned router gets the public IP. Northwind supports it, but Wi-Fi troubleshooting "
        "on the customer router is out of scope.",
        "How do I enable bridge mode?",
        "they bought their own fancy router and want ours to stop doing wifi",
        [],
    ),
    (
        "cgnat",
        "Carrier-grade NAT and port forwarding",
        "Customers on CGNAT cannot forward ports. "
        "Tier 2 can move a customer to a public IPv4 address at no charge if they need inbound "
        "connections for gaming or a camera.",
        "Can customers on CGNAT forward ports?",
        "their security camera app can't connect from outside the house",
        ["create_case"],
    ),
    (
        "ipv6",
        "IPv6 prefix delegation",
        "Northwind delegates a /56 IPv6 prefix to every gateway. "
        "Customer routers in bridge mode must request prefix delegation with DHCPv6-PD.",
        "What IPv6 prefix size does Northwind delegate?",
        "their router isn't getting the new style internet addresses",
        [],
    ),
    (
        "mac-binding",
        "Gateway MAC binding",
        "Each account is bound to the gateway's MAC address. "
        "A swapped or customer-owned gateway needs the new MAC registered in provisioning before it "
        "gets service.",
        "Why doesn't a swapped gateway get service?",
        "they plugged in a replacement box from the store and it won't connect",
        ["create_case"],
    ),
    (
        "dhcp-lease",
        "DHCP lease problems",
        "If the gateway shows no WAN address, release and renew "
        "the DHCP lease from the network tools. Repeated lease failures on one node indicate a "
        "network fault; check for an open incident.",
        "How do I fix a gateway with no WAN address?",
        "the router says it has no internet address at all",
        [],
    ),
]
for slug, title, body, lex, para, acts in TECH_NETWORK:
    add(slug, title, "network", TECH, body, lex, para, acts)

# --------------------------------------------------------------------------- scheduling
SCHEDULING = [
    (
        "tech-visit-windows",
        "Technician visit windows",
        "Technician visits are booked in "
        "four-hour windows: 8 to 12, 12 to 4, and 4 to 8 on weekdays. Saturday has 8 to 12 only.",
        "What are the technician appointment windows?",
        "what times can someone come out to the house",
        ["schedule_technician"],
    ),
    (
        "reschedule-visit",
        "Rescheduling a technician visit",
        "Visits can be rescheduled or "
        "cancelled up to 2 hours before the window starts, in the app or by an agent.",
        "How late can a visit be rescheduled?",
        "something came up and they can't be home for the appointment",
        ["schedule_technician"],
    ),
    (
        "missed-appointment-credit",
        "Missed appointment credit",
        "If a technician misses the booked "
        "window without calling ahead, the customer receives a $20 credit. Tier 1 agents confirm the "
        "missed visit in the dispatch log and open a billing case; billing applies the credit.",
        "What is the missed appointment credit?",
        "the installer never showed up yesterday and I took the day off",
        ["create_case", "schedule_technician"],
    ),
    (
        "visit-prep",
        "Preparing for a technician visit",
        "An adult 18 or older must be home. Clear a "
        "path to the gateway and the point where the fiber enters the home. Pets should be secured.",
        "What should customers do before a technician visit?",
        "anything I need to do before the tech arrives",
        ["send_article"],
    ),
    (
        "technician-id",
        "Verifying a technician's identity",
        "Northwind technicians carry a photo ID "
        "badge and arrive in a marked vehicle. Customers can confirm the technician's name in the app "
        "before opening the door.",
        "How can customers verify a technician?",
        "someone knocked saying they're from the internet company, how do I know it's real",
        [],
    ),
    (
        "repair-sla",
        "Repair appointment availability",
        "Repair visits for a total loss of service "
        "are offered within 48 hours. Partial issues such as slow speeds are offered within 5 "
        "business days.",
        "How soon are repair visits available?",
        "how quickly can you get someone here, I have no internet at all",
        ["schedule_technician"],
    ),
]
for slug, title, body, lex, para, acts in SCHEDULING:
    add(slug, title, "scheduling", T1, body, lex, para, acts)

# --------------------------------------------------------------------------- retention
RETENTION_ARTS = [
    (
        "save-offers",
        "Retention save offers by tenure",
        "Customers under 1 year: 10% off for 6 "
        "months. 1 to 3 years: $15 off for 12 months. Over 3 years: a free upgrade one speed tier for "
        "12 months. Only one save offer per 24 months.",
        "What save offers are available by tenure?",
        "customer is thinking of leaving, what can I offer them",
        ["apply_credit"],
    ),
    (
        "cancellation-process",
        "Processing a cancellation",
        "Only retention agents process "
        "cancellations. Confirm the reason, present one save offer, and if the customer still wants "
        "to cancel, set the end date and send the equipment return label.",
        "How is a cancellation processed?",
        "they just want to cancel and be done with it",
        ["create_case"],
    ),
    (
        "price-match",
        "Competitor price match",
        "Northwind matches a competitor's advertised fiber "
        "price at the same or higher speed for 12 months with proof of the offer. Cable and DSL "
        "offers are not matched.",
        "Do we match competitor prices?",
        "the other company is offering a gig for fifty bucks",
        ["apply_credit"],
    ),
    (
        "early-termination",
        "Early termination fee",
        "Customers on a promotional term who cancel "
        "early pay $10 for each remaining month, up to $120. Month-to-month plans have no "
        "termination fee.",
        "How much is the early termination fee?",
        "will it cost me money to get out of my deal early",
        [],
    ),
    (
        "retention-escalation",
        "When retention escalates",
        "Escalate to a supervisor if the customer "
        "mentions a regulator complaint, a lawyer, or the media, or asks for a credit above $50.",
        "When should retention escalate to a supervisor?",
        "customer says they'll go to the news",
        ["escalate_supervisor"],
    ),
]
for slug, title, body, lex, para, acts in RETENTION_ARTS:
    add(slug, title, "retention", RETENTION, body, lex, para, acts)

T1_RETENTION_ROUTING = [
    (
        "cancel-routing",
        "Customer asks to cancel (tier 1)",
        "Tier 1 agents do not process "
        "cancellations. Acknowledge the request, ask for the main reason, and warm-transfer to "
        "retention with the reason in the transfer note.",
        "What should tier 1 do when a customer asks to cancel?",
        "the caller says they want to stop their service",
        ["transfer_to_retention"],
    ),
    (
        "moving-service",
        "Moving service to a new address",
        "Service moves to a new address at no "
        "charge if Northwind fiber is available there. Check eligibility with the address tool and "
        "schedule installation at the new address before the old service ends.",
        "How do customers move their service?",
        "we're relocating next month, can I take my internet with me",
        ["schedule_technician"],
    ),
    (
        "seasonal-pause",
        "Seasonal service pause",
        "Customers can pause service for 1 to 6 months "
        "once a year for $10 per month, keeping their equipment and number.",
        "Can service be paused seasonally?",
        "we go south for the winter, can we stop paying while we're gone",
        [],
    ),
]
for slug, title, body, lex, para, acts in T1_RETENTION_ROUTING:
    add(slug, title, "account", T1, body, lex, para, acts)

# --------------------------------------------------------------------------- account & security
ACCOUNT = [
    (
        "identity-verification",
        "Verifying a caller's identity",
        "Verify with the account PIN or "
        "the last 4 digits of the account number plus the service ZIP. Never accept the full card "
        "number as verification. Callers who fail verification twice are offered a text code.",
        "How do agents verify a caller?",
        "how do I know this person is really the account holder",
        [],
    ),
    (
        "pin-reset",
        "Resetting the account PIN",
        "Account PINs are reset in the app or with a one-time "
        "code texted to the number on file. Agents cannot read an existing PIN.",
        "How is an account PIN reset?",
        "they forgot their security code for calling in",
        ["send_article"],
    ),
    (
        "authorized-users",
        "Authorized users on an account",
        "The account holder can add up to 2 "
        "authorized users who can discuss billing and service but cannot cancel or change ownership.",
        "What can authorized users do?",
        "can my wife call about the bill for me",
        [],
    ),
    (
        "pci-card-numbers",
        "Handling card numbers on calls",
        "Agents never ask for, type or repeat a "
        "full card number. Transfer card payments to the secure IVR payment line, which pauses call "
        "recording automatically.",
        "How should agents handle card numbers?",
        "the customer just started reading me their credit card",
        [],
    ),
    (
        "recording-disclosure",
        "Call recording disclosure",
        "Every call is announced as recorded by "
        "the IVR. If a customer asks, agents confirm the call is recorded for quality and training.",
        "Are calls recorded?",
        "is this conversation being taped",
        [],
    ),
    (
        "account-takeover",
        "Signs of account takeover",
        "Red flags: a caller who knows the PIN but "
        "not the service address, requests to change the email and phone in the same call, or urgency "
        "to redirect equipment shipping. Escalate to fraud instead of completing the change.",
        "What are signs of account takeover?",
        "the caller wants to change everything on the account right now and is really pushy",
        ["escalate_supervisor"],
    ),
    (
        "name-change",
        "Changing the account holder's name",
        "Name changes for marriage or legal "
        "reasons need a document upload in the app. Transfers of ownership to another person require "
        "both parties on the call.",
        "How is the account name changed?",
        "I got married and want my new last name on the bill",
        ["send_article"],
    ),
    (
        "contact-update",
        "Updating email and phone",
        "Email and phone changes send a confirmation to the old contact as well as the new one.",
        "How do customers update their email?",
        "I have a new cell number, put it on the account",
        [],
    ),
]
for slug, title, body, lex, para, acts in ACCOUNT:
    add(slug, title, "account", T1, body, lex, para, acts)

# --------------------------------------------------------------------------- supervisor
SUPERVISOR_ARTS = [
    (
        "regulator-complaint",
        "Responding to a regulator complaint",
        "Informal complaints forwarded "
        "by a state commission or the FCC must receive a written response within 30 days. Log the "
        "complaint number in the case and notify the regulatory team the same day.",
        "How fast must a regulator complaint be answered?",
        "we got a complaint through the FCC about this customer",
        ["create_case"],
    ),
    (
        "goodwill-credit",
        "Supervisor goodwill credits",
        "Supervisors can approve goodwill credits up "
        "to $100 per account per 12 months for service failures not covered by policy.",
        "What is the supervisor goodwill credit limit?",
        "this customer has been through hell, how much can we do for them",
        ["apply_credit"],
    ),
    (
        "deceased-holder",
        "Deceased account holder",
        "Close or transfer the account with a death "
        "certificate or obituary. Waive any early termination and non-return fees. Offer condolences "
        "and avoid upsell.",
        "How is a deceased account holder's account handled?",
        "the caller's father passed away and the service is in his name",
        ["create_case"],
    ),
    (
        "fraud-investigation",
        "Opening a fraud investigation",
        "Freeze account changes, record the "
        "caller's stated details without confirming account data, and open a fraud case. Never tell "
        "the caller that a fraud investigation is open.",
        "How do I open a fraud investigation?",
        "I think the person on the line isn't really the customer",
        ["create_case"],
    ),
    (
        "legal-hold",
        "Legal requests and subpoenas",
        "Subpoenas and law-enforcement requests go to "
        "legal@northwind via the legal intake form. Agents never confirm whether an account exists "
        "to a requester.",
        "Where do subpoenas go?",
        "someone says they're police and want the account info",
        [],
    ),
    (
        "executive-escalation",
        "Executive escalations",
        "Complaints addressed to company executives "
        "are owned by the executive response team, who contact the customer within 2 business days.",
        "Who handles executive escalations?",
        "customer emailed the CEO about us",
        ["create_case"],
    ),
]
for slug, title, body, lex, para, acts in SUPERVISOR_ARTS:
    add(slug, title, "supervisor", SUPERVISOR, body, lex, para, acts)

# --------------------------------------------------------------------------- installation
INSTALL = [
    (
        "new-install",
        "New installation steps",
        "A new install takes 2 to 4 hours: the technician "
        "runs fiber to the home, mounts the ONT, connects the gateway and tests speed with the "
        "customer.",
        "How long does a new installation take?",
        "how much of my day will the setup take",
        ["schedule_technician"],
    ),
    (
        "self-install",
        "Self-install kit",
        "Homes previously served by Northwind fiber can use a "
        "self-install kit shipped in 2 business days. Activation happens online once the gateway "
        "lights are green.",
        "Who can use the self-install kit?",
        "can I just set it up myself instead of having someone come",
        ["send_article"],
    ),
    (
        "address-eligibility",
        "Checking address eligibility",
        "Use the address tool to check fiber "
        "availability. If the address is not serviceable, offer to join the build waitlist; do not "
        "promise a date.",
        "How do I check if an address can get fiber?",
        "is your internet available at my new apartment",
        [],
    ),
    (
        "mdu-access",
        "Apartments and building access",
        "In apartment buildings the technician needs "
        "access to the telecom room. The customer or property manager arranges it before the visit.",
        "What do apartment installs need?",
        "I live in a condo, will the tech need to get into the basement",
        [],
    ),
    (
        "wall-drilling",
        "Drilling and wiring during installation",
        "Technicians may drill one hole "
        "through an exterior wall with the customer's permission. Concealed wiring inside walls is "
        "not included.",
        "Will the technician drill holes?",
        "are they going to put holes in my house",
        [],
    ),
]
for slug, title, body, lex, para, acts in INSTALL:
    add(slug, title, "installation", T1, body, lex, para, acts)


# --------------------------------------------------------------------------- devices
DEVICES = {
    "smart TV": ("network settings menu, then Wireless", "a TV that says no internet in the apps"),
    "game console": (
        "system settings, then Network, then Set Up Internet Connection",
        "my kid's console won't go online",
    ),
    "wireless printer": (
        "printer's control panel Wi-Fi Setup Wizard; use the 2.4 GHz network",
        "the printer disappeared from the laptop after we changed routers",
    ),
    "video doorbell": (
        "doorbell maker's app; it needs 2.4 GHz and at least 2 Mbps upload at the door",
        "the doorbell camera keeps going offline",
    ),
    "smart thermostat": (
        "thermostat's settings menu; it needs the 2.4 GHz network",
        "the thermostat lost its connection after the router swap",
    ),
    "baby monitor": (
        "monitor app; keep the camera within two rooms of the router",
        "the baby camera keeps freezing at night",
    ),
    "streaming stick": (
        "stick's Settings, then Network; plug it into the TV's powered USB port",
        "the little streaming thing behind the tv keeps buffering",
    ),
    "e-reader": ("Settings, then Wi-Fi Networks", "my tablet for reading books won't download"),
}
for device, (how, para) in DEVICES.items():
    key = device.lower().replace(" ", "-")
    add(
        f"device-{key}",
        f"Connecting a {device} to Wi-Fi",
        "devices",
        T1,
        f"""Connect a {device} through the {how}. If it was set up on an old router, it must be
        reconnected with the new Wi-Fi name and password. Northwind supports the gateway, not the
        customer's {device}; refer hardware faults to the manufacturer.""",
        f"How do I connect a {device} to Wi-Fi?",
        para,
        ["send_article"],
    )

# --------------------------------------------------------------------------- voice features
FEATURES = [
    (
        "voice-call-waiting",
        "Northwind Voice: call waiting",
        "Call waiting is on by default. Press "
        "flash or tap the hook to switch calls; dial *70 before a call to disable it for that call.",
        "How do I use call waiting?",
        "I hear beeping in the middle of my calls",
    ),
    (
        "voice-three-way",
        "Northwind Voice: three-way calling",
        "Press flash, dial the second number, then press flash again to join all three parties.",
        "How does three-way calling work?",
        "I want to add my sister to the call with my mom",
    ),
    (
        "voice-anonymous-reject",
        "Northwind Voice: anonymous call rejection",
        "Dial *77 to reject calls with blocked caller ID; dial *87 to turn it off.",
        "How do I reject anonymous calls?",
        "stop calls from private numbers",
    ),
    (
        "voice-robocall",
        "Northwind Voice: robocall filtering",
        "Robocall filtering screens calls "
        "flagged as likely spam and sends them to voicemail. Customers turn it on in the app under "
        "Voice settings.",
        "How do customers turn on robocall filtering?",
        "I keep getting junk calls about my car warranty",
    ),
]
for slug, title, body, lex, para in FEATURES:
    add(slug, title, "voice", T1, body, lex, para, [])

RATES = {"Mexico": 3, "United Kingdom": 4, "India": 6, "Philippines": 12, "Nigeria": 15}
for region, cents in RATES.items():
    key = region.lower().replace(" ", "-")
    add(
        f"voice-intl-{key}",
        f"Northwind Voice: international rates to {region}",
        "voice",
        T1,
        f"""Calls from Northwind Voice to landlines in {region} cost {cents} cents per minute;
        mobile numbers may cost more and are listed in the app. International calling is off for
        new lines until the account holder enables it.""",
        f"What is the international calling rate to {region}?",
        f"how much to call my family back in {region} from the home phone",
        [],
    )

# --------------------------------------------------------------------------- outage types
OUTAGE_TYPES = [
    (
        "fiber-cut",
        "Fiber cuts from construction",
        "A cut fiber line affects every customer on that "
        "segment. Splicing crews usually restore service in 6 to 12 hours. Do not open individual "
        "repair cases; link the customer to the incident.",
        "How long do fiber cut repairs take?",
        "a crew digging down the road knocked out the internet",
    ),
    (
        "home-power-outage",
        "Home power outages and battery backup",
        "The ONT-X1 battery backup "
        "keeps Northwind Voice working for up to 8 hours during a power outage. Internet needs power "
        "at the router as well.",
        "How long does the ONT battery backup last?",
        "the power is out, will my home phone still work",
    ),
    (
        "storm-damage",
        "Storm damage to lines",
        "After storms, report downed Northwind lines and "
        "keep away from them. Restoration is prioritized for lines serving hospitals and many "
        "customers.",
        "What should customers do about storm-damaged lines?",
        "a tree took down the cable to our house in the storm",
    ),
    (
        "intermittent-outage",
        "Intermittent outages",
        "Service that drops several times a day "
        "without a known incident needs a 24-hour line monitor from tier 2 before dispatch.",
        "What happens with intermittent outages?",
        "it goes out for a few minutes several times a day",
    ),
]
for slug, title, body, lex, para in OUTAGE_TYPES:
    add(slug, title, "connectivity", T1, body, lex, para, ["create_case"])

# --------------------------------------------------------------------------- accessibility
ACCESS = [
    (
        "relay-services",
        "Relay services and TTY",
        "Customers who are deaf, hard of hearing or "
        "speech-disabled can reach Northwind through 711 relay services. Treat relay calls exactly "
        "like any other call and speak to the customer, not the operator.",
        "How do relay calls work?",
        "there's an operator on the line typing for the customer",
    ),
    (
        "accessible-bills",
        "Large-print and Braille bills",
        "Large-print and Braille bills are free. "
        "Agents add the format on the account; the change takes effect on the next bill.",
        "Are Braille bills available?",
        "my grandmother can't read the small print on her statement",
    ),
    (
        "accessible-equipment",
        "Accessible equipment and setup help",
        "Customers with disabilities "
        "can request a free professional install or an in-home setup visit at no charge.",
        "Is accessible setup help free?",
        "I'm in a wheelchair and can't reach behind the shelf to plug things in",
    ),
    (
        "disability-priority",
        "Priority repair for medical needs",
        "Accounts flagged for medical "
        "dependence get priority repair scheduling. The flag requires a form from a medical "
        "provider.",
        "How do medical-priority repairs work?",
        "my husband's medical device needs the internet to report to his doctor",
    ),
]
for slug, title, body, lex, para in ACCESS:
    add(
        slug,
        title,
        "accessibility",
        T1,
        body,
        lex,
        para,
        ["schedule_technician"] if "repair" in slug or "equipment" in slug else [],
    )

# --------------------------------------------------------------------------- discounts
DISCOUNTS = [
    (
        "connect-program",
        "Northwind Connect low-income program",
        "Households in SNAP, Medicaid or "
        "federal housing assistance qualify for Fiber 300 at $30 per month with no equipment fee. "
        "Customers apply online with proof of enrollment.",
        "Who qualifies for Northwind Connect?",
        "is there a cheaper plan for families on food assistance",
    ),
    (
        "military-discount",
        "Military and veteran discount",
        "Active-duty service members and "
        "veterans receive $10 off any plan after verification through the app.",
        "Is there a military discount?",
        "I'm a vet, do you give anything off",
    ),
    (
        "senior-discount",
        "Senior discount",
        "Account holders 65 or older receive $5 off per month on Fiber 300 or Fiber 500.",
        "What is the senior discount?",
        "my dad is 70, can he get a better price",
    ),
]
for slug, title, body, lex, para in DISCOUNTS:
    add(slug, title, "plans", T1, body, lex, para, ["send_article"])

# --------------------------------------------------------------------------- more restricted
add(
    "tax-exempt",
    "Tax-exempt accounts",
    "billing",
    BILLING,
    """Nonprofits and government agencies upload an exemption certificate. Billing removes eligible
    taxes from the next bill; past bills are not refunded.""",
    "How are tax-exempt accounts set up?",
    "the church wants us to stop charging them sales tax",
    ["create_case"],
)
add(
    "collections-handoff",
    "Collections handoff",
    "billing",
    BILLING,
    """Accounts 60 days past due after suspension are sent to the external collections agency.
    Once sent, payment arrangements are handled by the agency, not Northwind.""",
    "When are accounts sent to collections?",
    "a collection agency called them about our bill",
    [],
)
add(
    "autopay-failure",
    "Autopay failures",
    "billing",
    BILLING,
    """If an autopay draw fails twice, autopay is turned off and the installation-fee waiver tied
    to autopay is reversed as a $99 charge. Billing can restore the waiver once.""",
    "What happens when autopay fails twice?",
    "they suddenly got charged ninety nine dollars for installation months later",
    ["apply_credit"],
)
add(
    "write-off",
    "Balance write-off approvals",
    "billing",
    SUPERVISOR,
    """Write-offs up to $300 need supervisor approval with a documented reason; larger write-offs
    go to finance.""",
    "Who approves balance write-offs?",
    "can we just erase what this customer owes",
    [],
)
add(
    "wifi-channel-analysis",
    "Wi-Fi channel congestion analysis",
    "network",
    TECH,
    """Remote diagnostics show neighbor networks per channel. If more than 8 networks share the
    gateway's 2.4 GHz channel, move to channel 1, 6 or 11, whichever is least crowded.""",
    "How do I fix Wi-Fi channel congestion?",
    "their apartment has dozens of networks and the wifi is terrible",
    [],
)
add(
    "mtu-pppoe",
    "MTU problems on legacy DSL",
    "network",
    TECH,
    """NW-200 DSL lines use PPPoE with an MTU of 1492. Customer routers set to 1500 cause some
    sites and VPNs to hang; set the router MTU to 1492.""",
    "What MTU should legacy DSL use?",
    "some websites hang forever on their old DSL line",
    [],
)
add(
    "voice-remote-capture",
    "Collecting a voice packet capture",
    "voice",
    TECH,
    """Start a remote capture on the gateway's voice interface for one test call and upload the
    pcap to the case. SIP Call Doctor diagnoses NAT, codec and registration faults from it.""",
    "How do I collect a packet capture for a voice issue?",
    "we need to see what's happening on the phone line during a bad call",
    ["create_case"],
)
add(
    "node-congestion",
    "Neighborhood node congestion",
    "network",
    TECH,
    """If many customers on one node report evening slowdowns, check node utilization. Above 80%
    peak utilization, open a capacity ticket with network engineering.""",
    "How is node congestion confirmed?",
    "the whole neighborhood slows down every night",
    ["create_case"],
)
add(
    "abusive-caller",
    "Abusive caller policy",
    "supervisor",
    SUPERVISOR,
    """Agents may end a call after one warning if a caller is abusive or threatening. Threats of
    violence are reported to security the same day.""",
    "What is the abusive caller policy?",
    "the customer keeps screaming and swearing at my agent",
    ["escalate_supervisor"],
)
add(
    "callback-commitments",
    "Callback commitments",
    "supervisor",
    SUPERVISOR,
    """A supervisor callback promised to a customer must happen within one business day and be
    logged in the case, even if there is no update.""",
    "How quickly must a promised callback happen?",
    "I told the customer my manager would call them back",
    ["create_case"],
)
add(
    "quality-calibration",
    "Quality calibration sessions",
    "supervisor",
    SUPERVISOR,
    """Supervisors score three recorded calls per agent per month against the quality form and
    calibrate scores with peers weekly.""",
    "How many calls are scored for quality each month?",
    "how are agent calls graded",
    [],
)


def main() -> None:
    slugs = [a.slug for a in ARTICLES]
    dupes = {s for s in slugs if slugs.count(s) > 1}
    assert not dupes, dupes  # noqa: S101 - generator invariant
    (ROOT / "data" / "kb").mkdir(parents=True, exist_ok=True)
    with (ROOT / "data" / "kb" / "articles.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for i, a in enumerate(ARTICLES, start=1001):
            f.write(
                json.dumps(
                    {
                        "id": f"KB-{i}",
                        "slug": a.slug,
                        "title": a.title,
                        "category": a.category,
                        "groups": a.groups,
                        "actions": a.actions,
                        "updated": UPDATED,
                        "body": a.body,
                    }
                )
                + "\n"
            )
    with (ROOT / "evals" / "questions.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for i, a in enumerate(ARTICLES, start=1):
            for kind, text in (("lexical", a.lexical), ("paraphrase", a.paraphrase)):
                f.write(
                    json.dumps(
                        {
                            "id": f"q{i:03d}-{kind[0]}",
                            "kind": kind,
                            "text": text,
                            "gold": [a.slug],
                            "groups": a.groups,
                        }
                    )
                    + "\n"
                )
    restricted = sum(1 for a in ARTICLES if a.groups != T1)
    print(f"{len(ARTICLES)} articles ({restricted} restricted), {2 * len(ARTICLES)} questions")


if __name__ == "__main__":
    main()
