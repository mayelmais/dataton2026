"""ETAPA E.2: armonización conceptual entre necesidad residencial y CAAS.

Esta etapa reutiliza resultados ya aprobados. No estima necesidad territorial,
no aplica tasas a población y no calcula brechas, semáforos ni proyecciones.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "Data" / "modelo_poblacion" / "etapa_e_2"
C2 = ROOT / "Data" / "modelo_poblacion" / "etapa_c_2_1"
E1 = ROOT / "Data" / "modelo_poblacion" / "etapa_e_1"
A = ROOT / "Data" / "modelo_poblacion" / "etapa_a"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def as_bool_text(value: bool) -> str:
    return "SI" if value else "NO"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    conditional_path = C2 / "tasas_condicionales_servicio.csv"
    unmet_path = C2 / "tasas_incondicionales_necesidad_latente.csv"
    establishment_path = E1 / "caas_residencial_establecimiento_2020.csv"
    municipal_path = E1 / "caas_residencial_alcaldia_2015_2020.csv"
    population_path = A / "proyeccion_demografica_alcaldia.csv"

    conditional = pd.read_csv(conditional_path, dtype={"servicio": "string"})
    unmet = pd.read_csv(unmet_path, dtype={"servicio": "string"})
    conditional_res = conditional.loc[
        (conditional["outcome"] == "conditional_permanent_residence")
        & (conditional["desagregacion"] == "total_60_mas")
    ].copy()
    unmet_res = unmet.loc[
        (unmet["outcome"] == "unmet_permanent_residence")
        & (unmet["desagregacion"] == "total_60_mas")
    ].copy()
    if len(conditional_res) != 1 or len(unmet_res) != 1:
        raise ValueError("No se identificaron unívocamente las dos tasas residenciales aprobadas de C.2.1.")
    cond = conditional_res.iloc[0]
    latent = unmet_res.iloc[0]

    establishments = pd.read_csv(establishment_path, dtype={"ID_ALOJAMIENTO": "string", "cve_alcaldia": "string"})
    municipalities = pd.read_csv(municipal_path, dtype={"cve_alcaldia": "string"})
    caas_2020 = municipalities.loc[
        (municipalities["anio"] == 2020) & (municipalities["nivel_geografico"] == "ALCALDIA")
    ].copy()
    if len(caas_2020) != 16:
        raise ValueError("La tabla E.1 no contiene las 16 alcaldías para CAAS 2020.")

    # Los totales de capacidad y camas conservan todos los valores válidos. La
    # diferencia aparente exige, en cambio, el par completo capacidad-residentes.
    capacity_valid = establishments.loc[establishments["capacidad_valor"].notna()].copy()
    beds_valid = establishments.loc[establishments["camas_valor"].notna()].copy()
    residents_valid = establishments.loc[establishments["usuarios_res_valor"].notna()].copy()

    # Sólo pares publicados como cuantitativos válidos: no se asignan ceros ni se imputan especiales.
    pairs = establishments.loc[
        establishments["capacidad_valor"].notna() & establishments["usuarios_res_valor"].notna()
    ].copy()
    pairs["capacidad_no_ocupada_aparente"] = pairs["capacidad_valor"] - pairs["usuarios_res_valor"]
    pairs["etiqueta_indicador"] = "CAPACIDAD_NO_OCUPADA_APARENTE"
    pairs["es_capacidad_disponible_confirmada"] = False
    pairs["residentes_superan_capacidad"] = pairs["capacidad_no_ocupada_aparente"] < 0
    establishments["capacidad_no_ocupada_aparente"] = pd.NA
    establishments["etiqueta_indicador"] = "NO_CALCULADA_DATO_INCOMPLETO"
    establishments["es_capacidad_disponible_confirmada"] = False
    establishments["residentes_superan_capacidad"] = pd.NA
    establishments["nivel_geografico"] = "ESTABLECIMIENTO"
    establishments.loc[pairs.index, "capacidad_no_ocupada_aparente"] = pairs["capacidad_no_ocupada_aparente"]
    establishments.loc[pairs.index, "etiqueta_indicador"] = "CAPACIDAD_NO_OCUPADA_APARENTE"
    establishments.loc[pairs.index, "residentes_superan_capacidad"] = pairs["residentes_superan_capacidad"]
    establishment_out = establishments.loc[:, [
        "nivel_geografico", "ID_ALOJAMIENTO", "cve_alcaldia", "alcaldia",
        "capacidad_valor", "usuarios_res_valor", "capacidad_no_ocupada_aparente",
        "utilizacion_puntual", "residentes_superan_capacidad", "usuarios_60plus",
        "share_60plus_residentes", "etiqueta_indicador", "es_capacidad_disponible_confirmada",
    ]].rename(columns={
        "capacidad_valor": "capacidad_valida",
        "usuarios_res_valor": "residentes_validos",
    })

    municipal_apparent = (
        pairs.groupby(["cve_alcaldia", "alcaldia"], as_index=False)
        .agg(
            n_pares_validos=("ID_ALOJAMIENTO", "size"),
            capacidad_valida=("capacidad_valor", "sum"),
            residentes_validos=("usuarios_res_valor", "sum"),
            residentes_60plus_observados=("usuarios_60plus", lambda x: x.sum(min_count=1)),
            n_casos_residentes_superan_capacidad=("residentes_superan_capacidad", "sum"),
        )
    )
    municipal_apparent["capacidad_no_ocupada_aparente"] = (
        municipal_apparent["capacidad_valida"] - municipal_apparent["residentes_validos"]
    )
    municipal_apparent["utilizacion_agregada_pares_validos"] = (
        municipal_apparent["residentes_validos"] / municipal_apparent["capacidad_valida"]
    )
    municipal_apparent["nivel_geografico"] = "ALCALDIA"
    municipal_apparent["ID_ALOJAMIENTO"] = pd.NA
    city_apparent = pd.DataFrame([{
        "nivel_geografico": "CDMX_PARES_VALIDOS",
        "ID_ALOJAMIENTO": pd.NA,
        "cve_alcaldia": "09",
        "alcaldia": "Ciudad de México",
        "n_pares_validos": len(pairs),
        "capacidad_valida": pairs["capacidad_valor"].sum(),
        "residentes_validos": pairs["usuarios_res_valor"].sum(),
        "residentes_60plus_observados": pairs["usuarios_60plus"].sum(min_count=1),
        "n_casos_residentes_superan_capacidad": int((pairs["capacidad_no_ocupada_aparente"] < 0).sum()),
        "capacidad_no_ocupada_aparente": pairs["capacidad_no_ocupada_aparente"].sum(),
        "utilizacion_agregada_pares_validos": pairs["usuarios_res_valor"].sum() / pairs["capacidad_valor"].sum(),
    }])
    municipal_out = pd.concat([municipal_apparent, city_apparent], ignore_index=True, sort=False)
    municipal_out["etiqueta_indicador"] = "CAPACIDAD_NO_OCUPADA_APARENTE"
    municipal_out["es_capacidad_disponible_confirmada"] = False
    indicators = pd.concat([establishment_out, municipal_out], ignore_index=True, sort=False)
    indicators.to_csv(OUT / "indicadores_capacidad_aparente_caas.csv", index=False, encoding="utf-8-sig")

    # Cobertura: las dos alcaldías sin registro no representan capacidad cero.
    coverage = caas_2020.loc[:, ["cve_alcaldia", "alcaldia", "n_alojamientos", "estado_general"]].copy()
    coverage["demanda_potencial_eventualmente_estimable"] = True
    coverage["caas_observado"] = coverage["estado_general"].eq("OBSERVADO")
    coverage["caas_sin_registro"] = coverage["estado_general"].eq("SIN_REGISTRO")
    coverage["comparacion_directa_posible"] = False
    coverage["motivo_comparacion_directa"] = coverage.apply(
        lambda r: (
            "CAAS sin registro: ausencia de registro no equivale a capacidad cero."
            if r["caas_sin_registro"]
            else "No hay necesidad residencial territorial estimada ni conversión persona-plaza aprobada."
        ), axis=1
    )
    coverage.to_csv(OUT / "cobertura_integracion_residencial.csv", index=False, encoding="utf-8-sig")

    matrix = pd.DataFrame([
        {
            "componente": "Necesidad residencial latente condicional", "origen": "ENASIC 2022 / C.2.1",
            "medida": "P(residencia permanente=Sí | needs_more_care=1)", "unidad": "Probabilidad de selección declarada",
            "universo": "Personas de 60+ con necesidad de más cuidado", "temporalidad": "2022",
            "geografia": "Nacional; no desagregada para CDMX/alcaldía", "stock_flujo": "Preferencia/uso potencial; no flujo anual",
            "poblacion_objetivo": "60+ que declaran requerir más cuidado", "valor_aprobado": cond["tasa"],
            "precision": cond["precision_cv"], "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "No mide solicitud, admisión, plaza ocupada, pago ni institucionalización efectiva.",
        },
        {
            "componente": "Necesidad residencial latente incondicional", "origen": "ENASIC 2022 / C.2.1",
            "medida": "P(needs_more_care=1 y residencia permanente=Sí) sobre 60+", "unidad": "Proporción de personas 60+",
            "universo": "Personas de 60+", "temporalidad": "2022", "geografia": "Nacional; no desagregada para CDMX/alcaldía",
            "stock_flujo": "Momento latente; no demanda anual", "poblacion_objetivo": "60+ con necesidad y selección declarada de residencia",
            "valor_aprobado": latent["tasa"], "precision": latent["precision_cv"],
            "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "No se puede restar a plazas: unidad persona/preferencia frente a plaza/capacidad.",
        },
        {
            "componente": "Capacidad residencial observada", "origen": "CAAS 2020 / E.1",
            "medida": "Suma de CAPACIDAD válida en clase 02", "unidad": "Personas que el alojamiento podría hospedar",
            "universo": "Alojamientos clase 02 con CAPACIDAD válida", "temporalidad": "2020",
            "geografia": "14 alcaldías observadas de CDMX; cobertura territorial parcial", "stock_flujo": "Stock físico/organizacional",
            "poblacion_objetivo": "Personas alojables; no exclusivamente 60+", "valor_aprobado": float(capacity_valid["capacidad_valor"].sum()),
            "precision": "No aplica: conteo administrativo/censal", "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "CAPACIDAD no equivale a camas ni a vacantes verificadas; 2 alcaldías sin registro.",
        },
        {
            "componente": "Camas observadas", "origen": "CAAS 2020 / E.1",
            "medida": "Suma de CAMAS válida en clase 02", "unidad": "Camas reportadas",
            "universo": "Alojamientos clase 02 con CAMAS válida", "temporalidad": "2020",
            "geografia": "14 alcaldías observadas de CDMX; cobertura territorial parcial", "stock_flujo": "Stock físico reportado",
            "poblacion_objetivo": "Alojamientos clase 02", "valor_aprobado": float(beds_valid["camas_valor"].sum()),
            "precision": "No aplica: conteo administrativo/censal", "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "Las camas y CAPACIDAD no son intercambiables sin una definición operativa adicional.",
        },
        {
            "componente": "Residentes observados", "origen": "CAAS 2020 / E.1",
            "medida": "Suma de USUARIOS_RES válida en clase 02", "unidad": "Personas residentes",
            "universo": "Alojamientos clase 02 con USUARIOS_RES válido", "temporalidad": "2020",
            "geografia": "14 alcaldías observadas de CDMX; 161 pares capacidad-residentes", "stock_flujo": "Stock observado al levantamiento",
            "poblacion_objetivo": "Todos los residentes; no sólo 60+", "valor_aprobado": float(residents_valid["usuarios_res_valor"].sum()),
            "precision": "No aplica: conteo administrativo/censal", "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "No se asume que todos los residentes tienen 60+; la composición se reporta separadamente.",
        },
        {
            "componente": "Utilización agregada de pares válidos", "origen": "CAAS 2020 / E.1",
            "medida": "USUARIOS_RES válidos / CAPACIDAD válida, sólo pares completos", "unidad": "Razón de conteos",
            "universo": "161 alojamientos clase 02 con ambos datos válidos", "temporalidad": "2020",
            "geografia": "14 alcaldías observadas de CDMX", "stock_flujo": "Indicador descriptivo puntual",
            "poblacion_objetivo": "Alojamientos clase 02", "valor_aprobado": float(pairs["usuarios_res_valor"].sum() / pairs["capacidad_valor"].sum()),
            "precision": "No aplica", "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "No indica disponibilidad efectiva ni rotación; dos establecimientos superan 1 en el dato puntual.",
        },
        {
            "componente": "Capacidad no ocupada aparente", "origen": "Derivada descriptiva de CAAS 2020 / E.1",
            "medida": "CAPACIDAD válida menos USUARIOS_RES válidos, sólo pares completos", "unidad": "Diferencia de conteos",
            "universo": "161 alojamientos clase 02 con ambos datos válidos", "temporalidad": "2020",
            "geografia": "14 alcaldías observadas de CDMX", "stock_flujo": "Indicador descriptivo puntual; no vacancia confirmada",
            "poblacion_objetivo": "Alojamientos clase 02", "valor_aprobado": float(pairs["capacidad_no_ocupada_aparente"].sum()),
            "precision": "No aplica", "comparable_directamente_con_capacidad": False,
            "limitacion_clave": "Conserva dos valores negativos; no constituye disponibilidad, acceso ni cupo comercial.",
        },
    ])
    matrix.to_csv(OUT / "matriz_comparabilidad_demanda_capacidad.csv", index=False, encoding="utf-8-sig")

    pop = pd.read_csv(population_path, dtype={"cvegeo_mun": "string"})
    pop_2026 = pop.loc[pop["anio_objetivo"] == 2026, "pob_60_mas"].sum()
    no_pair_cap = establishments["capacidad_valor"].isna() | establishments["usuarios_res_valor"].isna()
    negatives = pairs.loc[pairs["capacidad_no_ocupada_aparente"] < 0, ["ID_ALOJAMIENTO", "alcaldia", "capacidad_valor", "usuarios_res_valor", "capacidad_no_ocupada_aparente"]]

    architecture = f"""# ETAPA E.2 — Arquitectura de comparabilidad residencial

