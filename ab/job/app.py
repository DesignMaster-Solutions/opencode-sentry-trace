"""Parking meter rules. See SPEC.md."""


def minutes(start, end):
    return end - start


def price(start, end, weekend=False):
    total = minutes(start, end) * 5
    return total


def ticket(plate, start, end, weekend=False):
    return {"plate": plate, "cents": price(start, end, weekend)}
