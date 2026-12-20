"""RFC 7807 Problem Details exception hierarchy and FastAPI handlers."""

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


class NexusError(Exception):
    """Base structured domain exception serialized as RFC 7807 JSON."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_type: str = "https://nexus.local/errors/internal"
    title: str = "Internal Server Error"

    def __init__(
        self,
        detail: str,
        *,
        status_code: int | None = None,
        error_type: str | None = None,
        title: str | None = None,
        extensions: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        if error_type is not None:
            self.error_type = error_type
        if title is not None:
            self.title = title
        self.extensions = extensions or {}


class AuthenticationError(NexusError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_type = "https://nexus.local/errors/unauthenticated"
    title = "Authentication Required"


class PermissionDeniedError(NexusError):
    status_code = status.HTTP_403_FORBIDDEN
    error_type = "https://nexus.local/errors/forbidden"
    title = "Permission Denied"


class ResourceNotFoundError(NexusError):
    status_code = status.HTTP_404_NOT_FOUND
    error_type = "https://nexus.local/errors/not-found"
    title = "Resource Not Found"


class ConflictError(NexusError):
    status_code = status.HTTP_409_CONFLICT
    error_type = "https://nexus.local/errors/conflict"
    title = "Resource Conflict"


class ValidationFailedError(NexusError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_type = "https://nexus.local/errors/bad-request"
    title = "Invalid Request"


class ConfigurationError(NexusError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_type = "https://nexus.local/errors/not-configured"
    title = "Service Not Configured"


def _problem_response(
    *,
    status_code: int,
    error_type: str,
    title: str,
    detail: str,
    instance: str,
    extensions: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
        "request_id": request_id_ctx.get(),
    }
    if extensions:
        body.update(extensions)
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type="application/problem+json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent RFC 7807 handlers to the FastAPI application."""

    @app.exception_handler(NexusError)
    async def handle_nexus_error(request: Request, exc: NexusError) -> JSONResponse:
        return _problem_response(
            status_code=exc.status_code,
            error_type=exc.error_type,
            title=exc.title,
            detail=exc.detail,
            instance=str(request.url.path),
            extensions=exc.extensions,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        return _problem_response(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_type="https://nexus.local/errors/validation",
            title="Request Validation Failed",
            detail="One or more request parameters failed validation.",
            instance=str(request.url.path),
            extensions={"errors": safe_errors},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled application error",
            extra={"extra_fields": {"path": request.url.path}},
        )
        return _problem_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_type="https://nexus.local/errors/internal",
            title="Internal Server Error",
            detail="An unexpected error occurred. Reference request_id when contacting support.",
            instance=str(request.url.path),
        )