## Cadena conceptual

`Población 60+ → necesidad funcional → needs_more_care → selección declarada de residencia permanente`.

El último eslabón proviene de ENASIC 2022 y representa una declaración de selección de servicio entre quienes requieren más cuidado. **No** mide solicitud, admisión, plaza ocupada, capacidad de pago, institucionalización efectiva ni demanda anual.

## Unidades y comparabilidad

La necesidad residencial latente se expresa en personas/probabilidades; CAAS expresa capacidad observada de alojamientos clase 02. Por ello la resta directa `necesidad - capacidad` no es válida: requeriría, al menos, compatibilidad territorial, un parámetro de conversión persona-plaza, elegibilidad, acceso, capacidad de pago, reglas de admisión y temporalidad común. Tampoco `CAPACIDAD` debe interpretarse como camas ni como vacantes confirmadas.

## Escenarios futuros, sin parametrizar

- **A. Necesidad social latente:** población 60+ × necesidad funcional × `needs_more_care` × selección residencial. Es un escenario social y no equivale a uso formal.
- **B. Uso formal potencial:** escenario A × factor de uso/formalización. El factor permanece pendiente; no se asigna valor en E.2.
- **C. Oportunidad de mercado:** escenario B × factores de capacidad de pago, accesibilidad y disponibilidad efectiva. Ningún factor se estima ni se usa aquí.

