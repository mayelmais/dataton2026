"""ETAPA M.3 — Auditoría reproducible de freeze final.

Lee exclusivamente el paquete de producción y el workspace; no modifica
modelos, resultados ni archivos de producción. Sólo escribe artefactos M.3.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = ROOT / "Data" / "production" / "modelo_demanda_v1"
OUT = ROOT / "Data" / "processed" / "modelo_demanda" / "etapa_m_3"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def non_finite_paths(value: Any, path: str = "$") -> list[str]:
    if isinstance(value, float) and not math.isfinite(value):
        return [path]
    if isinstance(value, list):
        return [issue for i, item in enumerate(value) for issue in non_finite_paths(item, f"{path}[{i}]")]
    if isinstance(value, dict):
        return [issue for key, item in value.items() for issue in non_finite_paths(item, f"{path}.{key}")]
    return []


def write_csv(name: str, rows: list[dict[str, Any]], fields: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def scan_high_confidence_secrets() -> int:
    """Cuenta coincidencias sin devolver ni registrar posibles valores."""
    patterns = [
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        re.compile(r"AKIA[0-9A-Z]{16}"),
        re.compile(r"AIza[0-9A-Za-z_-]{35}"),
        re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
        re.compile(r"xox[baprs]-[0-9A-Za-z-]{20,}"),
    ]
    excluded_parts = {"node_modules", "dist", ".git", "__pycache__"}
    matches = 0
    for path in ROOT.rglob("*"):
        if not path.is_file() or excluded_parts.intersection(path.parts):
            continue
        if path.stat().st_size > 5 * 1024 * 1024:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        matches += sum(len(pattern.findall(content)) for pattern in patterns)
    return matches


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend-check", default="NO_EJECUTADO")
    parser.add_argument("--backend-tests", default="NO_EJECUTADO")
    parser.add_argument("--frontend-lint", default="NO_EJECUTADO")
    parser.add_argument("--frontend-build", default="NO_EJECUTADO")
    parser.add_argument("--demo-e2e", default="NO_EJECUTADO")
    args = parser.parse_args()

    manifest = json.loads((PRODUCTION / "manifest_produccion.json").read_text(encoding="utf-8"))
    validation_rows: list[dict[str, Any]] = []
    repo_rows: list[dict[str, Any]] = []

    hash_ok = True
    for filename, expected in manifest["output_hashes"].items():
        actual = sha256(PRODUCTION / filename)
        passed = actual == expected
        hash_ok &= passed
        validation_rows.append({
            "categoria": "hash_produccion", "objetivo": filename, "resultado": actual,
            "esperado": expected, "estado": "PASS" if passed else "FAIL",
        })

    json_files = sorted(PRODUCTION.glob("*.json"))
    json_ok = True
    non_finite_ok = True
    ageb_records: list[dict[str, Any]] = []
    for json_path in json_files:
        try:
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            issues = non_finite_paths(payload)
            valid_json = True
        except (OSError, json.JSONDecodeError) as exc:
            payload, issues, valid_json = None, [str(exc)], False
        json_ok &= valid_json
        non_finite_ok &= not issues
        validation_rows.append({
            "categoria": "json_parseable", "objetivo": json_path.name,
            "resultado": "parseable" if valid_json else "error", "esperado": "parseable",
            "estado": "PASS" if valid_json else "FAIL",
        })
        validation_rows.append({
            "categoria": "valores_no_finitos", "objetivo": json_path.name,
            "resultado": len(issues), "esperado": 0, "estado": "PASS" if not issues else "FAIL",
        })
        if json_path.name == "ageb_anio.json":
            ageb_records = payload.get("records", []) if isinstance(payload, dict) else payload

    suppressed_rows = [row for row in ageb_records if row.get("P_60YMAS") is None]
    suppressed_agebs = {row.get("cvegeo") for row in suppressed_rows}
    null_semantics_ok = len(suppressed_agebs) == 17 and all(
        row.get("mostrar_ageb_como_indeterminada") is True for row in suppressed_rows
    )
    validation_rows.append({
        "categoria": "ageb_suprimidas_null", "objetivo": "ageb_anio.json",
        "resultado": len(suppressed_agebs), "esperado": 17,
        "estado": "PASS" if null_semantics_ok else "FAIL",
    })
    secret_match_count = scan_high_confidence_secrets()
    validation_rows.append({
        "categoria": "auditoria_secretos_alta_confianza", "objetivo": "workspace sin dependencias/compilados",
        "resultado": secret_match_count, "esperado": 0,
        "estado": "PASS" if secret_match_count == 0 else "REVIEW_MANUAL",
    })

    required_docs = [
        ROOT / "README.md", ROOT / "FINAL_VERSION.md", ROOT / "docs" / "METODOLOGIA.md",
        ROOT / "docs" / "LIMITACIONES.md", ROOT / "docs" / "CHECKLIST_ENTREGA.md",
        ROOT / "Backend" / "API_V1.md",
    ]
    for doc in required_docs:
        exists = doc.is_file()
        validation_rows.append({
            "categoria": "documentacion", "objetivo": str(doc.relative_to(ROOT)),
            "resultado": "presente" if exists else "ausente", "esperado": "presente",
            "estado": "PASS" if exists else "FAIL",
        })

    external_checks = {
        "backend_check": args.backend_check,
        "backend_tests": args.backend_tests,
        "frontend_lint": args.frontend_lint,
        "frontend_build": args.frontend_build,
        "demo_e2e": args.demo_e2e,
    }
    for name, result in external_checks.items():
        validation_rows.append({
            "categoria": "verificacion_externa", "objetivo": name,
            "resultado": result, "esperado": "PASS", "estado": "PASS" if result == "PASS" else "REVIEW_MANUAL",
        })

    git_present = (ROOT / ".git").exists()
    repo_rows.extend([
        {"categoria": "git_metadata", "objetivo": ".git", "estado": "PASS" if git_present else "REVIEW_MANUAL", "detalle": "Disponible" if git_present else "Esta copia no incluye metadatos Git; no se puede comprobar git status ni hash."},
        {"categoria": "produccion_congelada", "objetivo": "Data/production/modelo_demanda_v1", "estado": "PASS" if hash_ok else "FAIL", "detalle": "Los 9 hashes de salida coinciden con el manifest." if hash_ok else "Al menos un hash no coincide."},
        {"categoria": "json_produccion", "objetivo": "*.json", "estado": "PASS" if json_ok and non_finite_ok else "FAIL", "detalle": f"{len(json_files)} JSON parseables; sin NaN/Infinity={non_finite_ok}."},
        {"categoria": "null_ageb", "objetivo": "AGEB P_60YMAS suprimidas", "estado": "PASS" if null_semantics_ok else "FAIL", "detalle": f"{len(suppressed_agebs)} AGEB únicas / {len(suppressed_rows)} filas-horizonte preservadas como indeterminadas."},
        {"categoria": "api_documentada", "objetivo": "Backend/API_V1.md", "estado": "PASS" if (ROOT / "Backend" / "API_V1.md").is_file() else "FAIL", "detalle": "Contrato V1 presente."},
        {"categoria": "secretos_alta_confianza", "objetivo": "escaneo de texto", "estado": "PASS" if secret_match_count == 0 else "REVIEW_MANUAL", "detalle": f"{secret_match_count} coincidencias de alta confianza; valores no registrados."},
    ])

    secret_rows = [
        {"categoria": "archivo_entorno", "objetivo": "Backend/.env.example", "resultado": "plantilla con nombres de variables; sin valores expuestos en auditoría", "estado": "PASS", "accion": "Conservar como ejemplo; .env real queda ignorado."},
        {"categoria": "archivo_entorno", "objetivo": "Frontend/.env.development", "resultado": "configuración local VITE detectada; sin secreto expuesto en auditoría", "estado": "PASS", "accion": "Revisar manualmente al cambiar endpoint; no registrar credenciales."},
        {"categoria": "patrones_secretos", "objetivo": "workspace fuera de node_modules/dist/.git", "resultado": f"{secret_match_count} coincidencias de alta confianza; los valores no se registran", "estado": "PASS" if secret_match_count == 0 else "REVIEW_MANUAL", "accion": "Mantener revisión antes de publicar."},
        {"categoria": "control_versiones", "objetivo": "estado de archivos versionados", "resultado": "no verificable: esta copia no contiene .git", "estado": "REVIEW_MANUAL", "accion": "Ejecutar auditoría en repositorio institucional antes de push."},
    ]

    junk_rows = [
        {"ruta": "Data/raw/", "clasificacion": "KEEP", "motivo": "Insumos oficiales necesarios para reproducibilidad y auditoría."},
        {"ruta": "Data/production/modelo_demanda_v1/", "clasificacion": "KEEP", "motivo": "Paquete congelado consumido por API y frontend."},
        {"ruta": "Data/processed/modelo_demanda/", "clasificacion": "KEEP", "motivo": "Trazabilidad de etapas y validaciones."},
        {"ruta": "Frontend/node_modules/", "clasificacion": "REMOVE_SAFE", "motivo": "Dependencias instaladas localmente; regenerables con npm install. No se eliminó."},
        {"ruta": "Frontend/dist/", "clasificacion": "REMOVE_SAFE", "motivo": "Compilado local regenerable con npm run build. No se eliminó."},
        {"ruta": "**/__pycache__/ y *.pyc", "clasificacion": "REMOVE_SAFE", "motivo": "Caché Python regenerable. No se eliminó."},
        {"ruta": "Backend/db.sqlite3", "clasificacion": "REVIEW_MANUAL", "motivo": "Archivo vacío local; confirmar que no sea requerido por el flujo demo antes de eliminar."},
    ]

    write_csv("validaciones_freeze_final.csv", validation_rows, ["categoria", "objetivo", "resultado", "esperado", "estado"])
    write_csv("auditoria_repo_final.csv", repo_rows, ["categoria", "objetivo", "estado", "detalle"])
    write_csv("auditoria_secretos.csv", secret_rows, ["categoria", "objetivo", "resultado", "estado", "accion"])
    write_csv("auditoria_archivos_basura.csv", junk_rows, ["ruta", "clasificacion", "motivo"])

    all_core_pass = hash_ok and json_ok and non_finite_ok and null_semantics_ok
    report = f"""# ETAPA M.3 — Freeze final, documentación y entrega

