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


def test_parse_players_keeps_appearances_and_half_points():
    from vbrank.ncaa import parse_players
    box = {
        "teams": [{"teamId": "1", "isHome": True}, {"teamId": "2", "isHome": False}],
        "teamBoxscore": [
            {"teamId": 1, "playerStats": [
                {"firstName": "Panna", "lastName": "Ratkai", "position": "OH", "number": 22, "gamesPlayed": "3",
                 "kills": "15", "attackErrors": "2", "attackAttempts": "34", "assists": "1", "serviceAces": "2",
                 "serviceErrors": "1", "serveAttempts": "12", "digs": "8", "receptionAttempts": "10",
                 "receptionErrors": "1", "blockSolos": "0", "blockAssists": "3", "blockingErrors": "0",
                 "points": "18.5", "starter": True, "participated": True},
                {"firstName": "Bench", "lastName": "Player", "number": 9, "participated": False},
            ]},
            {"teamId": 2, "playerStats": [{"firstName": "A", "lastName": "B", "number": 1, "kills": "3",
                                            "points": "3", "participated": True}]},
        ],
    }
    pl = parse_players(box)
    assert len(pl["home"]) == 1 and len(pl["away"]) == 1
    p = pl["home"][0]
    assert (p["name"], p["k"], p["ta"], p["ba"], p["sets"], p["starter"]) == ("Panna Ratkai", 15, 34, 3, 3, 1)
    assert p["pts"] == 18.5
    assert pl["away"][0]["e"] == 0


def test_get_retries_dropped_connections(tmp_path, monkeypatch):
    import io
    import vbrank.ncaa as ncaa
    calls = {"n": 0}

    class Resp(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_urlopen(req, timeout):
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionResetError(104, "Connection reset by peer")
        return Resp(b"ok")

    monkeypatch.setattr(ncaa.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(ncaa.time, "sleep", lambda s: None)
    c = ncaa.Client(tmp_path, delay=0, verbose=False)
    assert c._get("https://example.invalid/") == b"ok"
    assert calls["n"] == 3 and c.retries == 2