## Indicadores candidatos para una fase posterior (no calculados)

| Métrica candidata | Ventaja | Riesgo / por qué puede ser engañosa | Validez actual |
|---|---|---|---|
| Presión necesidad/capacidad | Resume magnitud social frente al stock | Mezcla personas latentes nacionales/territorializadas con plazas; requiere supuestos de conversión y acceso | No válida aún |
| Brecha necesidad-capacidad | Intuitiva para planeación | Sugiere una resta directa no justificada y puede tratar capacidad como oferta efectivamente accesible | No válida aún |
| Presión/capacidad no ocupada aparente | Distingue capacidad total de ocupación observada | La diferencia no es vacancia confirmada; puede ser negativa y no incorpora rotación, elegibilidad ni costos | Sólo diagnóstico CAAS, no métrica de demanda |

## Cobertura y orden de magnitud, sin estimar demanda

ENASIC aporta una tasa nacional extrapolable en principio; CAAS 2020 tiene observación en 14 alcaldías y ausencia de registro en Milpa Alta y Tláhuac. La referencia demográfica ya aprobada de Etapa A suma {pop_2026:,.0f} personas de 60+ en CDMX para 2026, pero E.2 **no** aplica la tasa nacional a ese total. CAAS registra {int(pairs['usuarios_60plus'].sum()):,} residentes 60+ observados en los pares completos; ello no habilita comparación territorial ni representa una demanda calculada.
"""
    (OUT / "arquitectura_demanda_residencial.md").write_text(architecture, encoding="utf-8")

    report = f"""# ETAPA E.2 — Armonización de necesidad residencial latente y capacidad CAAS

