from __future__ import annotations

from typing import Any, Dict, Type, TypeVar


T = TypeVar("T")


def model_validate(model_cls: Type[T], data: Any) -> T:
    """
    Pydantic v1/v2 compatibility:
    - v2: Model.model_validate(data)
    - v1: Model.parse_obj(data)
    """
    if hasattr(model_cls, "model_validate"):
        return model_cls.model_validate(data)  # type: ignore[attr-defined]
    return model_cls.parse_obj(data)  # type: ignore[attr-defined]


def model_dump(model: Any, by_alias: bool = False) -> Dict[str, Any]:
    """
    Pydantic v1/v2 compatibility:
    - v2: model.model_dump(...)
    - v1: model.dict(...)
    """
    if hasattr(model, "model_dump"):
        return model.model_dump(by_alias=by_alias)  # type: ignore[attr-defined]
    return model.dict(by_alias=by_alias)  # type: ignore[attr-defined]

