from fastapi import APIRouter, Request, Response

from app.api.errors import error_response
from app.core.logging import get_logger
from app.schemas.search import SearchRequest, SearchResponse
from app.services.offer_search_service import OfferSearchService, SearchDateError

router = APIRouter(tags=["Search"])
logger = get_logger(__name__)


@router.post(
    "/search",
    response_model=SearchResponse,
    response_model_exclude_none=True,
)
def search(payload: SearchRequest, request: Request, response: Response):
    try:
        repository = request.app.state.offer_repository
        if not repository.loaded:
            return error_response(request, 503, "DATA_NOT_READY", "Offer data is not ready.")
        flags = request.app.state.feature_flags
        if flags is None:
            return error_response(request, 503, "CONFIG_NOT_READY", "Feature flags not loaded.")
        if payload.booking_amount is not None and not flags.FF_BOOKING_AMOUNT_COMPARISON:
            return error_response(
                request,
                400,
                "BOOKING_COMPARISON_DISABLED",
                "Booking amount comparison is currently unavailable.",
                "booking_amount",
            )
        if payload.category == "FLIGHT_INTERNATIONAL" and not flags.FF_FLIGHT_INTERNATIONAL:
            return error_response(
                request,
                400,
                "FLIGHT_INTERNATIONAL_DISABLED",
                "International flight search is not available.",
                "category",
            )
        result = OfferSearchService(repository).search(
            payload,
            tiered_discount_enabled=flags.FF_TIERED_DISCOUNT,
        )
        if not flags.FF_COUPON_CODE:
            result = result.model_copy(
                update={"offers": [offer.model_copy(update={"coupon_code": None}) for offer in result.offers]}
            )
        response.headers["X-Data-Version"] = repository.get_manifest().data_version
        response.headers["X-Contract-Version"] = "1.1"
        response.headers["Cache-Control"] = "no-store"
        return result
    except SearchDateError as exc:
        logger.warning("Invalid search date: %s", exc)
        return error_response(request, 400, "INVALID_SEARCH_DATE", str(exc), "date")
    except ValueError as exc:
        logger.warning("Invalid search filter: %s", exc)
        return error_response(request, 400, "INVALID_SEARCH_FILTER", str(exc), "banks")
