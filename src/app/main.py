from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .api.router import router
from .core.config import get_settings
from .core.exceptions import AppError
from .core.lifespan import lifespan
from .core.logging import setup_logger
from .core.middleware import setup_middleware

settings = get_settings()

logger = setup_logger(__name__)
setup_logger("sqlalchemy.pool").setLevel(settings.db_pool_log_level)
setup_logger("psycopg").setLevel(settings.psycopg_log_level)
setup_logger("sqlalchemy.engine").setLevel(settings.db_engine_log_level)


app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan, redirect_slashes=False)

setup_middleware(app)
app.include_router(router)


# Error handlers
@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError):
    """Generic Exception handler"""
    return JSONResponse(
        status_code=exc.status_code,
        content={"message": exc.message},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request,
    exc: RequestValidationError,
):
    """Custom RequestValidationError handler"""
    errors = []

    for error in exc.errors():
        location = error["loc"]
        errors.append(
            {
                "source": str(location[0]),
                "field": ".".join(map(str, location[1:])),
                "message": error["msg"],
                "type": error["type"],
            }
        )

    logger.warning("Request validation failed: %s", errors)

    return JSONResponse(
        status_code=422,
        content={
            "status": 422,
            "message": "Request validation failed.",
            "errors": errors,
        },
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, _exc: Exception):
    """Exception handler for unexpected errors"""
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"code": "internal_error", "message": "An unexpected error occurred."},
    )


@app.exception_handler(HTTPException)
async def http_error_handler(_request: Request, exc: HTTPException):
    if exc.status_code == 422 and isinstance(exc.detail, dict):
        return JSONResponse(status_code=422, content=exc.detail)
    if exc.status_code == 404:
        return JSONResponse(status_code=404, content={"code": "not_found", "message": exc.detail})
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)