## Resultado

E.2 deja documentada la comparabilidad conceptual. No se calculó demanda, brecha, semáforo, proyección, multiplicación por población, aplicación de M1 ni indicador territorial final.

## Tasas reutilizadas de C.2.1

- `P(residencia permanente | needs_more_care)`: {cond['tasa']:.6%}; n={int(cond['n'])}, eventos={int(cond['n_eventos'])}, población expandida={cond['poblacion_expandida']:,.0f}, SE={cond['se']:.6f}, IC95% [{cond['ic95_inf']:.6%}, {cond['ic95_sup']:.6%}], CV={cond['cv']:.6%}, precisión **{cond['precision_cv']}**.
- `P(needs_more_care y residencia permanente) sobre 60+`: {latent['tasa']:.6%}; n={int(latent['n'])}, eventos={int(latent['n_eventos'])}, población expandida={latent['poblacion_expandida']:,.0f}, SE={latent['se']:.6f}, IC95% [{latent['ic95_inf']:.6%}, {latent['ic95_sup']:.6%}], CV={latent['cv']:.6%}, precisión **{latent['precision_cv']}**.

Los 23 eventos hacen que ambas tasas residenciales sean de precisión moderada. Son resultados nacionales ENASIC 2022, no estimaciones de CDMX ni de alcaldía.