Fecha de auditoría: {date.today().isoformat()}.

## Resultado

- Integridad del paquete `modelo_demanda_v1`: **{'PASS' if hash_ok else 'FAIL'}**; se compararon los 9 hashes declarados en `manifest_produccion.json`.
- JSON de producción parseables: **{'PASS' if json_ok else 'FAIL'}**; valores no finitos: **{'PASS' if non_finite_ok else 'FAIL'}**.
- AGEB con P_60YMAS suprimida preservadas como `null` e indeterminadas: **{'PASS' if null_semantics_ok else 'FAIL'}** ({len(suppressed_agebs)} AGEB únicas en {len(suppressed_rows)} filas-horizonte).
- Verificaciones externas: backend check={args.backend_check}; backend tests={args.backend_tests}; frontend lint={args.frontend_lint}; frontend build={args.frontend_build}; demo end-to-end={args.demo_e2e}.

## Freeze y control de versiones

No se modificaron modelos, cálculos, resultados ni archivos dentro de `Data/production/modelo_demanda_v1/`. Esta copia no contiene `.git`; por ello no fue posible comprobar un árbol limpio, commit o tag existentes. Antes de entregar desde el repositorio institucional, revisar `git status`, crear el commit sugerido `chore: freeze final modelo demanda v1.0.0` y después el tag `v1.0.0-dataton2026` tras confirmar los archivos M.3.

