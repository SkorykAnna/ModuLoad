from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.approvals import router as approvals_router
from app.auth import area_reader
from app.auth import router as auth_router
from app.config import Settings
from app.crews import router as crews_router
from app.dashboard import router as dashboard_router
from app.db.health import build_engine, check_database
from app.directories import router as directories_router
from app.documents import router as documents_router
from app.errors import ApiError
from app.execution import router as execution_router
from app.local_dispatch import router as local_dispatch_router
from app.ratecon_api import router as ratecon_router
from app.references import router as reference_router
from app.road_routes import router as road_router
from app.scenarios import router as scenarios_router
from app.shipments import router as shipments_router
from app.tracking import router as tracking_router
from app.trip_plans import router as trip_plans_router
from app.trips import router as trips_router
from app.users import router as users_router
from app.warehouse import router as warehouse_router


class HealthResponse(BaseModel):
    status: Literal["alive", "ready"]
    demo_mode: Literal[True] = True
    milestone: str = "Phase 1 foundation"


class ErrorResponse(BaseModel):
    code: str
    message: str
    field_errors: dict[str, list[str]] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    correlation_id: str
    change_request_id: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = build_engine(config)
        application.state.engine = engine
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    application = FastAPI(
        title="ModuLoad demo",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    application.state.settings = config
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=config.allowed_hosts())
    freight = [Depends(area_reader("shipments"))]
    application.include_router(auth_router)
    application.include_router(reference_router)
    application.include_router(users_router)
    for freight_router in (
        shipments_router,
        tracking_router,
        road_router,
        ratecon_router,
        trips_router,
        scenarios_router,
        local_dispatch_router,
        trip_plans_router,
        execution_router,
        documents_router,
    ):
        application.include_router(freight_router, dependencies=freight)
    application.include_router(dashboard_router, dependencies=[Depends(area_reader("money"))])
    application.include_router(warehouse_router, dependencies=[Depends(area_reader("warehouse"))])
    application.include_router(directories_router)
    application.include_router(crews_router)
    application.include_router(approvals_router)

    @application.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status,
            content=ErrorResponse(
                code=error.code,
                message=error.message,
                correlation_id=request.state.correlation_id,
                change_request_id=getattr(error, "change_request_id", None) or None,
            ).model_dump(exclude_none=True),
        )

    @application.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
        fields: dict[str, list[str]] = {}
        for issue in error.errors():
            field = ".".join(str(part) for part in issue["loc"])
            fields.setdefault(field, []).append(issue["msg"])
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                code="VALIDATION_ERROR",
                message="Check the highlighted fields.",
                field_errors=fields,
                correlation_id=request.state.correlation_id,
            ).model_dump(),
        )

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, _error: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content=ErrorResponse(
                code="DATABASE_UNAVAILABLE",
                message="The database is unavailable. Retry shortly.",
                correlation_id=request.state.correlation_id,
            ).model_dump(),
        )

    @application.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.correlation_id = str(uuid4())
        response: Response
        if request.method in {"POST", "PATCH", "PUT", "DELETE"} and not config.origin_allowed(
            request.headers.get("origin"), request.headers.get("host")
        ):
            response = await api_error(
                request,
                ApiError(
                    403,
                    "ORIGIN_DENIED",
                    "Open ModuLoad from its own web interface to make changes.",
                ),
            )
        else:
            response = await call_next(request)
        response.headers["X-Correlation-ID"] = request.state.correlation_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @application.get("/api/v1/health/live", response_model=HealthResponse)
    def live() -> HealthResponse:
        return HealthResponse(status="alive")

    @application.get(
        "/api/v1/health/ready",
        response_model=HealthResponse,
        responses={503: {"model": ErrorResponse}},
    )
    def ready(request: Request) -> HealthResponse | JSONResponse:
        engine = request.app.state.engine
        try:
            available = engine is not None and check_database(engine)
        except SQLAlchemyError:
            available = False
        if not available:
            error = ErrorResponse(
                code="DATABASE_NOT_READY",
                message="The database is not reachable or not migrated to the current schema.",
                correlation_id=request.state.correlation_id,
            )
            return JSONResponse(status_code=503, content=error.model_dump())
        return HealthResponse(status="ready")

    return application


app = create_app()
