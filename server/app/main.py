"""FastAPI application: device socket, GraphQL API and the admin UI."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api.schema import graphql_router
from .config import Config, load_config
from .device.hub import DeviceHub
from .device.ws import router as device_router
from .logging_setup import setup_logging
from .services import Services, build_services
from .training.jobs import TrainingManager
from .training.samples import SampleStore

log = logging.getLogger("smart_assistant")


async def _load_models(services: Services) -> None:
    """Heavy loads run in threads so the server accepts connections at once."""
    await asyncio.gather(asyncio.to_thread(services.asr.load), asyncio.to_thread(services.tts.load))
    await services.tts.warm_up()
    await services.llm.warm_up()
    services.bus.publish("system", "models_loaded", {"asr": services.asr.ready, "tts": services.tts.ready})


def create_app(config: Optional[Config] = None, services: Optional[Services] = None,
               load_models: bool = True) -> FastAPI:
    config = config or load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = services or build_services(config)
        s.bus.bind_loop(asyncio.get_running_loop())
        s.hub = s.hub or DeviceHub()
        s.samples = s.samples or SampleStore(config.data_dir / "wake_samples")
        s.trainer = s.trainer or TrainingManager(s)
        await s.llm.start()
        s.knowledge.seed_from_profile(s.profile.knowledge_path)  # type: ignore[attr-defined]
        app.state.services = s
        loader = asyncio.create_task(_load_models(s)) if load_models else None
        log.info("Smart Assistant server %s on %s:%s", __version__, config.host, config.port)
        yield
        if loader is not None:
            loader.cancel()
        await s.llm.close()

    app = FastAPI(title="Smart Assistant", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.include_router(device_router)
    app.include_router(graphql_router(), prefix="/graphql")

    @app.get("/health")
    async def health() -> dict:
        s: Services = app.state.services
        return {"ok": True, "version": __version__, "asr": s.asr.ready, "tts": s.tts.ready,
                "devices": len(s.hub.all()) if s.hub else 0}

    @app.get("/media/samples/{sample_id}.wav")
    async def sample_audio(sample_id: str) -> Response:
        s: Services = app.state.services
        if s.samples is None or s.samples.get(sample_id) is None:
            raise HTTPException(404, "sample not found")
        return Response(s.samples.wav_bytes(sample_id), media_type="audio/wav")

    _mount_admin(app, config)
    return app


def _mount_admin(app: FastAPI, config: Config) -> None:
    dist = config.admin_dist
    if (dist / "index.html").exists():
        app.mount("/admin/assets", StaticFiles(directory=dist / "assets"), name="admin-assets")

        @app.get("/admin/{path:path}", include_in_schema=False)
        async def admin(path: str = "") -> FileResponse:
            return FileResponse(dist / "index.html")
    else:
        @app.get("/admin", include_in_schema=False)
        async def admin_missing() -> HTMLResponse:
            return HTMLResponse("<h1>Admin UI not built</h1><p>Run <code>npm install && npm run build</code>"
                                " in <code>server/admin-ui</code>, then reload.</p>", status_code=503)

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/admin/")


def run() -> None:
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(description="Smart Assistant server")
    parser.add_argument("--config", default=None, help="path to config.ini")
    args = parser.parse_args()
    config = load_config(args.config)
    setup_logging(config.log_level, config.log_file)
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="warning",
                ws_ping_interval=None)
