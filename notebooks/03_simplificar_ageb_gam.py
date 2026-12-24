import json
import tempfile
from pathlib import Path


TOLERANCIA_GRADOS = 0.00008


def repo_root() -> Path:
    actual = Path.cwd().resolve()
    if (actual / "Data").exists():
        return actual
    if (actual.parent / "Data").exists():
        return actual.parent
    raise FileNotFoundError("No encontre la carpeta Data desde la ubicacion actual.")


def distancia_cuadrada(punto_a, punto_b):
    return (punto_a[0] - punto_b[0]) ** 2 + (punto_a[1] - punto_b[1]) ** 2


def distancia_segmento_cuadrada(punto, inicio, fin):
    segmento_x = fin[0] - inicio[0]
    segmento_y = fin[1] - inicio[1]
    longitud_cuadrada = segmento_x * segmento_x + segmento_y * segmento_y

    if longitud_cuadrada == 0:
        return distancia_cuadrada(punto, inicio)

    proyeccion = (
        (punto[0] - inicio[0]) * segmento_x
        + (punto[1] - inicio[1]) * segmento_y
    ) / longitud_cuadrada
    proyeccion = max(0.0, min(1.0, proyeccion))
    punto_cercano = (
        inicio[0] + proyeccion * segmento_x,
        inicio[1] + proyeccion * segmento_y,
    )
    return distancia_cuadrada(punto, punto_cercano)


def simplificar_linea_abierta(puntos, tolerancia):
    if len(puntos) <= 2:
        return puntos

    tolerancia_cuadrada = tolerancia * tolerancia
    conservar = {0, len(puntos) - 1}
    pendientes = [(0, len(puntos) - 1)]

    while pendientes:
        indice_inicio, indice_fin = pendientes.pop()
        indice_mas_lejano = None
        distancia_mas_lejana = tolerancia_cuadrada

        for indice in range(indice_inicio + 1, indice_fin):
            distancia = distancia_segmento_cuadrada(
                puntos[indice],
                puntos[indice_inicio],
                puntos[indice_fin],
            )
            if distancia > distancia_mas_lejana:
                distancia_mas_lejana = distancia
                indice_mas_lejano = indice

        if indice_mas_lejano is not None:
            conservar.add(indice_mas_lejano)
            pendientes.append((indice_inicio, indice_mas_lejano))
            pendientes.append((indice_mas_lejano, indice_fin))

    return [punto for indice, punto in enumerate(puntos) if indice in conservar]


def simplificar_anillo_cerrado(anillo, tolerancia):
    puntos = []
    for punto in anillo:
        punto = tuple(punto)
        if not puntos or punto != puntos[-1]:
            puntos.append(punto)

    if len(puntos) > 1 and puntos[0] == puntos[-1]:
        puntos.pop()

    if tolerancia <= 0 or len(puntos) <= 3:
        return [list(punto) for punto in puntos + puntos[:1]]

    indice_ancla = min(range(len(puntos)), key=lambda indice: puntos[indice])
    indice_opuesto = max(
        range(len(puntos)),
        key=lambda indice: distancia_cuadrada(puntos[indice], puntos[indice_ancla]),
    )

    if indice_ancla > indice_opuesto:
        indice_ancla, indice_opuesto = indice_opuesto, indice_ancla

    primera_mitad = puntos[indice_ancla : indice_opuesto + 1]
    segunda_mitad = puntos[indice_opuesto:] + puntos[: indice_ancla + 1]
    simplificado = (
        simplificar_linea_abierta(primera_mitad, tolerancia)[:-1]
        + simplificar_linea_abierta(segunda_mitad, tolerancia)[:-1]
    )

    if len(simplificado) < 3:
        simplificado = puntos

    return [list(punto) for punto in simplificado + simplificado[:1]]


def simplificar_geometria(geometria, tolerancia):
    if geometria["type"] == "Polygon":
        return {
            "type": "Polygon",
            "coordinates": [
                simplificar_anillo_cerrado(anillo, tolerancia)
                for anillo in geometria["coordinates"]
            ],
        }

    if geometria["type"] == "MultiPolygon":
        return {
            "type": "MultiPolygon",
            "coordinates": [
                [
                    simplificar_anillo_cerrado(anillo, tolerancia)
                    for anillo in poligono
                ]
                for poligono in geometria["coordinates"]
            ],
        }

    return geometria


