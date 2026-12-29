from datetime import date, datetime, timedelta

import page
import rating
import tracker

DAY = date(2026, 12, 24)


def reading(**facts):
    return {"ok": True, "source": "banner", "on": True, "up_to": None, "flat": None, "extra": None,
            "further": False, "name": None, "ends": None, "ends_on": None, "codes": [], "upcoming": None,
            "share": None, "typical": None, "sale_url": None, "deal": None, "picture": None, **facts}


OFF = reading(on=False)
UNKNOWN = {"ok": False, "reason": "HTTP 503"}


def feed(share):
    return reading(on=False, source="feed", share=share, typical=30)


def run(*readings, start=None):
    """One reading a day; returns the last record and the alerts in order."""
    record, alerts = start, []
    for n, item in enumerate(readings):
        record, alert = tracker.update(record, item, DAY + timedelta(days=n))
        alerts.append(alert)
    return record, alerts


def test_first_read_is_a_silent_baseline():
    record, alerts = run(reading(up_to=50), reading(up_to=50))
    assert alerts == [None, None] and record["sale"]["started"] is None


def test_first_read_after_failures_is_still_a_baseline():
    assert run(UNKNOWN, reading(up_to=50))[1] == [None, None]


def test_start_alerts_once():
    record, alerts = run(OFF, reading(up_to=30), reading(up_to=30))
    assert alerts == [None, "start", None] and record["sale"]["started"] == "2026-12-25"


def test_deeper_alerts_once_and_small_steps_do_not():
    steps = [reading(up_to=n) for n in (30, 35, 50, 30, 50)]
    assert run(OFF, *steps)[1] == [None, "start", None, "deeper", None, None]


def test_extra_and_further_reductions_count_as_deeper():
    assert run(reading(up_to=50), reading(up_to=50, extra=20))[1][-1] == "deeper"
    assert run(reading(up_to=50), reading(up_to=50, further=True))[1][-1] == "deeper"


def test_learning_the_discount_is_not_deeper():
    assert run(reading(), reading(up_to=50))[1] == [None, None]


def test_unknown_never_ends_a_sale_and_two_clean_reads_do():
    on = reading(up_to=50)
    assert run(on, UNKNOWN, UNKNOWN, UNKNOWN)[0]["sale"]
    assert run(on, OFF)[0]["sale"]
    assert run(on, OFF, on, OFF)[0]["sale"]
    record, _ = run(on, OFF, UNKNOWN, OFF)
    assert record["sale"] is None and record["last_sale"]["ended"] == "2026-12-27"


def test_sale_that_comes_straight_back_is_the_same_sale():
    record, alerts = run(OFF, reading(up_to=50), OFF, OFF, reading(up_to=50))
    assert alerts == [None, "start", None, None, None] and record["sale"]["started"] == "2026-12-25"


def test_feed_sale_starts_at_a_quarter_and_does_not_flicker():
    record, alerts = run(feed(10), feed(26), feed(20), feed(26))
    assert alerts == [None, "start", None, None] and record["sale"]["misses"] == 0


def test_banner_on_long_reduced_stock_is_a_start():
    record, _ = run(feed(30))
    later = tracker.update(record, reading(up_to=60), DAY + timedelta(days=10))
    assert later[1] == "start"


def test_page_escapes_and_shows_codes():
    entries = [{"name": "A & <b>", "type": "Shoes", "url": "https://a.test"},
               {"name": "New", "type": "Home", "url": "https://b.test"}]
    record, _ = run(OFF, reading(up_to=50, codes=["WINTER"]))
    html = page.build(entries, {"A & <b>": record, "New": run(UNKNOWN)[0]}, datetime(2026, 12, 25, 8))
    assert "A &amp; &lt;b&gt;" in html and 'data-code="WINTER"' in html
    assert "1 of 2 shops" in html and "Started 25\u00a0Dec" in html and "Not read yet" in html and "{{" not in html


def test_rating_rewards_depth_and_breadth():
    def rate(**facts):
        return rating.rate(reading(**facts))[1]
    assert rate(up_to=50, share=60, typical=45) == "Big sale"
    assert rate(up_to=70, share=5, typical=25) == "Small sale"
    assert rate(up_to=50) == "Good sale"
    assert rate(flat=15, share=90, typical=15) == "Small sale"
    assert rate(flat=15, extra=20, share=90, typical=15) == "Big sale"
    assert rate() == rate(extra=20) == "Not rated"


def test_page_marks_what_is_coming_up():
    entries = [{"name": n, "type": "Shoes", "url": "https://a.test"} for n in ("Later", "Ending", "Quiet")]
    shops = {"Later": run(reading(on=False, upcoming="2026-12-27"))[0],
             "Ending": run(reading(up_to=50, ends="Boxing Day", ends_on="2026-12-26"))[0],
             "Quiet": run(OFF)[0]}
    html = page.build(entries, shops, datetime(2026, 12, 24, 8))
    assert 'data-starts="2026-12-27"' in html and "Sale starts Sunday" in html
    assert 'data-ends="2026-12-26"' in html and html.count(" data-waiting>") + html.count(" data-waiting ") == 1
    assert "Boxing Day, Saturday 26\u00a0Dec" in html


def test_no_date_to_watch_in_spring():
    assert page.next_moment(date(2026, 4, 1)) == ""
    assert "Black Friday, Friday 27\u00a0Nov" in page.next_moment(date(2026, 11, 10))


def test_earlier_sales_are_kept_to_compare_with():
    pause = [OFF] * 9
    record, _ = run(reading(up_to=50), *pause, reading(up_to=60), *pause, reading(up_to=55))
    assert [past["depth"] for past in tracker.past_sales(record)] == [60, 50]
    assert "last_sale" not in record
    assert page.against_past(record["sale"], record) == ["Has gone up to 60% before"]
    record, _ = run(OFF, *pause, reading(up_to=70), start=record)
    assert page.against_past(record["sale"], record)[0].startswith("Their deepest")
