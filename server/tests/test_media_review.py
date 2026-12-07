from services.media_review import review_operation

def test_reduction_preview():
    campaign = {"status": "ACTIVE", "daily_budget": 100}
    plan = {"status": "aprovado"}
    item = {"operation": "reduce_budget", "proposed_daily_budget": 80}
    assert review_operation(item, campaign, plan, "BRL")["proposed_daily_budget"] == 80
    for value in (79, 100, 120, float("nan"), True, None):
        assert review_operation({**item, "proposed_daily_budget": value}, campaign, plan, "BRL") == {"operation": "review"}
    assert review_operation(item, campaign, {}, "BRL") == {"operation": "review"}
    assert review_operation(item, campaign, plan, "USD") == {"operation": "review"}
    assert review_operation(item, {**campaign, "status": "PAUSED"}, plan, "BRL") == {"operation": "review"}
