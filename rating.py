"""Rate a sale by the discount to expect, and by how much of the shop is reduced."""

USUAL_PART_OF_UP_TO = 0.6  # "up to 50% off" tends to mean about 30% on a typical item
UNKNOWN_SHARE = 25
FULL_SHARE = 50  # half the range reduced is as good as all of it
BIG, GOOD = 30, 18


def rate(sale):
    """(score, words, bars out of 3). A sale of unknown depth is not rated."""
    if sale["typical"]:
        cut = sale["typical"]
    elif sale["flat"]:
        cut = sale["flat"]
    elif sale["up_to"]:
        cut = sale["up_to"] * USUAL_PART_OF_UP_TO
    else:
        return 0, "Not rated", 0  # "extra 20% off" says nothing about the prices it comes off
    cut = 100 - (100 - cut) * (100 - (sale["extra"] or 0)) / 100
    share = UNKNOWN_SHARE if sale["share"] is None else min(sale["share"], FULL_SHARE)
    score = round(cut * (0.5 + 0.5 * share / FULL_SHARE))
    if score >= BIG:
        return score, "Big sale", 3
    return (score, "Good sale", 2) if score >= GOOD else (score, "Small sale", 1)