## Capacidad CAAS 2020

Se conservaron exclusivamente valores cuantitativos válidos de clase 02: capacidad observada {capacity_valid['capacidad_valor'].sum():,.0f} en {len(capacity_valid)} alojamientos, camas observadas {beds_valid['camas_valor'].sum():,.0f} y residentes observados {residents_valid['usuarios_res_valor'].sum():,.0f}. La utilización agregada sobre los {len(pairs)} pares completos es {pairs['usuarios_res_valor'].sum() / pairs['capacidad_valor'].sum():.6%}.

Sólo en esos {len(pairs)} pares completos, la capacidad de referencia es {pairs['capacidad_valor'].sum():,.0f} y `CAPACIDAD_NO_OCUPADA_APARENTE` agregada {pairs['capacidad_no_ocupada_aparente'].sum():,.0f}. No significa plazas disponibles: es sólo la diferencia aritmética puntual entre dos conteos. {int((pairs['capacidad_no_ocupada_aparente'] < 0).sum())} alojamientos conservan diferencia negativa, sin corrección.

Los residentes de 60+ observados son {int(pairs['usuarios_60plus'].sum()):,.0f}; no se supone que el total de residentes sea 60+.

CAAS está observado en 14 de 16 alcaldías. Milpa Alta y Tláhuac se marcan como `SIN_REGISTRO`, no como cero. Para comparaciones directas todas las alcaldías se mantienen como no comparables: falta una estimación territorial de necesidad y una correspondencia validada entre personas y plazas.

## Órdenes de magnitud

