from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class FeatureFlagConfigError(ValueError):
    """Raised when feature configuration is missing, malformed, or unsafe."""


class FeatureFlags(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    FF_PUBLIC_ALL_OFFERS: bool = True
    FF_COUPON_CODE: bool = False
    FF_FLIGHT_INTERNATIONAL: bool = False
    FF_COOKIE_CONSENT: bool = False
    FF_ANALYTICS: bool = True
    FF_BOOKING_AMOUNT_COMPARISON: bool = False
    FF_VISITOR_COUNT: bool = False
    FF_AUTH: bool = False
    FF_HOW_IT_WORKS: bool = True
    FF_ABOUT: bool = True
    FF_CONTACT: bool = True
    FF_PRIVACY_POLICY: bool = True
    FF_TERMS_OF_SERVICE: bool = True
    FF_SPLASH_SCREEN: bool = False
    FF_HOME_ENTRANCE_ANIMATION: bool = True
    FF_SUBSCRIPTIONS: bool = False
    FF_USER_CARDS: bool = False
    FF_NOTIFICATIONS: bool = False
    FF_TIERED_DISCOUNT: bool = True
    FF_INSTAGRAM: bool = False
    FF_YOUTUBE: bool = False
    FF_SMART_OFFER_HINTS: bool = False

    def version(self) -> str:
        payload = json.dumps(self.model_dump(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()[:8]


class FeatureFlagsResponse(FeatureFlags):
    config_version: str


def load_feature_flags(path: Path | None = None) -> FeatureFlags:
    """Load feature flags from *path*, falling back to model defaults when absent.

    Accepts both the legacy flat format (feature_flags.json) and the new
    controls.json format where flags live under a "featureFlags" key.

    Pass path=None (or omit) to get pure defaults — useful in tests and scripts
    that don't need environment-specific overrides.
    """
    if path is None or not path.exists():
        return FeatureFlags()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FeatureFlagConfigError(f"feature flag file is malformed: {exc.msg}") from exc
    # controls.json wraps flags under "featureFlags"; flat format is used directly
    if isinstance(payload, dict) and "featureFlags" in payload:
        payload = payload["featureFlags"]
    # strip metadata keys (_generated, _readme, etc.) before Pydantic validation
    if isinstance(payload, dict):
        payload = {k: v for k, v in payload.items() if not k.startswith("_")}
    try:
        return FeatureFlags.model_validate(payload)
    except Exception as exc:
        raise FeatureFlagConfigError(f"feature flag configuration is invalid: {exc}") from exc
