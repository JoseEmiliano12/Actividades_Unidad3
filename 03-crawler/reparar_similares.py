#!/usr/bin/env python3
"""Sigue el HTML de recomendaciones de TMDB sin rehacer el CSV principal."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

from crawler_completo_terror import (
    ClienteWeb, RUTA_GENERO, RUTA_PELICULA, datos_html,
    recomendaciones_html,
)


def leer_csv(ruta: Path) -> list[dict[str, str]]:
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))


def escribir_csv(ruta: Path, columnas: tuple[str, ...], filas: list[dict]) -> None:
    temporal = ruta.with_name(ruta.name + ".tmp")
    with temporal.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas)
        escritor.writeheader()
        escritor.writerows(filas)
    temporal.replace(ruta)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Encuentra y sigue títulos similares sin rehacer las 750 fichas."
    )
    parser.add_argument("--max-fichas", type=int, default=750)
    parser.add_argument("--objetivo", type=int, default=10,
                        help="Número de enlaces similares de Terror a verificar")
    parser.add_argument("--pausa-html", type=float, default=1.0)
    args = parser.parse_args()
    if args.max_fichas < 1 or args.objetivo < 1 or args.pausa_html < 1:
        parser.error("Los valores deben ser positivos y la pausa de al menos 1 segundo")
    base = Path(__file__).resolve().parent
    fuentes = leer_csv(base / "fuentes_peliculas_terror.csv")
    enlaces_ruta = base / "enlaces_html_terror.csv"
    enlaces_previos = leer_csv(enlaces_ruta)
    reporte_ruta = base / "reporte_crawler_terror.json"
    reporte = json.loads(reporte_ruta.read_text(encoding="utf-8"))
    if not fuentes:
        raise ValueError("No hay fichas de origen para analizar.")

    web = ClienteWeb(args.pausa_html)
    ya_registrados = {
        (x["Origen"], x["Destino"], x["Tipo"])
        for x in enlaces_previos
    }
    nuevos = []
    similares = []
    destinos_vistos: set[int] = set()
    fichas_revisadas = 0
    candidatos_html = 0
    fragmentos_revisados = 0
    terror_id: int | None = None

    for fuente in fuentes[:args.max_fichas]:
        origen = fuente["URL_ficha"]
        encontrado = RUTA_PELICULA.match(urlparse(origen).path)
        if not encontrado or fuente["Fuente_datos"] != "HTML":
            continue
        movie_id = int(encontrado.group(1))
        sopa, origen_final = web.html(origen)
        fichas_revisadas += 1
        if terror_id is None:
            for genero in sopa.select("span.genres a[href]"):
                if genero.get_text(" ", strip=True).casefold() in ("terror", "horror"):
                    encontrado_genero = RUTA_GENERO.match(urlparse(genero["href"]).path)
                    if encontrado_genero:
                        terror_id = int(encontrado_genero.group(1))
                        break
        if terror_id is None:
            raise ValueError("No se encontró el enlace del género Terror en el HTML.")
        urls, url_fragmento = recomendaciones_html(sopa, origen_final, web)
        if not url_fragmento:
            continue
        fragmentos_revisados += 1
        candidatos_html += len(urls)
        llave_fragmento = (origen_final, url_fragmento, "html_recomendaciones")
        if llave_fragmento not in ya_registrados:
            nuevos.append({"Origen": origen_final, "Destino": url_fragmento,
                           "Tipo": "html_recomendaciones"})
            ya_registrados.add(llave_fragmento)
        for destino in urls:
            encontrado_destino = RUTA_PELICULA.match(urlparse(destino).path)
            similar_id = int(encontrado_destino.group(1))
            if similar_id == movie_id or similar_id in destinos_vistos:
                continue
            sopa_destino, destino_final = web.html(destino)
            encontrado_final = RUTA_PELICULA.match(urlparse(destino_final).path)
            if not encontrado_final or int(encontrado_final.group(1)) != similar_id:
                continue
            ficha_html = datos_html(sopa_destino)
            if ficha_html is None:
                continue
            ids_genero = {
                int(coincidencia.group(1))
                for genero in sopa_destino.select("span.genres a[href]")
                if (coincidencia := RUTA_GENERO.match(urlparse(genero["href"]).path))
            }
            if terror_id not in ids_genero:
                continue
            destinos_vistos.add(similar_id)
            llave = (url_fragmento, destino_final, "similar_html")
            if llave not in ya_registrados:
                nuevos.append({"Origen": url_fragmento, "Destino": destino_final,
                               "Tipo": "similar_html"})
                ya_registrados.add(llave)
            similares.append({
                "ID_origen": movie_id,
                "URL_origen": origen_final,
                "URL_html_recomendaciones": url_fragmento,
                "ID_similar": similar_id,
                "URL_similar": destino_final,
                "Título_similar": ficha_html["Título"],
                "Reseña": ficha_html["Reseña"],
                "Resumen": ficha_html["Resumen"],
                "Género": ficha_html["Género"],
            })
            if len(similares) >= args.objetivo:
                break
        if len(similares) >= args.objetivo:
            break
        if fichas_revisadas % 10 == 0:
            print(f"Fichas revisadas: {fichas_revisadas}; similares de Terror: {len(similares)}",
                  flush=True)

    escribir_csv(enlaces_ruta, ("Origen", "Destino", "Tipo"),
                enlaces_previos + nuevos)
    escribir_csv(base / "similares_terror.csv",
                ("ID_origen", "URL_origen", "URL_html_recomendaciones",
                 "ID_similar", "URL_similar",
                 "Título_similar", "Reseña", "Resumen", "Género"), similares)
    reporte["fichas_revisadas_para_similares"] = fichas_revisadas
    reporte.pop("candidatos_pelicula_en_html", None)
    reporte.pop("similares_confirmados_api_en_html", None)
    reporte["html_recomendaciones_revisados"] = fragmentos_revisados
    reporte["candidatos_en_html_recomendaciones"] = candidatos_html
    reporte["enlaces_similares_html"] = sum(
        x["Tipo"] == "similar_html" for x in enlaces_previos + nuevos
    )
    reporte["similares_seguidos_html"] = len(similares)
    reporte["cumple_html"] = bool(
        reporte.get("peliculas", 0) >= 500
        and reporte.get("filas_desde_html") == reporte.get("peliculas")
        and reporte.get("paginas_genero_html", 0) > 0
        and len(similares) > 0
    )
    reporte_ruta.write_text(json.dumps(reporte, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    print(f"Fichas revisadas: {fichas_revisadas}")
    print(f"HTML de recomendaciones revisados: {fragmentos_revisados}")
    print(f"Enlaces de película en recomendaciones: {candidatos_html}")
    print(f"Similares de Terror seguidos y verificados: {len(similares)}")
    print(f"cumple_html: {reporte['cumple_html']}")
    return 0 if reporte["cumple_html"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, PermissionError, requests.RequestException) as error:
        print(f"Revisión detenida: {error}", file=sys.stderr)
        raise SystemExit(2)
