from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.models.schemas import MatchMode, Project
from app.services import storage
from app.utils.pydantic_compat import model_dump


router = APIRouter(prefix="/api/project", tags=["project"])


@router.post("/create", response_model=Project)
def create_project() -> Project:
    return storage.create_project()


@router.get("/{project_id}", response_model=Project)
def get_project(project_id: str) -> Project:
    return storage.load_project(project_id)


@router.post("/{project_id}/rule/update")
async def update_rule(project_id: str, request: Request):
    project = storage.load_project(project_id)
    payload = await request.json()
    rule_id = payload.get("rule_id")
    if not rule_id:
        raise HTTPException(status_code=400, detail="missing rule_id")

    found = None
    for r in project.rules:
        if r.rule_id == rule_id:
            found = r
            break
    if found is None:
        raise HTTPException(status_code=404, detail="unknown rule_id")

    if "enabled" in payload:
        found.enabled = bool(payload["enabled"])
    if "from" in payload:
        found.from_text = str(payload["from"])
        found.min_len = max(1, len(found.from_text))
    if "to" in payload:
        found.to_text = str(payload["to"])

    storage.save_project(project)
    return {"rules": [model_dump(r, by_alias=True) for r in project.rules]}


@router.post("/{project_id}/hyperparameters/update")
async def update_hyperparameters(project_id: str, request: Request):
    project = storage.load_project(project_id)
    payload = await request.json()

    hp = project.hyperparameters
    if "min_len_for_edit_rules" in payload:
        hp.min_len_for_edit_rules = int(payload["min_len_for_edit_rules"])
    if "min_len_for_swap_rules" in payload:
        hp.min_len_for_swap_rules = int(payload["min_len_for_swap_rules"])
    if "match_mode" in payload:
        hp.match_mode = MatchMode(str(payload["match_mode"]))
    if "allow_substring_fallback" in payload:
        hp.allow_substring_fallback = bool(payload["allow_substring_fallback"])

    storage.save_project(project)
    return {"hyperparameters": model_dump(project.hyperparameters)}
