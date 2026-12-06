"""Centralized domain exceptions and FastAPI error handlers."""

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("voxguard.exceptions")


class VoxGuardException(Exception):
    """Base exception for all controlled domain/API errors."""

    def __init__(
        self,
        message: str,
        code: str = "APP_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


class AuthenticationError(VoxGuardException):
    def __init__(self, message: str = "Authentication failed.", code: str = "AUTHENTICATION_FAILED") -> None:
        super().__init__(message=message, code=code, status_code=status.HTTP_401_UNAUTHORIZED)


class AuthorizationError(VoxGuardException):
    def __init__(self, message: str = "Insufficient permissions.", code: str = "FORBIDDEN") -> None:
        super().__init__(message=message, code=code, status_code=status.HTTP_403_FORBIDDEN)


class ResourceNotFoundError(VoxGuardException):
    def __init__(self, message: str = "Requested resource was not found.", code: str = "NOT_FOUND") -> None:
        super().__init__(message=message, code=code, status_code=status.HTTP_404_NOT_FOUND)


class ConflictError(VoxGuardException):
    def __init__(
        self, message: str = "Resource conflict.", code: str = "CONFLICT", details: Any = None
    ) -> None:
        super().__init__(message=message, code=code, status_code=status.HTTP_409_CONFLICT, details=details)


class DomainValidationError(VoxGuardException):
    def __init__(
        self, message: str = "Validation failed.", code: str = "VALIDATION_ERROR", details: Any = None
    ) -> None:
        super().__init__(
            message=message,
            code=code,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=details,
        )


class PayloadTooLargeError(VoxGuardException):
    def __init__(self, message: str = "Request payload exceeds maximum allowed size.") -> None:
        super().__init__(
            message=message,
            code="PAYLOAD_TOO_LARGE",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )


def _error_response(
    status_code: int,
    code: str,
    message: str,
    request: Request,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": request_id,
            }
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent exception handlers to the FastAPI application."""

    @app.exception_handler(VoxGuardException)
    async def voxguard_exception_handler(request: Request, exc: VoxGuardException) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == status.HTTP_401_UNAUTHORIZED else None
        return _error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            request=request,
            details=exc.details,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        formatted_errors = [
            {
                "loc": list(err.get("loc", [])),
                "message": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="REQUEST_VALIDATION_ERROR",
            message="Input validation failed.",
            request=request,
            details=formatted_errors,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            code=f"HTTP_{exc.status_code}",
            message=str(exc.detail),
            request=request,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={"request_id": getattr(request.state, "request_id", None), "path": request.url.path},
        )
        return _error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
            request=request,
        )
