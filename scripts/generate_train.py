"""Generate data/tickets_train.json: SYNTHETIC historical tickets from templates.

[a|b] picks one option, {po} etc. fill in a random document number. Every ticket keeps its
template id so that tuning can leave out a whole template, not just one near-duplicate.
"""
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VARIANTS = 2

# runbook -> templates. A tuple overrides the runbook's default priority.
TEMPLATES = {
    "RB-MM-01": [
        "PO {po} [is stuck in|is still pending] release, approver [cannot see it in ME29N|says nothing is in the list]",
        "[Purchase order|PO] {po} not released, so we cannot do GR. Please check release strategy",
        "PO {po} ka approval atka hua hai, [manager ko release option nahi dikh raha|kaun release karega]",
        "After changing the value of purchase order {po} the approval [started again|disappeared] and release tab is [missing|blank]",
    ],
    "RB-MM-02": [
        "MIGO error M7 053 posting only possible in [current|new] periods for plant {plant}",
        "Goods receipt not possible on first day of month, [material period|MM period] is not open in MMPV",
        "Naya month start ho gaya but GR post nahi ho raha, [period closed bol raha hai|MM period band hai]",
        ("All plants [cannot post|are unable to post] goods movement, MM period not opened, month end blocked", "P1"),
    ],
    "RB-MM-03": [
        "MIGO [goods issue|261 movement] gives M7 021 deficit of unrestricted use for material {mat}",
        "Stock is physically available but system shows [deficit|shortage] while issuing material {mat} from {plant}",
        "MIGO me stock kam dikha raha hai, material {mat} [issue nahi ho raha|godown me pada hai]",
        "Cannot transfer material {mat}, [negative stock not allowed|not enough unrestricted stock] in storage location",
    ],
    "RB-MM-04": [
        "Vendor invoice {inv} posted in MIRO but [blocked for payment|has payment block R]",
        "[Price|Quantity] variance on supplier invoice for PO {po}, please release in MRBR",
        "Supplier ka invoice {inv} block ho gaya, [GR quantity match nahi|rate difference hai]",
        "Vendor is asking for money, invoice [does not match|differs from] purchase order and is on hold",
    ],
    "RB-MM-05": [
        "Cannot create PO, vendor {ven} is [blocked|blocked by purchasing]",
        "Supplier {ven} [marked for deletion|has a purchasing block] in vendor master XK03",
        "Vendor {ven} block hai, [PO nahi ban raha|usko unblock karo]",
        "Please [unblock|reactivate] supplier {ven}, we need to order from them again",
    ],
    "RB-SD-01": [
        "Sales order {so} blocked due to credit limit, [please release in VKM1|customer has paid already]",
        "Customer {cust} exceeded credit limit and [order|delivery] is on credit hold",
        "Customer ka credit limit cross ho gaya, order {so} [release karna hai|ruk gaya]",
        ("Credit check is blocking order {so}, [truck is waiting|customer is waiting], urgent", "P2"),
    ],
    "RB-SD-02": [
        "Price is [zero|blank] in sales order {so}, condition PR00 missing",
        "[Discount|Special price] not picked up in VA02 for customer {cust}, condition record looks expired",
        "Sales order {so} me rate nahi aa raha, [pricing missing hai|VK11 me maintain karna hai kya]",
        "Order {so} incomplete because mandatory pricing condition is [not found|not maintained]",
    ],
    "RB-SD-03": [
        "Billing document {inv} has no accounting document, [stuck in VFX3|not released to accounting]",
        "Customer invoice {inv} created but [revenue not in finance|not posted to FI], account determination error",
        "Billing ho gaya but accounting document nahi bana, [invoice {inv}|VF02 me error hai]",
        "Release to accounting fails in VF02 with [missing VKOA entry|error in account determination]",
    ],
    "RB-SD-04": [
        "Order confirmation for {so} was not [sent|emailed] to customer, output type missing",
        "Invoice {inv} output not triggered, [no print and no email|NACE condition record missing]",
        "Customer ko invoice ka mail nahi gaya, [output nahi bana|invoice {inv}]",
        "Delivery note output is [not generated|not determined] for delivery {del}",
    ],
    "RB-SD-05": [
        "Cannot create outbound delivery for order {so}, [no schedule lines due|no confirmed quantity]",
        "VL01N gives error when creating [delivery|shipment] for sales order {so}",
        "Order {so} ki delivery nahi ban rahi, [schedule line confirm nahi hai|delivery block hai]",
        "Sales order {so} has a delivery block and [dispatch is not possible|we cannot ship]",
    ],
    "RB-FI-01": [
        "FB50 error F5 201 posting period [is not open|closed] for company code {plant}",
        "Cannot post journal entry in previous month, accounting period [closed|not open in OB52]",
        "FI posting period band hai, [journal entry post nahi ho rahi|OB52 open karo]",
        ("Month end closing blocked, finance [cannot post|is unable to post] journal entries because period is closed", "P1"),
    ],
    "RB-FI-02": [
        "F110 payment proposal has [no items|exceptions] for vendor {ven}",
        "Automatic payment run [failed|ended with errors], house bank or payment method missing",
        "F110 payment run me vendor {ven} nahi aa raha, [bank details missing|proposal khali hai]",
        "Vendor payments were not generated in today's [payment run|bank file]",
    ],
    "RB-FI-03": [
        "GL account {gl} is [blocked for posting|locked], cannot post journal",
        "General ledger account {gl} [marked for deletion|has posting block] in FS00",
        "GL account {gl} block hai, [entry nahi ho rahi|unblock karna hai]",
        "Please remove [block|posting lock] from ledger account {gl}",
    ],
    "RB-FI-04": [
        "SG 105 enter rate [USD|EUR] INR in system settings while posting invoice",
        "Exchange rate for [today|month end date] is not maintained in OB08",
        "[Dollar|Euro] ka exchange rate nahi dala hai, invoice post nahi ho raha",
        "Foreign currency posting fails, conversion rate [missing|not updated] for [USD|GBP]",
    ],
    "RB-CO-01": [
        "Cost center {cc} is locked for [primary costs|actual posting]",
        "Cannot book expense to cost centre {cc}, [not valid on this date|blocked by controlling]",
        "Cost center {cc} lock hai, [expense book nahi ho raha|KS02 me kholo]",
        "Please [unlock|extend validity of] cost center {cc} for our department",
    ],
    "RB-PP-01": [
        "Production order {prd} has missing parts, [cannot release|check CO24]",
        "Components not available for production order {prd}, [assembly cannot start|shop floor is waiting]",
        "Production order {prd} ke liye component kam hai, [release nahi ho raha|missing parts aa raha hai]",
        "Material availability check fails on [release of|saving] manufacturing order {prd}",
    ],
    "RB-PP-02": [
        "MRP run did not create planned orders for material {mat}, [checked MD04|demand exists]",
        "No purchase requisition [generated|created] by MRP for {mat}",
        "MRP chalaya but planned order nahi bana, [material {mat}|MD04 khali hai]",
        "Planning run ignores material {mat}, [requirement is open|MRP type may be wrong]",
    ],
    "RB-WM-01": [
        "Transfer order {to} is [stuck|not confirmed], bin is blocked",
        "Warehouse picking cannot finish, TO {to} [open since yesterday|shows difference] in LT12",
        "Transfer order {to} confirm nahi ho raha, [bin block hai|warehouse me atka hai]",
        "Storage bin locked by open [transfer order|warehouse task], putaway not possible",
    ],
    "RB-BC-01": [
        "Background job [ZMM_STOCK|ZFI_DAILY] cancelled in SM37",
        "Nightly batch job [failed|did not finish], report not available this morning",
        "Raat wala background job fail ho gaya, [SM37 me cancelled hai|dobara chalana hai]",
        "Scheduled job did not run [today|last night], please restart it",
    ],
    "RB-BC-02": [
        "SAP is very slow, [every screen hangs|transaction takes minutes]",
        "Short dump TIME_OUT in ST22 when running [report|transaction]",
        "SAP bahut slow chal raha hai, [screen hang ho rahi hai|hourglass ghum raha hai]",
        ("Production system down, [all users|everyone] getting runtime errors", "P1"),
    ],
    "RB-BC-03": [
        "Spool request in error in SP01, [printer|output device] {plant} not working from SAP",
        "Print from SAP [not coming out|goes to wrong printer], spool shows waiting",
        "SAP se print nahi nikal raha, [spool me error hai|label printer]",
        "Labels not printing from SAP, output device [missing|locked] in SPAD",
    ],
    "RB-SEC-01": [
        "User {usr} locked in SU01 after [too many wrong passwords|failed logon attempts]",
        "Forgot SAP password, please [reset|unlock my user]",
        "SAP user lock ho gaya, [password bhool gaya|login nahi ho raha]",
        "Cannot log on to SAP, message says user is [locked|not valid today]",
    ],
    "RB-SEC-02": [
        "You are not authorized to use transaction [ME21N|FB60|VA01], SU53 attached",
        "Need [access|role] for plant {plant}, authorization missing",
        "Transaction ka access nahi hai, [authorization error aa raha hai|role chahiye]",
        "After role change I have no authorization for [purchasing|reporting] display",
    ],
    "RB-INT-01": [
        "Inbound IDoc {idoc} in status 51, [invoice|order] not posted",
        "IDoc error application document not posted, please [reprocess in BD87|check WE02]",
        "IDoc {idoc} fail ho gaya status 51, [order nahi bana|dobara process karo]",
        "Customer EDI order [arrived|received] but sales document was not created, inbound interface error",
    ],
    "RB-INT-02": [
        "Entries stuck in SM58, [RFC destination|tRFC] error to external system",
        "Outbound IDoc {idoc} sent but partner system [did not receive it|has no data]",
        "SAP se data dusre system me nahi ja raha, [RFC error|queue atki hai]",
        "RFC connection to [warehouse system|bank portal] fails in SM59 and messages are queued",
    ],
    "RB-HR-01": [
        "Payroll calculation rejected employee {emp}, [infotype missing|error in log]",
        "Payroll control record is locked in PA03, [HR cannot edit|cannot start run]",
        "Employee {emp} ki salary calculate nahi hui, [payroll me error|log me reject hai]",
        ("Payroll run failed for whole company, [salary day is tomorrow|salaries are blocked]", "P1"),
    ],
}

