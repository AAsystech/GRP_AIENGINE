"""Geographic reference API routes."""

import logging
import uuid
from typing import Literal
from fastapi import APIRouter, HTTPException, Query, Request, Response
from grp_app.api.dependencies import current_citizen
from grp_app.api.schemas import AreaOption, CountryOption, LocationSearchResult
from grp_app.db.repositories.geography import (
    ancestors,
    child_areas,
    search_locations,
    service_countries,
    unique_service_country,
)

router = APIRouter()
logger = logging.getLogger("uvicorn.error")


@router.get(
    "/api/v1/geography/search", response_model=list[LocationSearchResult], tags=["geography"]
)
async def search_incident_locations(
    request: Request,
    response: Response,
    query: str = Query(min_length=2, max_length=160),
    language: Literal["en", "te"] = "en",
):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with request.app.state.db_pool.connection() as connection:
            await current_citizen(connection, request)
            country_id = await unique_service_country(connection)
            if country_id is None:
                raise HTTPException(status_code=503, detail="Incident locations are unavailable")
            rows = await search_locations(connection, query)
            results = []
            for row in rows:
                hierarchy = await ancestors(connection, row["org_unit_id"])
                if not hierarchy or hierarchy[-1]["parent_org_unit_id"] is not None:
                    continue
                results.append(
                    {
                        "area_id": row["org_unit_id"],
                        "country_id": country_id,
                        "parent_area_id": row["parent_org_unit_id"],
                        "area_kind": row["org_type"],
                        "label": row["org_name"],
                        "official_code": row["org_code"],
                        "parent_path": ", ".join(
                            item["org_name"] for item in reversed(hierarchy[1:])
                        ),
                    }
                )
            return results
    except HTTPException:
        raise
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid geographic query") from None
    except Exception:
        correlation = uuid.uuid4()
        logger.warning(
            "grievance correlation_id=%s operation=location_search category=reference_lookup_error",
            correlation,
        )
        raise HTTPException(status_code=503, detail="Incident locations are unavailable") from None


@router.get("/api/v1/geography/countries", response_model=list[CountryOption], tags=["geography"])
async def list_countries(request: Request):
    try:
        async with request.app.state.db_pool.connection() as connection:
            rows = await service_countries(connection)
            return [CountryOption.model_validate(row) for row in rows]
    except Exception:
        raise HTTPException(
            status_code=503, detail="Geographic reference data is unavailable"
        ) from None


@router.get("/api/v1/geography/areas", response_model=list[AreaOption], tags=["geography"])
async def list_areas(
    request: Request,
    country_id: int = Query(gt=0),
    parent_id: int | None = Query(default=None, gt=0),
    language: Literal["en", "te"] = "en",
):
    try:
        async with request.app.state.db_pool.connection() as connection:
            return await child_areas(connection, country_id, parent_id)
    except Exception:
        raise HTTPException(
            status_code=503, detail="Geographic reference data is unavailable"
        ) from None
