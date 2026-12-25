import cash_check as C


def tok(l0, l1):
    return {"obs": [{"k": 1, "t_ms": 1, "price": 1e-5, "liq": l0}, {"k": 3, "t_ms": 3, "price": 0.27, "liq": l1}]}


def path(proceeds):
    return {"status": "closed", "cost": 5.05, "proceeds": proceeds, "exit_ms": 3, "entry_ms": 1}


def test_rug_pull_is_a_loss():
    raw, net, _, _ = C.check(tok(20995.05, 7.06), path(95510.0))
    assert raw > 95000 and -5.05 < net < 0


def test_real_win_barely_changes():
    raw, net, _, _ = C.check(tok(17000, 24000), path(8.7))
    assert 0 < raw - net < 0.02


def test_empty_pool_pays_nothing():
    assert C.check(tok(20000, 0), path(9.0))[1] == -5.05


def test_unknown_pool_is_not_scored():
    assert C.check(tok(None, None), path(9.0))[1] is None


def test_verdicts():
    good = [(i * 3_600_000, 1.0, True) for i in range(60)]
    assert C.stats(good)["verdict"] == "REAL PROFIT"
    assert C.stats(good[:49])["verdict"] == "NOT ENOUGH TRADES"
    lucky = [(i * 3_600_000, -1.0, True) for i in range(60)] + [(1, 500.0, True)]
    assert C.stats(lucky)["verdict"] == "NO PROOF OF PROFIT"
