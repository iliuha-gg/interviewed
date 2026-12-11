"""Обновляет типы DTO клиента из действующей схемы FastAPI."""

import json
from pathlib import Path
from typing import Any

from interview_app.main import app

NAMES = {
    "interview_app__modules__analytics__schemas__Overview": "StatisticsOverview",
    "interview_app__modules__mistakes__schemas__Overview": "MistakeOverview",
}


def ts(schema: dict[str, Any]) -> str:
    """Преобразует типы JSON Schema, используемые DTO проекта."""
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return NAMES.get(name, name)
    if "enum" in schema:
        return " | ".join(json.dumps(value) for value in schema["enum"])
    if "const" in schema:
        return json.dumps(schema["const"])
    if "anyOf" in schema:
        return " | ".join(ts(value) for value in schema["anyOf"])
    if schema.get("type") == "array":
        return f"Array<{ts(schema['items'])}>"
    if schema.get("type") == "object":
        value = schema.get("additionalProperties")
        return f"Record<string, {ts(value) if isinstance(value, dict) else 'unknown'}>"
    return {
        "integer": "number",
        "number": "number",
        "string": "string",
        "boolean": "boolean",
        "null": "null",
    }.get(schema.get("type", ""), "unknown")


def generate() -> str:
    """Генерирует интерфейсы запросов и ответов без данных пользователей."""
    lines = ["// Сгенерировано scripts/contracts.py из app.openapi().", ""]
    for name, obj in app.openapi()["components"]["schemas"].items():
        if name in {"LocalLogin", "HTTPValidationError", "ValidationError"}:
            continue
        name = NAMES.get(name, name)
        if "properties" not in obj:
            lines.append(f"export type {name} = {ts(obj)};")
            continue
        lines.append(f"export interface {name} {{")
        for key, prop in obj["properties"].items():
            optional = "" if key in obj.get("required", []) else "?"
            # Эти ответы FastAPI сериализует с response_model_exclude_none.
            if name in {"Question", "Feedback", "State"} and any(
                part.get("type") == "null" for part in prop.get("anyOf", [])
            ):
                optional = "?"
            lines.append(f"  {key}{optional}: {ts(prop)};")
        lines.extend(["}", ""])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    Path(__file__).resolve().parents[1].joinpath("src/api/contracts.ts").write_text(
        generate()
    )
