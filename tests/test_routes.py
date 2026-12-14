def test_health(client):
    assert client.get("/health/live").json() == {"ok": True}
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["data_loaded"] is True


def test_meta_and_flags(client):
    from pathlib import Path

    from app.core.feature_flags import load_feature_flags

    assert client.get("/api/v1/meta").json()["data_version"]
    flags = client.get("/api/v1/feature-flags").json()
    config_version = flags.pop("config_version")
    assert isinstance(config_version, str) and len(config_version) == 8
    expected = load_feature_flags(Path("data/config/controls.json")).model_dump()
    assert flags == expected


def test_offers_pagination(client):
    payload = client.get("/api/v1/offers?limit=2&active_on=2026-09-15").json()
    assert len(payload["offers"]) == 2
    assert payload["pagination"]["total"] >= 9
    assert payload["facets"]["platforms"]


def test_search_with_calculated_savings(client, valid_search):
    response = client.post("/api/v1/search", json=valid_search)
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["date_strip"]) == 7
    assert body["date_strip"][0]["date"] == "2026-09-15"
    assert body["date_strip"][0]["display_text"]
    assert "estimated_savings" not in body["offers"][0]


def test_booking_comparison_is_flag_guarded(client, valid_search):
    original = client.app.state.feature_flags
    payload = {**valid_search, "booking_amount": 6500}
    try:
        client.app.state.feature_flags = original.model_copy(update={"FF_BOOKING_AMOUNT_COMPARISON": False})
        disabled = client.post("/api/v1/search", json=payload)
        assert disabled.status_code == 400
        assert disabled.json()["error"]["code"] == "BOOKING_COMPARISON_DISABLED"
        client.app.state.feature_flags = original.model_copy(update={"FF_BOOKING_AMOUNT_COMPARISON": True})
        enabled = client.post("/api/v1/search", json=payload)
        assert enabled.status_code == 200
        assert enabled.json()["offers"][0]["estimated_savings"] is not None
    finally:
        client.app.state.feature_flags = original


def test_international_search_is_flag_guarded(client, valid_search):
    original = client.app.state.feature_flags
    intl_payload = {**valid_search, "category": "FLIGHT_INTERNATIONAL"}
    try:
        client.app.state.feature_flags = original.model_copy(update={"FF_FLIGHT_INTERNATIONAL": False})
        disabled = client.post("/api/v1/search", json=intl_payload)
        assert disabled.status_code == 400
        assert disabled.json()["error"]["code"] == "FLIGHT_INTERNATIONAL_DISABLED"
        client.app.state.feature_flags = original.model_copy(update={"FF_FLIGHT_INTERNATIONAL": True})
        enabled = client.post("/api/v1/search", json=intl_payload)
        assert enabled.status_code == 200
    finally:
        client.app.state.feature_flags = original


def test_same_airport_and_offer_derived_date_range(client, valid_search):
    same = {**valid_search, "to": "DEL"}
    assert client.post("/api/v1/search", json=same).status_code == 422
    # availability_end is 2027-03-31; 2031-01-01 is outside the offer range
    late = {**valid_search, "date": "2031-01-01"}
    response = client.post("/api/v1/search", json=late)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_SEARCH_DATE"


def test_dynamic_platform_returns_its_offers(client, valid_search):
    response = client.post("/api/v1/search", json={**valid_search, "platforms": ["MAKEMYTRIP"]})
    assert response.status_code == 200
    assert response.json()["offers"]


def test_not_found_uses_error_contract(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_multi_select_filters_and_strict_bank(client):
    # On 2026-09-15: MMT+ICICI+CREDIT and MMT+BOB+CREDIT are active; CLEARTRIP has CLE-ICICI-6CD8C2
    response = client.get(
        "/api/v1/offers?platform=MAKEMYTRIP&platform=CLEARTRIP&bank=ICICI&bank=BOB&payment_method=CREDIT&active_on=2026-09-15"
    )
    assert response.status_code == 200
    offers = response.json()["offers"]
    assert {offer["offer_id"] for offer in offers} == {
        "MAK-ICICI-9DD070",
        "MAK-BOB-FC049E",
        "CLE-ICICI-6CD8C2",
    }
    assert all(offer["bank_id"] in {"ICICI", "BOB"} for offer in offers)


def test_unsupported_filter_codes(client):
    platform = client.get("/api/v1/offers?platform=UNKNOWN")
    assert platform.status_code == 400
    assert platform.json()["error"]["code"] == "UNSUPPORTED_PLATFORM"
    bank = client.get("/api/v1/offers?bank=UNKNOWN")
    assert bank.status_code == 400
    assert bank.json()["error"]["code"] == "UNSUPPORTED_FILTER"


def test_version_cache_headers_and_conditional_get(client, valid_search):
    meta = client.get("/api/v1/meta")
    assert meta.headers["x-contract-version"] == "1.1"
    assert meta.headers["x-data-version"]
    assert client.get("/api/v1/meta", headers={"If-None-Match": meta.headers["etag"]}).status_code == 304
    offers = client.get("/api/v1/offers")
    assert client.get("/api/v1/offers", headers={"If-None-Match": offers.headers["etag"]}).status_code == 304
    search = client.post("/api/v1/search", json=valid_search)
    assert search.headers["cache-control"] == "no-store"
    assert search.headers["x-contract-version"] == "1.1"


def test_readiness_allows_no_offer_active_today(client, monkeypatch):
    repository = client.app.state.offer_repository
    expected_count = len(repository.list_publishable())
    monkeypatch.setattr(repository, "list_offers", lambda **kwargs: [])
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["offer_count"] == expected_count
    assert response.json()["active_offer_count"] == 0
