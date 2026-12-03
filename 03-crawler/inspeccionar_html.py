#!/usr/bin/env python3
"""Demuestra HTTP -> HTML -> enlaces de género/película -> datos de una ficha.

Se detiene si robots.txt prohíbe la URL. Los selectores CSS de TMDB pueden cambiar.
"""

import argparse
import re
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

BASE = "https://www.themoviedb.org"
AGENTE = "ProyectoUniversitarioCrawlerTerror/1.0"


def enlaces_tmdb(sopa, url_actual, patron):
    """Devuelve únicamente enlaces internos que coinciden con una ruta TMDB."""
    encontrados = []
    vistos = set()
    for nodo in sopa.select("a[href]"):
        url = urljoin(url_actual, nodo["href"])
        partes = urlparse(url)
        if partes.scheme != "https" or partes.netloc != "www.themoviedb.org":
            continue
        if re.match(patron, partes.path) and url not in vistos:
            encontrados.append(url)
            vistos.add(url)
    return encontrados


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url", help="URL real de una página pública de TMDB")
    args = parser.parse_args()
    partes = urlparse(args.url)
    if partes.scheme != "https" or partes.netloc != "www.themoviedb.org":
        parser.error("La URL debe ser HTTPS y pertenecer a www.themoviedb.org")

    reglas = requests.get(BASE + "/robots.txt", timeout=20)
    reglas.raise_for_status()
    robots = RobotFileParser()
    robots.parse(reglas.text.splitlines())
    if not robots.can_fetch(AGENTE, args.url):
        raise SystemExit("robots.txt no permite visitar esta página.")

    respuesta = requests.get(args.url, headers={"User-Agent": AGENTE}, timeout=20)
    respuesta.raise_for_status()
    sopa = BeautifulSoup(respuesta.text, "html.parser")

    generos = enlaces_tmdb(sopa, args.url, r"^/genre/\d+(?:[-/]|$)")
    peliculas = enlaces_tmdb(sopa, args.url, r"^/movie/\d+(?:[-/]|$)")
    siguientes = [
        urljoin(args.url, nodo["href"])
        for nodo in sopa.select('a[rel="next"][href]')
    ]
    print("Enlaces de géneros:", len(generos))
    print(*generos[:20], sep="\n")
    print("Enlaces de películas:", len(peliculas))
    print(*peliculas[:20], sep="\n")
    print("Paginación visible:", siguientes)

    if re.match(r"^/movie/\d+(?:[-/]|$)", partes.path):
        # Comprueba los selectores en el inspector del navegador antes de
        # emplearlos para una extracción masiva.
        titulo_nodo = sopa.select_one("section.header h2 a")
        sinopsis_nodo = sopa.select_one("div.overview p")
        genero_nodos = sopa.select("span.genres a")
        if not titulo_nodo or not sinopsis_nodo or not genero_nodos:
            raise SystemExit(
                "El HTML no contiene los campos esperados. Revisa los selectores "
                "o usa crawler_tmdb.py para obtener los datos por la API oficial."
            )
        print("Título:", titulo_nodo.get_text(" ", strip=True))
        print("Reseña/Resumen:", sinopsis_nodo.get_text(" ", strip=True))
        print("Géneros:", " | ".join(n.get_text(" ", strip=True) for n in genero_nodos))


if __name__ == "__main__":
    main()
