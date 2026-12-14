"""FastAPI entry point for the two next-day Delhi development products."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from phase4.design import DAILY, HOURLY
from .artifacts import load_bundle
from .contracts import ForecastError, ForecastRequest, ForecastResponse, HourlyRequest, Product
from .demo import synthetic_bundles
from .inference import forecast, warning_options
from .inputs import Phase3Replay

ARTIFACT_VARIABLES = {DAILY: "PHASE6A_DAILY_ARTIFACT", HOURLY: "PHASE6A_HOURLY_ARTIFACT"}
LOGGER = logging.getLogger("phase6a")


def event(level, name, **fields):
    LOGGER.log(level, json.dumps({
        "timestamp_utc": datetime.now(timezone.utc).isoformat(), "event": name, **fields,
    }, allow_nan=False))


def create_app(artifact_paths: dict[Product, Path] | None = None, *, profile: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        if not LOGGER.handlers:
            LOGGER.addHandler(logging.StreamHandler())
            LOGGER.setLevel(logging.INFO)
            LOGGER.propagate = False
        active_profile = profile if profile is not None else (
            "artifact" if artifact_paths is not None else os.environ.get("PHASE6A_PROFILE", "artifact")
        )
        if active_profile not in {"artifact", "synthetic", "final"}:
            raise ValueError("PHASE6A_PROFILE must be 'artifact', 'final' or 'synthetic'")
        app.state.profile = active_profile
        app.state.replays = {}
        app.state.final = None
        if active_profile == "final":
            from .final import FinalModels, FinalReplay
            app.state.bundles = {}
            try:
                final = FinalModels(os.environ["AQI_RELEASE"], os.environ["AQI_RELEASE_SHA256"],
                                    int(os.environ.get("AQI_DELAY_HOURS", "3")))
            except Exception as exc:
                event(logging.ERROR, "release_unavailable", error_type=type(exc).__name__)
            else:
                app.state.final = final
                for product in ARTIFACT_VARIABLES:
                    app.state.bundles[product] = final
                    try:
                        app.state.replays[product] = FinalReplay(product, final.delay)
                    except (OSError, ValueError, KeyError) as exc:
                        event(logging.WARNING, "replay_unavailable", product=product, error_type=type(exc).__name__)
            yield
            return
        if active_profile == "synthetic":
            app.state.bundles = synthetic_bundles()
            event(logging.INFO, "synthetic_fixtures_loaded", products=list(app.state.bundles))
            yield
            return
        paths = artifact_paths
        if paths is None:
            paths = {product: Path(os.environ[key]) for product, key in ARTIFACT_VARIABLES.items()
                     if os.environ.get(key)}
        app.state.bundles = {}
        for product, path in paths.items():
            try:
                bundle = load_bundle(path, product)
            except Exception as exc:
                event(logging.ERROR, "artifact_load_error", product=product, error_type=type(exc).__name__)
                continue
            app.state.bundles[product] = bundle
            try:
                app.state.replays[product] = Phase3Replay(bundle.manifest)
            except (OSError, ValueError) as exc:
                event(logging.WARNING, "replay_source_unavailable", product=product, error_type=type(exc).__name__)
            event(logging.INFO, "artifact_loaded", product=product, model_version=bundle.manifest.version,
                  historical_replay_available=product in app.state.replays)
        yield

    app = FastAPI(title="Delhi Air Quality Forecasting", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    def error_response(request, status, code, message, **details):
        request_id = request.state.request_id
        event(logging.ERROR if status >= 500 else logging.WARNING, "request_error",
              request_id=request_id, status=status, code=code,
              **getattr(request.state, "prediction_context", {}))
        return JSONResponse(status_code=status, content={
            "error": {"code": code, "message": message, **details}, "request_id": request_id,
        })

    @app.exception_handler(ForecastError)
    async def forecast_error(request: Request, exc: ForecastError):
        return error_response(request, exc.status, exc.code, str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields = [{"location": error["loc"], "type": error["type"]} for error in exc.errors()]
        return error_response(request, 422, "invalid_request", "Request does not match the API schema", fields=fields)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        products = {product: product in app.state.bundles for product in ARTIFACT_VARIABLES}
        healthy = all(products.values())
        if app.state.profile == "final":
            healthy = healthy and all(product in app.state.replays for product in products)
        return JSONResponse(status_code=200 if healthy else 503, content={
            "status": "ready" if healthy else "unavailable", "profile": app.state.profile, "artifacts_loaded": products,
            "historical_replay": {product: product in app.state.replays for product in products},
            "live_available": False,
        })

    @app.get("/models")
    def models():
        result = {}
        for product in ARTIFACT_VARIABLES:
            bundle = app.state.bundles.get(product)
            if bundle is None:
                result[product] = {"status": "unavailable"}
                continue
            if app.state.final is not None:
                result[product] = bundle.describe(product, app.state.replays.get(product))
                continue
            start, stop = bundle.manifest.replay_dates
            result[product] = {
                "status": "loaded", "artifact": bundle.manifest.model_dump(mode="json"),
                "target_start_inclusive": start, "target_end_exclusive": stop,
                "historical_replay_available": product in app.state.replays,
                "warning_policies": warning_options(bundle), "default_warning_policy": "point_threshold",
            }
        return {"profile": app.state.profile, "live_available": False, "models": result}

    @app.get("/models/provenance")
    def provenance():
        if app.state.final is not None:
            return {"profile": "final", "sha256": app.state.final.checksum, "manifest": app.state.final.manifest}
        return models()

    def run(request: Request, product: Product, body: ForecastRequest) -> ForecastResponse:
        request.state.prediction_context = {
            "product": product, "mode": body.mode, "target_date": body.target_date.isoformat(),
            "station_id": getattr(body, "station_id", None),
        }
        if body.mode == "live":
            raise ForecastError(503, "live_unavailable", "Live forecasting requires a verified issue-time feature feed")
        bundle = app.state.bundles.get(product)
        if bundle is None:
            raise ForecastError(503, "model_unavailable", "No loadable artifact is configured for this product")
        request.state.prediction_context["model_version"] = (
            bundle.manifest["version"] if app.state.final is not None else bundle.manifest.version)
        replay = app.state.replays.get(product)
        started = perf_counter()
        try:
            if app.state.final is not None:
                result = bundle.forecast(product, body, replay)
            else:
                result = forecast(bundle, body, replay.read if replay is not None else None)
        except ForecastError:
            raise
        except Exception as exc:
            request.state.prediction_context["error_type"] = type(exc).__name__
            raise ForecastError(500, "forecast_failed", "The service could not produce this forecast") from exc
        event(logging.INFO, "forecast_generated", request_id=request.state.request_id,
              **request.state.prediction_context, model_family=result.model_family,
              input_source=result.input_source, issue_time_utc=result.issue_time_utc.isoformat(),
              warning_policy=result.forecasts[0].warning.policy, forecast_count=len(result.forecasts),
              severe_count=sum(row.warning.severe for row in result.forecasts),
              prediction_min=min(row.value for row in result.forecasts),
              prediction_max=max(row.value for row in result.forecasts),
              missing_feature_count=sum(len(row.missing_features) for row in result.forecasts),
              elapsed_ms=round((perf_counter() - started) * 1000, 2))
        return result

    @app.post("/forecasts/daily-aqi", response_model=ForecastResponse)
    def daily(body: ForecastRequest, request: Request):
        return run(request, DAILY, body)

    @app.post("/forecasts/hourly-pm25", response_model=ForecastResponse)
    def hourly(body: HourlyRequest, request: Request):
        return run(request, HOURLY, body)

    return app


app = create_app()