OUT_OF_SCOPE = [
    "My laptop is not turning on since morning",
    "Office Wi-Fi keeps disconnecting on the second floor",
    "Please approve my leave for next Monday",
    "Outlook is not syncing my emails",
    "Need a new mouse and keyboard",
    "Meeting room projector is not working",
    "VPN does not connect from home",
    "My access card does not open the main gate",
    "Microsoft Teams call has no sound",
    "AC is too cold near my desk",
    "Laptop ki battery kharab ho gayi hai",
    "Wifi nahi chal raha office me",
    "How do I book a cab for late shift",
    "Please install Adobe Reader on my computer",
    "Chhutti apply karni hai, kaise karu",
]


def number(rng, name):
    formats = {
        "po": ("45", 8), "so": ("12", 4), "inv": ("51", 8), "del": ("80", 6), "mat": ("MAT", 5),
        "ven": ("10", 4), "cust": ("20", 4), "gl": ("4", 5), "cc": ("CC", 4), "prd": ("60", 5),
        "to": ("7", 5), "idoc": ("00000000", 8), "emp": ("10", 6), "plant": ("1", 3), "usr": ("U", 5),
    }
    prefix, digits = formats[name]
    return prefix + "".join(str(rng.randint(0, 9)) for _ in range(digits))


def fill(rng, template, variant):
    text = re.sub(r"\[([^\]]+)\]", lambda m: m.group(1).split("|")[variant % len(m.group(1).split("|"))], template)
    return re.sub(r"\{(\w+)\}", lambda m: number(rng, m.group(1)), text)


