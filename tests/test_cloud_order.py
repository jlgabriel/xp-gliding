import random

import pytest

from xp_gliding.engine.cloud_order import HYSTERESIS_M, REFILL_M, RING_EDGES_M, RINGS, Feeder, refills, ring_of


def test_rings_go_out_from_the_glider_and_the_last_is_the_rest_of_the_sky():
    assert ring_of(0.0) == 0
    for ring, edge in enumerate(RING_EDGES_M):
        assert ring_of(edge - 1.0) == ring and ring_of(edge) == ring + 1
    assert ring_of(1e6) == RINGS - 1


def test_a_cloud_changes_ring_only_well_past_the_edge():
    edge = RING_EDGES_M[1]
    assert ring_of(edge + HYSTERESIS_M - 1.0, 1) == 1 and ring_of(edge + HYSTERESIS_M, 1) == 2
    assert ring_of(edge - HYSTERESIS_M, 2) == 2 and ring_of(edge - HYSTERESIS_M - 1.0, 2) == 1
    assert ring_of(100.0, 4) == 0  # and by as many as it takes


def test_a_cloud_is_filled_again_only_coming_nearer_past_some_of_the_edges():
    assert set(REFILL_M) < set(RING_EDGES_M)
    past = [refills(ring + 1, ring) for ring in range(RINGS - 1)]
    assert [edge for edge, again in zip(RING_EDGES_M, past) if again] == list(REFILL_M)
    assert refills(RINGS - 1, 0)
    assert not any(refills(ring, ring + 1) for ring in range(RINGS - 1))


def test_a_cloud_is_visited_when_what_it_is_owed_is_worth_it_and_given_it_all():
    feeder = Feeder(least_s=5.0)
    feeder.set_rate("a", 1.0, 100.0)
    assert feeder.next(139.0) is None and feeder.next(140.0) == "a" == feeder.next(140.0)
    assert feeder.take("a", 145.0) == pytest.approx(45.0)  # late: what it was owed till then
    assert feeder.next(184.0) is None and feeder.next(185.0) == "a"


def test_a_filling_cloud_is_visited_sooner_and_a_far_one_later():
    feeder = Feeder(least_s=5.0)
    feeder.set_rate("fast", 20.0, 0.0)
    assert feeder.next(1.9) is None and feeder.next(2.0) == "fast"
    feeder.clear()
    feeder.set_rate("far", 0.3, 0.0)
    assert feeder.next(59.0) is None and feeder.next(60.0) == "far"  # it cannot wait for 40 s' worth
    feeder.clear()
    feeder.set_rate("faint", 0.05, 0.0)
    assert feeder.next(99.0) is None and feeder.next(100.0) == "faint"  # nor be given less than least_s


def test_what_a_cloud_was_owed_is_given_when_its_rate_goes_to_0_but_not_once_it_fades():
    feeder = Feeder(least_s=5.0)
    feeder.set_rate("rests", 20.0, 0.0)
    feeder.set_rate("fades", 20.0, 0.0)
    feeder.set_rate("rests", 0.0, 1.0)
    feeder.stop("fades")
    assert feeder.next(1.0) == "rests" and feeder.take("rests", 1.0) == pytest.approx(20.0)
    assert feeder.next(1e9) is None and len(feeder) == 1
    feeder.set_rate("fades", 1.0, 10.0)  # fed again: nothing left from before
    assert feeder.next(49.0) is None and feeder.next(50.0) == "fades"


def test_the_longest_due_goes_first_and_one_visit_gives_no_more_than_a_cloud():
    feeder = Feeder(least_s=5.0, most_s=240.0)
    for t, key in enumerate("cab"):
        feeder.set_rate(key, 1.0, float(t))
    order = []
    while (key := feeder.next(1000.0)) is not None and len(order) < 3:
        order.append((key, feeder.take(key, 1000.0)))
    assert order == [("c", 240.0), ("a", 240.0), ("b", 240.0)]
    assert feeder.waiting(1000.0) == 0 and feeder.waiting(1040.0) == 3


@pytest.mark.parametrize("seed", range(5))
def test_over_time_every_cloud_is_given_its_rate_however_few_visits_there_is_time_for(seed):
    rng = random.Random(seed)
    feeder = Feeder(least_s=5.0, most_s=1e9)
    owed, given, rates = {}, {}, {}
    t = 0.0
    for _ in range(4000):
        t += rng.uniform(0.0, 0.2)
        if rng.random() < 0.05:
            key = rng.randrange(60)
            owed[key] = owed.get(key, 0.0) + rates.get(key, (0.0, t))[0] * (t - rates.get(key, (0.0, t))[1])
            rates[key] = rng.choice((0.0, 0.3, 1.0, 20.0)), t
            feeder.set_rate(key, rates[key][0], t)
        key = feeder.next(t)
        if key is not None:
            given[key] = given.get(key, 0.0) + feeder.take(key, t)
    for key, (rate, since) in rates.items():
        whole = owed[key] + rate * (t - since)
        assert whole - 40.0 * max(rate, 0.3) - 45.0 <= given.get(key, 0.0) <= whole + 1e-6
