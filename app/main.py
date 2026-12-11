from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.responses import FileResponse

from app.api import accounts, budgets, categories, dashboard, settings, transactions
from app.web import router as web_router
from app.services.budgets import BudgetValidationError
from app.services.transactions import TransactionValidationError
from app.services.transactions import TransactionEditConflictError
from app.services.settings import SettingsValidationError
from app.services.functional import FunctionalValidationError

app = FastAPI(
    title="Pocket Ledger",
    openapi_tags=[
        {"name": "Health", "description": "API service health"},
        {"name": "Accounts", "description": "Account master data"},
        {"name": "Categories", "description": "Category and subcategory master data"},
        {"name": "Transactions", "description": "Financial transaction operations"},
        {"name": "Liabilities", "description": "Repayment and disbursement operations"},
        {"name": "Budgets", "description": "Budget periods and allocations"},
        {"name": "Goals", "description": "Savings goals"},
        {"name": "Analytics", "description": "Read-only financial analytics"},
        {"name": "Audit", "description": "Read-only append-only audit events"},
    ],
)
# S2-B: inert outside TEST enforce mode; protects financial routes in TEST only.
from app.security.middleware import TestFinancialAuthMiddleware

app.add_middleware(TestFinancialAuthMiddleware)
app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).parent / "static"),
    name="static",
)
frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    class ReactStaticFiles(StaticFiles):
        async def get_response(self, path: str, scope):
            index_file = Path(self.directory) / "index.html"
            candidate = (Path(self.directory) / path).resolve()
            if candidate.is_file():
                return await super().get_response(path, scope)
            if candidate.suffix:
                return await super().get_response(path, scope)
            return FileResponse(index_file)

    app.mount(
        "/ui-shell",
        ReactStaticFiles(directory=frontend_dist, html=True),
        name="ui-shell",
    )


@app.exception_handler(TransactionValidationError)
async def transaction_validation_error(
    request: Request, exc: TransactionValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "DOMAIN_VALIDATION_ERROR",
            "message": str(exc),
            "details": None,
            "detail": str(exc),
        },
    )


@app.exception_handler(TransactionEditConflictError)
async def transaction_edit_conflict_error(
    request: Request, exc: TransactionEditConflictError
) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "code": "STALE_TRANSACTION",
            "message": str(exc),
            "details": None,
            "detail": {"code": "STALE_TRANSACTION", "message": str(exc)},
        },
    )


@app.exception_handler(BudgetValidationError)
async def budget_validation_error(
    request: Request, exc: BudgetValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "DOMAIN_VALIDATION_ERROR",
            "message": str(exc),
            "details": None,
            "detail": str(exc),
        },
    )


@app.exception_handler(SettingsValidationError)
async def settings_validation_error(
    request: Request, exc: SettingsValidationError
) -> JSONResponse:
    message = str(exc)
    if "does not exist" in message:
        status_code = 404
        code = "NOT_FOUND"
    else:
        status_code = 409
        code = "STATE_CONFLICT"
    return JSONResponse(
        status_code=status_code,
        content={
            "code": code,
            "message": message,
            "details": None,
            "detail": message,
        },
    )


@app.exception_handler(FunctionalValidationError)
async def functional_validation_error(
    request: Request, exc: FunctionalValidationError
) -> JSONResponse:
    message = str(exc)
    status_code = 404 if "does not exist" in message else 422
    code = "NOT_FOUND" if status_code == 404 else "DOMAIN_VALIDATION_ERROR"
    return JSONResponse(
        status_code=status_code,
        content={
            "code": code,
            "message": message,
            "details": None,
            "detail": message,
        },
    )


@app.exception_handler(RequestValidationError)
async def request_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "REQUEST_VALIDATION_ERROR",
            "message": "Request validation failed",
            "details": exc.errors(),
            "detail": "Request validation failed",
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_error(
    request: Request, exc: HTTPException
) -> JSONResponse:
    code = "HTTP_ERROR"
    if exc.status_code == 404:
        code = "NOT_FOUND"
    elif exc.status_code == 409:
        code = "STATE_CONFLICT"
    elif exc.status_code == 400:
        code = "BAD_REQUEST"
    message = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": code,
            "message": message,
            "details": None,
            "detail": exc.detail,
        },
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


from app.api.v1 import router as api_v1_router
from app.api.security import router as security_router
from app.api.miniapp import router as miniapp_router

app.include_router(api_v1_router)
# S2-A: additive TEST-only protected probe; no global enforcement.
app.include_router(security_router)
app.include_router(miniapp_router)
miniapp_dist = Path(__file__).resolve().parent.parent / "features" / "telegram" / "dist"
if miniapp_dist.exists():
    app.mount("/miniapp", StaticFiles(directory=miniapp_dist, html=True), name="miniapp")


app.include_router(accounts.router)
app.include_router(categories.router)
app.include_router(transactions.router)
app.include_router(budgets.router)
app.include_router(dashboard.router)
app.include_router(settings.router)
app.include_router(web_router)