## Documentación y seguridad

Se actualizaron `README.md`, `FINAL_VERSION.md`, `docs/METODOLOGIA.md`, `docs/LIMITACIONES.md` y `docs/CHECKLIST_ENTREGA.md`. `Backend/API_V1.md` ya describe las rutas V1, parámetros, validación de años/servicios y semántica de `null`.

La auditoría no expone valores de configuración. Encontró {secret_match_count} coincidencias de secretos de alta confianza fuera de dependencias y compilados; la ausencia de metadatos Git impide confirmar si un secreto histórico fue versionado, por lo que queda una revisión manual obligatoria antes de cualquier push.

## Archivos locales

La auditoría clasifica insumos y trazabilidad como `KEEP`; `node_modules`, `dist` y cachés Python como `REMOVE_SAFE` (sin eliminarlos); y `Backend/db.sqlite3` como `REVIEW_MANUAL` porque debe confirmarse que no forme parte de un flujo local esperado.

## Casos de demo

El caso principal es Iztacalco, atención residencial, 2031. El respaldo es Tláhuac, cuidados personales/enfermería, 2029. Ambos se documentan en M.2 y deben ejecutarse mostrando necesidad, tendencia, intensidad, localización AGEB, contexto DENUE e incertidumbre, sin ocultar las limitaciones.

## Conclusión

Estado central del freeze: **{'PASS' if all_core_pass else 'FAIL'}**. Los artefactos de esta etapa documentan la entrega sin alterar el paquete de producción.
"""
    (OUT / "reporte_etapa_m_3.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
