"""Synthetic example only. No external API or payment connection."""

from dataclasses import dataclass
from enum import Enum


class Operation(str, Enum):
    RENT = "rent"
    PURCHASE = "purchase"
    REFUND = "refund"
    RESTRICTION = "restriction_review"


@dataclass(frozen=True)
class Request:
    operation: Operation
    reference: str
    customer: str


class DemoAdmin:
    def __init__(self):
        self.eligible = set()
        self.risk_clear = {}
        self.approved = set()
        self.effects = set()

    def process(self, req):
        if req not in self.eligible or not req.reference or not req.customer:
            return "manual_review"
        if req in self.effects:
            return "already_processed"
        clear = self.risk_clear.get(req.customer)
        if req.operation is Operation.RESTRICTION:
            return "review_with_check" if type(clear) is bool else "missing_check"
        if clear is not True:
            return "manual_review"
        if req.operation is Operation.REFUND and req not in self.approved:
            return "await_human"
        if req.operation not in (Operation.RENT, Operation.PURCHASE, Operation.REFUND):
            return "manual_review"
        self.effects.add(req)
        return "simulated"


if __name__ == "__main__":
    admin = DemoAdmin()
    for op in Operation:
        r = Request(op, "order-demo", "demo")
        admin.eligible.add(r)
        print(op.value, "without risk data:", admin.process(r))
        admin.risk_clear[r.customer] = True
        print(op.value, "after check:", admin.process(r))
        if op is Operation.REFUND:
            admin.approved.add(r)
            print("simulated operator approval:", admin.process(r))
        print("repeat:", admin.process(r))
        admin.risk_clear.clear()