def main():
    rng = random.Random(42)
    runbooks = {r["id"]: r for r in json.loads((ROOT / "data/runbooks.json").read_text())}
    tickets = []

    def add(text, template, runbook, module, priority):
        tickets.append({"id": f"INC-{1001 + len(tickets)}", "template": template, "text": text,
                        "runbook": runbook, "module": module, "priority": priority})

    for rb, templates in TEMPLATES.items():
        for i, template in enumerate(templates):
            text, priority = template if isinstance(template, tuple) else (template, runbooks[rb]["default_priority"])
            for variant in range(VARIANTS):
                add(fill(rng, text, variant), f"{rb}-{i + 1}", rb, runbooks[rb]["module"], priority)
    for i, text in enumerate(OUT_OF_SCOPE):
        add(text, f"OOS-{i + 1}", "OOS", "Out of scope", "P4")

    # Plain-language wordings of the same problems, written without reading the held-out sets.
    paraphrases = json.loads((ROOT / "data/paraphrases.json").read_text())
    for rb, texts in paraphrases.items():
        module, priority = (runbooks[rb]["module"], runbooks[rb]["default_priority"]) if rb in runbooks \
            else ("Out of scope", "P4")
        for i, text in enumerate(texts):
            add(text, f"{rb}-P{i + 1}", rb, module, priority)

    (ROOT / "data/tickets_train.json").write_text(json.dumps(tickets, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(tickets)} tickets ({sum(t["runbook"] == "OOS" for t in tickets)} out of scope)")


if __name__ == "__main__":
    main()
