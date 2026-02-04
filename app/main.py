from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.controllers import audio as audio_controller
from app.controllers import demo as demo_controller
from app.controllers import project as project_controller
from app.services import storage


def create_app() -> FastAPI:
    storage.ensure_projects_layout()

    app = FastAPI(title="pingyin_fastlabel_demo")
    app.include_router(project_controller.router)
    app.include_router(audio_controller.router)
    app.include_router(demo_controller.router)

    static_dir = storage._repo_root() / "app" / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir), html=False), name="static")

    @app.get("/")
    def index():
        return FileResponse(str(static_dir / "index.html"))

    return app


app = create_app()
