import math

from combos15m import run


def it(series, edge, side="yes"):
    return {"series": series, "ticker": series + "-T", "event": series + "-E", "side": side, "edge": edge}


def test_pick_legs_needs_four_coins_and_takes_the_most_confident():
    three = [it("A", .05), it("B", .06), it("C", .07)]
    assert run.pick_legs(three) is None
    five = three + [it("D", .04), it("E", .09), it("A", .08)]            # A fires twice: its best counts
    legs = run.pick_legs(five)
    assert [lg["series"] for lg in legs] == ["E", "A", "C", "B"]
    assert legs[1]["edge"] == .08


def test_limit_and_contracts_keep_the_stake():
    prod = 0.05
    lim = run.limit_price(prod)
    assert math.isclose(lim, 0.15)
    n = run.contracts_for(0.50, lim)
    assert n * (lim + run.fee(lim)) <= 0.50 + 1e-9
    assert run.limit_price(0.5) == 0.95                                   # never above 95c
