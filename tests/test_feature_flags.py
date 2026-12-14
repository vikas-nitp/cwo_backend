import json

import pytest

from app.core.feature_flags import (
    FeatureFlagConfigError,
    FeatureFlags,
    load_feature_flags,
)


def write(path, payload):
    path.write_text(json.dumps(payload))


def valid(**changes):
    payload = {
        "FF_PUBLIC_ALL_OFFERS": True,
        "FF_COUPON_CODE": False,
        "FF_ANALYTICS": True,
        "FF_BOOKING_AMOUNT_COMPARISON": False,
    }
    payload.update(changes)
    return payload


def test_valid_loading_and_stable_version(tmp_path):
    path = tmp_path / "flags.json"
    write(path, valid())
    first = load_feature_flags(path)
    second = load_feature_flags(path)
    assert first.FF_PUBLIC_ALL_OFFERS is True
    assert first.FF_COUPON_CODE is False
    assert first.version() == second.version()
    assert len(first.version()) == 8


def test_missing_malformed_unknown_and_invalid_type(tmp_path):
    # missing file → falls back to defaults (no error)
    defaults = load_feature_flags(tmp_path / "missing.json")
    assert defaults == FeatureFlags()
    # None → same fallback
    assert load_feature_flags(None) == FeatureFlags()
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{")
    with pytest.raises(FeatureFlagConfigError, match="malformed"):
        load_feature_flags(malformed)
    for payload in (valid(unknown=True), valid(FF_PUBLIC_ALL_OFFERS="true")):
        path = tmp_path / "invalid.json"
        write(path, payload)
        with pytest.raises(FeatureFlagConfigError, match="invalid"):
            load_feature_flags(path)


def test_generated_metadata_keys_are_stripped(tmp_path):
    """_generated and other _ prefix keys must not reach Pydantic (extra=forbid)."""
    path = tmp_path / "flags.json"
    write(path, {**valid(), "_generated": "auto", "_readme": "do not edit"})
    flags = load_feature_flags(path)
    assert flags.FF_PUBLIC_ALL_OFFERS is True


def test_controls_json_wrapper_format(tmp_path):
    """controls.json wraps flags under 'featureFlags'; top-level metadata is ignored."""
    path = tmp_path / "controls.json"
    write(
        path,
        {
            "_generated": "auto",
            "_readme": "docs",
            "platforms": {"supported": ["MAKEMYTRIP"]},
            "featureFlags": {**valid(), "FF_COUPON_CODE": True},
        },
    )
    flags = load_feature_flags(path)
    assert flags.FF_COUPON_CODE is True


@pytest.mark.parametrize("value", [False, True])
def test_all_flags_accept_true_and_false_states(value):
    flags = FeatureFlags(**{name: value for name in FeatureFlags.model_fields})
    assert all(flag is value for flag in flags.model_dump().values())


def test_all_offers_toggle_and_readiness(client):
    original = client.app.state.feature_flags
    try:
        client.app.state.feature_flags = FeatureFlags(FF_PUBLIC_ALL_OFFERS=False)
        disabled = client.get("/api/v1/offers")
        assert disabled.status_code == 403
        assert disabled.json()["error"]["code"] == "FEATURE_DISABLED"
        assert (
            client.post(
                "/api/v1/search",
                json={
                    "from": "DEL",
                    "to": "BLR",
                    "date": "2026-09-15",
                },
            ).status_code
            == 200
        )
        client.app.state.feature_flags = None
        ready = client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json()["error"] == "FEATURE_CONFIG_INVALID"
    finally:
        client.app.state.feature_flags = original


def test_feature_endpoint_version_and_conditional_get(client):
    response = client.get("/api/v1/feature-flags")
    assert response.status_code == 200
    assert response.json()["config_version"]
    assert response.headers["x-contract-version"] == "1.1"
    cached = client.get("/api/v1/feature-flags", headers={"If-None-Match": response.headers["etag"]})
    assert cached.status_code == 304
