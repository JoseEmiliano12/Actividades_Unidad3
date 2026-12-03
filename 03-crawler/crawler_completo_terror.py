#!/usr/bin/env python3
"""Crawler de Terror: API para validar; HTML para datos y enlaces reales.

Genera un CSV de películas y otro CSV con enlaces encontrados en el HTML.
Si TMDB cambia su HTML, usa los datos oficiales de la API y lo indica en el reporte.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler_tmdb import CAMPOS, ClienteTMDB, ficha_valida, id_terror, leer_token

WEB = "https://www.themoviedb.org"
AGENTE = "ProyectoUniversitarioCrawlerTerror/1.0"
RUTA_PELICULA = re.compile(r"^/movie/(\d+)(?:[-/]|$)")
RUTA_GENERO = re.compile(r"^/genre/(\d+)(?:[-/]|$)")


def url_interna(href: str, origen: str) -> str | None:
    url = urljoin(origen, href)
    partes = urlparse(url)
    if partes.scheme != "https" or partes.netloc != "www.themoviedb.org":
        return None
    return url


def enlaces(sopa: BeautifulSoup, origen: str, patron: re.Pattern) -> list[str]:
    encontrados: list[str] = []
    vistos: set[str] = set()
    for nodo in sopa.select("a[href]"):
        url = url_interna(nodo["href"], origen)
        if url and patron.match(urlparse(url).path) and url not in vistos:
            vistos.add(url)
            encontrados.append(url)
    return encontrados


def url_html_recomendaciones(sopa: BeautifulSoup, origen: str) -> str | None:
    """Lee del HTML la URL del fragmento que TMDB carga al mostrar recomendaciones."""
    origen_id = RUTA_PELICULA.match(urlparse(origen).path)
    if not origen_id:
        return None
    for script in sopa.select("section.recommendations script"):
        codigo = script.string or script.get_text()
        for ruta in re.findall(r"decodeURI\(['\"]([^'\"]+/remote/recommendations)['\"]\)",
                               codigo):
            url = url_interna(ruta, origen)
            if not url:
                continue
            destino = RUTA_PELICULA.match(urlparse(url).path)
            if destino and destino.group(1) == origen_id.group(1):
                return url
    return None


def recomendaciones_html(sopa: BeautifulSoup, origen: str,
                         web: "ClienteWeb") -> tuple[list[str], str | None]:
    """Obtiene enlaces de películas del fragmento HTML oficial de TMDB."""
    url_fragmento = url_html_recomendaciones(sopa, origen)
    if not url_fragmento:
        return [], None
    fragmento, url_final = web.html(url_fragmento)
    origen_id = int(RUTA_PELICULA.match(urlparse(origen).path).group(1))
    urls = [
        url for url in enlaces(fragmento, url_final, RUTA_PELICULA)
        if int(RUTA_PELICULA.match(urlparse(url).path).group(1)) != origen_id
    ]
    return urls, url_final


def datos_html(sopa: BeautifulSoup) -> dict[str, str] | None:
    titulo_nodo = sopa.select_one("section.header h2 a, div.title h2 a")
    sinopsis_nodo = sopa.select_one("div.overview p")
    genero_nodos = sopa.select("span.genres a[href]")
    if not titulo_nodo or not sinopsis_nodo or not genero_nodos:
        return None
    titulo = titulo_nodo.get_text(" ", strip=True)
    sinopsis = sinopsis_nodo.get_text(" ", strip=True)
    generos = [n.get_text(" ", strip=True) for n in genero_nodos]
    generos = [g for g in generos if g]
    if not titulo or not sinopsis or not generos:
        return None
    return {
        "Título": titulo,
        "Reseña": sinopsis,
        "Resumen": sinopsis,
        "Género": " | ".join(generos),
    }


class ClienteWeb:
    def __init__(self, pausa: float) -> None:
        self.pausa = pausa
        self.ultima = 0.0
        respuesta = requests.get(
            WEB + "/robots.txt", headers={"User-Agent": AGENTE}, timeout=20
        )
        respuesta.raise_for_status()
        self.robots = RobotFileParser()
        self.robots.parse(respuesta.text.splitlines())
        self.sesion = requests.Session()
        self.sesion.headers.update({"User-Agent": AGENTE, "Accept": "text/html"})
        reintentos = Retry(
            total=3, backoff_factor=1,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",), respect_retry_after_header=True,
        )
        self.sesion.mount("https://", HTTPAdapter(max_retries=reintentos))

    def html(self, url: str) -> tuple[BeautifulSoup, str]:
        actual = url
        for _ in range(6):
            if url_interna(actual, WEB) != actual:
                raise ValueError(f"URL fuera de TMDB: {actual}")
            if not self.robots.can_fetch(AGENTE, actual):
                raise PermissionError(f"robots.txt no permite visitar {actual}")
            espera = self.pausa - (time.monotonic() - self.ultima)
            if espera > 0:
                time.sleep(espera)
            self.ultima = time.monotonic()
            respuesta = self.sesion.get(actual, timeout=20, allow_redirects=False)
            if respuesta.status_code in (301, 302, 303, 307, 308):
                destino = url_interna(respuesta.headers.get("Location", ""), actual)
                if not destino:
                    raise ValueError(f"Redirección fuera de TMDB desde {actual}")
                actual = destino
                continue
            respuesta.raise_for_status()
            if "text/html" not in respuesta.headers.get("Content-Type", ""):
                raise ValueError(f"Respuesta no HTML: {actual}")
            if len(respuesta.content) > 3_000_000:
                raise ValueError(f"HTML demasiado grande: {actual}")
            return BeautifulSoup(respuesta.content, "html.parser"), actual
        raise ValueError(f"Demasiadas redirecciones: {url}")


def semillas_api(cliente: ClienteTMDB, terror_id: int, idioma: str):
    for pagina in range(1, 501):
        datos = cliente.obtener("/discover/movie", {
            "with_genres": str(terror_id), "page": pagina,
            "language": idioma, "sort_by": "popularity.desc",
            "include_adult": "false",
        })
        for item in datos.get("results") or []:
            movie_id = item.get("id")
            if isinstance(movie_id, int) and movie_id > 0:
                yield movie_id
        if pagina >= min(int(datos.get("total_pages", 0)), 500):
            break


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Recopila películas de Terror y enlaces HTML de TMDB."
    )
    parser.add_argument("--limite", type=int, default=750)
    parser.add_argument("--idioma", default="es-MX")
    parser.add_argument("--pausa-html", type=float, default=1.0)
    parser.add_argument("--paginas-genero", type=int, default=5)
    parser.add_argument("--salida", type=Path,
                        default=Path(__file__).resolve().parent / "peliculas_terror_completo.csv")
    args = parser.parse_args()
    if not 1 <= args.limite <= 1000:
        parser.error("--limite debe estar entre 1 y 1000")
    if args.pausa_html < 1:
        parser.error("--pausa-html debe ser al menos 1 segundo")
    if not 1 <= args.paginas_genero <= 500:
        parser.error("--paginas-genero debe estar entre 1 y 500")
    token = leer_token()
    if not token:
        print("Falta TMDB_TOKEN en el entorno o en .env.", file=sys.stderr)
        return 2

    api = ClienteTMDB(token, 0.5)
    terror_id = id_terror(api)
    web = ClienteWeb(args.pausa_html)
    semillas = iter(semillas_api(api, terror_id, args.idioma))
    pendientes: deque[tuple[int, str, str]] = deque()
    en_cola: set[int] = set()
    vistos: set[int] = set()
    generos_visitados: set[str] = set()
    ids_similares: set[int] = set()
    cifras = {
        "peliculas": 0, "html_fichas": 0, "filas_desde_html": 0,
        "filas_desde_api": 0, "enlaces_similares_html": 0,
        "html_recomendaciones_revisados": 0,
        "similares_seguidos_html": 0,
        "enlaces_genero_html": 0, "paginas_genero_html": 0,
        "errores_html": 0,
    }

    def agregar_pendiente(url: str, tipo: str) -> None:
        encontrado = RUTA_PELICULA.match(urlparse(url).path)
        if encontrado:
            movie_id = int(encontrado.group(1))
            if movie_id not in vistos and movie_id not in en_cola:
                pendientes.append((movie_id, url, tipo))
                en_cola.add(movie_id)

    base = args.salida.parent
    base.mkdir(parents=True, exist_ok=True)
    temporal = args.salida.with_name(args.salida.name + ".tmp")
    enlaces_salida = base / "enlaces_html_terror.csv"
    enlaces_temporal = enlaces_salida.with_name(enlaces_salida.name + ".tmp")
    fuentes_salida = base / "fuentes_peliculas_terror.csv"
    fuentes_temporal = fuentes_salida.with_name(fuentes_salida.name + ".tmp")
    reporte_salida = base / "reporte_crawler_terror.json"
    usar_pendiente = False

    with temporal.open("w", newline="", encoding="utf-8-sig") as archivo, \
         enlaces_temporal.open("w", newline="", encoding="utf-8-sig") as archivo_enlaces, \
         fuentes_temporal.open("w", newline="", encoding="utf-8-sig") as archivo_fuentes:
        escritor = csv.DictWriter(archivo, fieldnames=CAMPOS)
        escritor.writeheader()
        escritor_enlaces = csv.DictWriter(
            archivo_enlaces, fieldnames=("Origen", "Destino", "Tipo")
        )
        escritor_enlaces.writeheader()
        escritor_fuentes = csv.DictWriter(
            archivo_fuentes, fieldnames=("ID_TMDB", "URL_ficha", "Fuente_datos")
        )
        escritor_fuentes.writeheader()

        while cifras["peliculas"] < args.limite:
            # Alterna semillas de género y enlaces similares para seguir ambos.
            if usar_pendiente and pendientes:
                movie_id, url_sugerida, tipo_origen = pendientes.popleft()
                en_cola.discard(movie_id)
            else:
                try:
                    movie_id = next(semillas)
                    url_sugerida = f"{WEB}/movie/{movie_id}"
                    tipo_origen = "api"
                except StopIteration:
                    if not pendientes:
                        break
                    movie_id, url_sugerida, tipo_origen = pendientes.popleft()
                    en_cola.discard(movie_id)
            usar_pendiente = not usar_pendiente
            if movie_id in vistos:
                continue
            vistos.add(movie_id)

            fila_api = ficha_valida(api, movie_id, terror_id, args.idioma)
            if fila_api is None:
                continue  # Un similar no siempre pertenece a Terror.
            try:
                sopa, url_final = web.html(url_sugerida)
            except PermissionError:
                raise
            except (requests.RequestException, ValueError) as error:
                cifras["errores_html"] += 1
                if isinstance(error, requests.HTTPError) and error.response is not None \
                   and error.response.status_code in (401, 403, 429):
                    raise RuntimeError(f"TMDB rechazó el acceso HTML: {error}") from error
                if cifras["errores_html"] >= 10 and cifras["html_fichas"] == 0:
                    raise RuntimeError("No se pudo leer ninguna ficha HTML; se detuvo el crawl.") from error
                sopa = None
                url_final = url_sugerida

            if sopa is not None:
                encontrado = RUTA_PELICULA.match(urlparse(url_final).path)
                if not encontrado or int(encontrado.group(1)) != movie_id:
                    cifras["errores_html"] += 1
                    sopa = None
            fuente = "API"
            if sopa is not None:
                cifras["html_fichas"] += 1
                if movie_id in ids_similares:
                    cifras["similares_seguidos_html"] += 1
                fila_html = datos_html(sopa)
                for url_genero in enlaces(sopa, url_final, RUTA_GENERO):
                    escritor_enlaces.writerow({"Origen": url_final, "Destino": url_genero,
                                              "Tipo": "genero"})
                    cifras["enlaces_genero_html"] += 1
                    id_genero = int(RUTA_GENERO.match(urlparse(url_genero).path).group(1))
                    if id_genero != terror_id or url_genero in generos_visitados:
                        continue
                    pagina_genero = url_genero
                    for _ in range(args.paginas_genero):
                        if pagina_genero in generos_visitados:
                            break
                        generos_visitados.add(pagina_genero)
                        try:
                            sopa_genero, url_genero_final = web.html(pagina_genero)
                        except (requests.RequestException, ValueError):
                            cifras["errores_html"] += 1
                            break
                        cifras["paginas_genero_html"] += 1
                        for url_pelicula in enlaces(sopa_genero, url_genero_final,
                                                    RUTA_PELICULA):
                            escritor_enlaces.writerow({"Origen": url_genero_final,
                                                      "Destino": url_pelicula,
                                                      "Tipo": "pelicula_desde_genero"})
                            agregar_pendiente(url_pelicula, "genero")
                        proximas = [
                            url_interna(n["href"], url_genero_final)
                            for n in sopa_genero.select('a[rel~="next"][href]')
                        ]
                        proximas = [u for u in proximas if u and u not in generos_visitados]
                        if not proximas:
                            break
                        pagina_genero = proximas[0]
                        escritor_enlaces.writerow({"Origen": url_genero_final,
                                                  "Destino": pagina_genero,
                                                  "Tipo": "siguiente_genero"})

                try:
                    urls_similares, url_fragmento = recomendaciones_html(
                        sopa, url_final, web
                    )
                except PermissionError:
                    raise
                except (requests.RequestException, ValueError):
                    cifras["errores_html"] += 1
                    urls_similares, url_fragmento = [], None
                if url_fragmento:
                    cifras["html_recomendaciones_revisados"] += 1
                    escritor_enlaces.writerow({"Origen": url_final,
                                              "Destino": url_fragmento,
                                              "Tipo": "html_recomendaciones"})
                for url_similar in urls_similares:
                    if int(RUTA_PELICULA.match(urlparse(url_similar).path).group(1)) == movie_id:
                        continue
                    escritor_enlaces.writerow({"Origen": url_fragmento, "Destino": url_similar,
                                              "Tipo": "similar_html"})
                    cifras["enlaces_similares_html"] += 1
                    ids_similares.add(int(RUTA_PELICULA.match(urlparse(url_similar).path).group(1)))
                    agregar_pendiente(url_similar, "similar")
                if fila_html is not None:
                    fila = fila_html
                    fuente = "HTML"
                    cifras["filas_desde_html"] += 1
                else:
                    fila = fila_api
                    cifras["filas_desde_api"] += 1
            else:
                fila = fila_api
                cifras["filas_desde_api"] += 1

            escritor.writerow(fila)
            escritor_fuentes.writerow({
                "ID_TMDB": movie_id,
                "URL_ficha": url_final if sopa is not None else f"https://api.themoviedb.org/3/movie/{movie_id}",
                "Fuente_datos": fuente,
            })
            cifras["peliculas"] += 1
            if cifras["peliculas"] % 25 == 0:
                print(f"Películas de Terror: {cifras['peliculas']}/{args.limite}", flush=True)

    temporal.replace(args.salida)
    enlaces_temporal.replace(enlaces_salida)
    fuentes_temporal.replace(fuentes_salida)
    cifras["cumple_html"] = bool(
        cifras["filas_desde_html"] == cifras["peliculas"]
        and cifras["similares_seguidos_html"] and cifras["paginas_genero_html"]
    )
    reporte_salida.write_text(json.dumps(cifras, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
    print(f"CSV: {args.salida}")
    print(f"Enlaces: {enlaces_salida}")
    print(f"Procedencia: {fuentes_salida}")
    print(f"Reporte: {reporte_salida}")
    if cifras["peliculas"] < min(args.limite, 500) or not cifras["cumple_html"]:
        print("Aviso: revisa el reporte; algún requisito HTML o de volumen no se cumplió.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (PermissionError, requests.RequestException, RuntimeError, ValueError) as error:
        print(f"Crawler detenido: {error}", file=sys.stderr)
        print("Los archivos .tmp conservan el progreso parcial, si existe.",
              file=sys.stderr)
        raise SystemExit(2)
