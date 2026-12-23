"""Data ingestion endpoint for receiving files from external parties.

Provides a ``POST /api/v1/ingest`` endpoint that accepts multipart file
uploads, validates them, stores them in the raw storage layer, and triggers
a Dagster job for downstream processing.
"""

from dataclasses import asdict
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from pluginlake.api.config import IngestionSettings
from pluginlake.api.services.ingestion import IngestionError, IngestionService
from pluginlake.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1", tags=["ingestion"])


class IngestionResponse(BaseModel):
    """Response returned after a successful file ingestion.

    Attributes:
        file_id: Unique identifier assigned to the uploaded file.
        filename: Original filename.
        dataset: Target dataset name.
        file_path: Storage path where the file was written.
        size_bytes: Size of the file in bytes.
        dagster_run_id: Dagster run ID if triggered, else null.
        status: ``completed`` if Dagster was triggered, ``stored`` otherwise.
        message: Human-readable summary.
    """

    file_id: str
    filename: str
    dataset: str
    file_path: str
    size_bytes: int
    dagster_run_id: str | None
    status: str
    message: str


class ErrorResponse(BaseModel):
    """Error response body.

    Attributes:
        detail: Human-readable error description.
    """

    detail: str


class IngestionInfoResponse(BaseModel):
    """Response for the ingestion info endpoint.

    Attributes:
        max_file_size_mb: Maximum allowed file size in megabytes.
        allowed_extensions: List of allowed file extensions.
    """

    max_file_size_mb: int
    allowed_extensions: list[str]


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------


def _get_ingestion_service(request: Request) -> IngestionService:
    return request.app.state.ingestion_service


def _get_ingestion_settings(request: Request) -> IngestionSettings:
    return request.app.state.ingestion_settings


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/ingest",
    status_code=HTTPStatus.CREATED,
    summary="Upload a data file for ingestion",
    description=(
        "Accepts a multipart file upload, validates file type and size, "
        "writes the file to the raw storage layer, and triggers a Dagster "
        "job for downstream processing.\n\n"
        "**Supported formats:** .csv, .json, .parquet, .ndjson, .xlsx\n\n"
        "**Max file size:** 500 MB (configurable)"
    ),
    responses={
        HTTPStatus.UNPROCESSABLE_ENTITY: {
            "model": ErrorResponse,
            "description": "Invalid file type or validation error.",
        },
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE: {
            "model": ErrorResponse,
            "description": "File exceeds the maximum allowed size.",
        },
    },
)
async def ingest_file(
    file: UploadFile,
    dataset: Annotated[str, Form(description="Target dataset name for organising the file.")],
    service: Annotated[IngestionService, Depends(_get_ingestion_service)],
) -> IngestionResponse:
    """Ingest an uploaded data file.

    The file is validated, stored in the raw layer under
    ``raw/{dataset}/{timestamp}_{file_id}_{filename}``, and a Dagster
    job is triggered for processing. If Dagster is unreachable, the file
    is still stored and the response indicates that processing was not
    triggered.

    Args:
        file: The uploaded file (multipart form data).
        dataset: Target dataset name (form field).
        service: Ingestion service for this application.

    Returns:
        IngestionResponse with file metadata and processing status.
    """
    try:
        result = await service.ingest_file(file=file, dataset=dataset)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return IngestionResponse(**asdict(result))


@router.get(
    "/ingest/info",
    summary="Get ingestion endpoint configuration",
    description="Returns the current upload limits and allowed file types.",
)
def ingest_info(settings: Annotated[IngestionSettings, Depends(_get_ingestion_settings)]) -> IngestionInfoResponse:
    """Return ingestion configuration limits."""
    return IngestionInfoResponse(
        max_file_size_mb=settings.max_file_size_mb,
        allowed_extensions=settings.allowed_extensions,
    )
