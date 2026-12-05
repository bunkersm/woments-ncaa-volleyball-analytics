from vbrank.ncaa import conference_name, parse_box, parse_sets

# Trimmed from a real ncaa.com response (Hawaii vs Air Force, 2026-11-14).
STATS = {
    "status": "F",
    "teams": [{"teamId": "46419", "isHome": True}, {"teamId": "46129", "isHome": False}],
    "teamBoxscore": [
        {"teamId": 46419, "teamStats": {"kills": "55", "attackErrors": "12", "attackAttempts": "130",
                                        "serviceAces": "9", "serviceErrors": "13", "totalBlocks": "6", "digs": "58"}},
        {"teamId": 46129, "teamStats": {"kills": "21", "attackErrors": "10", "attackAttempts": "112",
                                        "serviceAces": "2", "serviceErrors": "1", "totalBlocks": "6", "digs": "44"}},
    ],
}
GAME = {"linescores": [{"period": "2", "home": "25", "visit": "20"}, {"period": "1", "home": "25", "visit": "13"},
                       {"period": "3", "home": "25", "visit": "18"}, {"period": "4", "home": "0", "visit": "0"}]}


def test_parse_box_maps_home_and_away():
    box = parse_box(STATS)
    assert box["home"] == {"k": 55, "e": 12, "ta": 130, "ace": 9, "se": 13, "blk": 6, "dig": 58}
    assert box["away"]["k"] == 21 and box["away"]["ta"] == 112


def test_parse_box_rejects_incomplete():
    bad = {**STATS, "teamBoxscore": [STATS["teamBoxscore"][0]]}
    assert parse_box(bad) == {}
    missing = {**STATS, "teamBoxscore": [{"teamId": 46419, "teamStats": {"kills": None}}, STATS["teamBoxscore"][1]]}
    assert parse_box(missing) == {}


def test_parse_sets_orders_and_drops_unplayed():
    assert parse_sets(GAME) == [(25, 13), (25, 20), (25, 18)]


def test_conference_names():
    assert conference_name("big-ten") == "Big Ten"
    assert conference_name("some-new-league") == "Some New League"
    assert conference_name("") == "Independent"