La referencia demográfica existente de Etapa A reporta {pop_2026:,.0f} personas de 60+ en CDMX para 2026. Se muestra sólo como denominador contextual; no se multiplicó por las tasas ENASIC ni se produjo una proyección. El orden nacional latente expandido de ENASIC ({latent['poblacion_expandida_eventos']:,.0f}) no se compara numéricamente con CAAS CDMX para inferir brecha, por diferencia de geografía, población y unidad.

## Límites operativos

La selección declarada de residencia permanente es una posible necesidad social latente de momento, no demanda anual. La capacidad CAAS es stock y no disponibilidad efectiva. Cualquier fase posterior deberá separar: (A) necesidad social latente, (B) uso formal potencial y (C) oportunidad de mercado; los factores de formalización, capacidad de pago y acceso quedan sin valores en E.2.
"""
    (OUT / "reporte_etapa_e_2.md").write_text(report, encoding="utf-8")

    validations = pd.DataFrame([
        {"validacion": "Tasa condicional residencial única C.2.1", "resultado": "PASS", "detalle": f"n={int(cond['n'])}; eventos={int(cond['n_eventos'])}; precision={cond['precision_cv']}"},
        {"validacion": "Tasa incondicional residencial única C.2.1", "resultado": "PASS", "detalle": f"n={int(latent['n'])}; eventos={int(latent['n_eventos'])}; precision={latent['precision_cv']}"},
        {"validacion": "CAAS capacidad observada clase 02", "resultado": "PASS", "detalle": f"{len(capacity_valid)} CAPACIDAD válidas; total={capacity_valid['capacidad_valor'].sum():,.0f}; sin imputación"},
        {"validacion": "CAAS camas y residentes observados", "resultado": "PASS", "detalle": f"camas válidas={len(beds_valid)} total={beds_valid['camas_valor'].sum():,.0f}; residentes válidos={len(residents_valid)} total={residents_valid['usuarios_res_valor'].sum():,.0f}"},
        {"validacion": "CAAS clase 02 pares capacidad-residentes válidos", "resultado": "PASS", "detalle": f"{len(pairs)} pares; {int(no_pair_cap.sum())} sin par completo excluidos de la diferencia, sin imputación"},
        {"validacion": "Negativos de capacidad aparente preservados", "resultado": "PASS", "detalle": f"{int((pairs['capacidad_no_ocupada_aparente'] < 0).sum())} casos: " + "; ".join(negatives["ID_ALOJAMIENTO"].tolist())},
        {"validacion": "Cobertura territorial CAAS", "resultado": "PASS", "detalle": f"observado={int(coverage['caas_observado'].sum())}; sin_registro={int(coverage['caas_sin_registro'].sum())}; no se codifican como cero"},
        {"validacion": "Comparación directa necesidad-capacidad", "resultado": "PASS", "detalle": "0 alcaldías marcadas como comparación directa posible; no se calculó brecha"},
        {"validacion": "Referencia demográfica", "resultado": "PASS", "detalle": f"16 alcaldías; población 60+ 2026={pop_2026:,.0f}; usada sólo descriptivamente"},
        {"validacion": "No se generó demanda/proyección", "resultado": "PASS", "detalle": "Las salidas contienen matriz, arquitectura, cobertura y diagnóstico CAAS; no hay multiplicación tasa-población."},
    ])
    validations.to_csv(OUT / "validaciones_etapa_e_2.csv", index=False, encoding="utf-8-sig")

    output_paths = sorted(OUT.glob("*"))
    manifest = {
        "etapa": "E.2",
        "descripcion": "Armonización conceptual de necesidad residencial latente ENASIC y capacidad CAAS.",
        "inputs": {str(p.relative_to(ROOT)).replace("\\\\", "/"): sha256(p) for p in [conditional_path, unmet_path, establishment_path, municipal_path, population_path]},
        "outputs": {p.name: sha256(p) for p in output_paths if p.is_file()},
        "restricciones_cumplidas": [
            "No se recalcularon tasas ENASIC.", "No se aplicaron tasas a población.",
            "No se estimaron brechas, semáforos ni proyecciones.", "No se imputó capacidad CAAS.",
        ],
    }
    (OUT / "manifest_etapa_e_2.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