def contar_puntos(geometria):
    if geometria["type"] == "Polygon":
        return sum(len(anillo) for anillo in geometria["coordinates"])
    if geometria["type"] == "MultiPolygon":
        return sum(
            len(anillo)
            for poligono in geometria["coordinates"]
            for anillo in poligono
        )
    return 0


def area_anillo(anillo):
    return abs(
        sum(
            anillo[indice][0] * anillo[indice + 1][1]
            - anillo[indice + 1][0] * anillo[indice][1]
            for indice in range(len(anillo) - 1)
        )
    ) / 2


def area_geometria(geometria):
    if geometria["type"] == "Polygon":
        return sum(area_anillo(anillo) for anillo in geometria["coordinates"])
    if geometria["type"] == "MultiPolygon":
        return sum(
            area_anillo(anillo)
            for poligono in geometria["coordinates"]
            for anillo in poligono
        )
    return 0


def guardar_json_atomico(ruta, datos):
    contenido = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        delete=False,
        dir=ruta.parent,
        suffix=".tmp",
    ) as archivo_temporal:
        archivo_temporal.write(contenido)
        ruta_temporal = Path(archivo_temporal.name)

    ruta_temporal.replace(ruta)


def main():
    raiz = repo_root()
    ruta_ageb = raiz / "Data" / "processed" / "geoestadistico" / "cdmx_ageb.json"

    datos = json.loads(ruta_ageb.read_text(encoding="utf-8"))
    zonas_ageb = datos["zones"]

    puntos_antes = sum(contar_puntos(zona["geometry"]) for zona in zonas_ageb)
    area_antes = sum(area_geometria(zona["geometry"]) for zona in zonas_ageb)

    resumen_alcaldias = {}
    for zona in zonas_ageb:
        alcaldia = zona.get("parent_name", "Sin alcaldia")
        resumen = resumen_alcaldias.setdefault(
            alcaldia,
            {
                "ageb": 0,
                "puntos_antes": 0,
                "puntos_despues": 0,
                "area_antes": 0,
                "area_despues": 0,
            },
        )
        resumen["ageb"] += 1
        resumen["puntos_antes"] += contar_puntos(zona["geometry"])
        resumen["area_antes"] += area_geometria(zona["geometry"])

        zona["geometry"] = simplificar_geometria(
            zona["geometry"],
            TOLERANCIA_GRADOS,
        )

        resumen["puntos_despues"] += contar_puntos(zona["geometry"])
        resumen["area_despues"] += area_geometria(zona["geometry"])

    puntos_despues = sum(contar_puntos(zona["geometry"]) for zona in zonas_ageb)
    area_despues = sum(area_geometria(zona["geometry"]) for zona in zonas_ageb)

    guardar_json_atomico(ruta_ageb, datos)

    reduccion = 1 - puntos_despues / puntos_antes
    cambio_area = area_despues / area_antes - 1

    print(f"AGEB total: {len(zonas_ageb)}")
    print(f"Puntos antes: {puntos_antes}")
    print(f"Puntos despues: {puntos_despues}")
    print(f"Reduccion: {reduccion:.2%}")
    print(f"Cambio de area agregado: {cambio_area:.4%}")
    print()
    print("Resumen por alcaldia:")
    for alcaldia, resumen in sorted(resumen_alcaldias.items()):
        reduccion_alcaldia = 1 - resumen["puntos_despues"] / resumen["puntos_antes"]
        cambio_area_alcaldia = resumen["area_despues"] / resumen["area_antes"] - 1
        print(
            f"- {alcaldia}: "
            f"{resumen['ageb']} AGEB, "
            f"{resumen['puntos_antes']} -> {resumen['puntos_despues']} puntos, "
            f"reduccion {reduccion_alcaldia:.2%}, "
            f"area {cambio_area_alcaldia:.4%}"
        )
    print(ruta_ageb)


if __name__ == "__main__":
    main()
