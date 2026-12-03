#!/usr/bin/env python3
"""Recopila películas de terror reales de TMDB en un CSV."""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_API = "https://api.themoviedb.org/3"
CAMPOS = ("Título", "Reseña", "Resumen", "Género")


class ClienteTMDB:
    def __init__(self, token: str, pausa: float) -> None:
        self.pausa = pausa
        self.ultima_solicitud = 0.0
        self.sesion = requests.Session()
        self.sesion.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "ProyectoUniversitarioCrawlerTerror/1.0",
        })
        reintentos = Retry(
            total=4,
            backoff_factor=1,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
            respect_retry_after_header=True,
        )
        self.sesion.mount("https://", HTTPAdapter(max_retries=reintentos))

    def obtener(self, ruta: str, parametros: dict | None = None) -> dict:
        espera = self.pausa - (time.monotonic() - self.ultima_solicitud)
        if espera > 0:
            time.sleep(espera)
        self.ultima_solicitud = time.monotonic()
        respuesta = self.sesion.get(
            BASE_API + ruta, params=parametros, timeout=20
        )
        respuesta.raise_for_status()
        datos = respuesta.json()
        if not isinstance(datos, dict):
            raise ValueError(f"Respuesta inesperada de TMDB: {ruta}")
        return datos


def id_terror(cliente: ClienteTMDB) -> int:
    """Obtiene el ID oficial sin asumir que será siempre el mismo."""
    datos = cliente.obtener("/genre/movie/list", {"language": "en-US"})
    for genero in datos.get("genres", []):
        if genero.get("name", "").casefold() == "horror":
            return int(genero["id"])
    raise RuntimeError("TMDB no devolvió el género Horror.")


def ficha_valida(cliente: ClienteTMDB, movie_id: int, terror_id: int,
                 idioma: str) -> dict[str, str] | None:
    try:
        ficha = cliente.obtener(f"/movie/{movie_id}", {"language": idioma})
    except requests.HTTPError as error:
        if error.response is not None and error.response.status_code == 404:
            return None  # La ficha ya no existe.
        raise

    if ficha.get("id") != movie_id:
        return None
    generos = ficha.get("genres") or []
    if terror_id not in {genero.get("id") for genero in generos}:
        return None

    titulo = (ficha.get("title") or "").strip()
    sinopsis = (ficha.get("overview") or "").strip()
    if not sinopsis and idioma != "en-US":
        alternativa = cliente.obtener(
            f"/movie/{movie_id}", {"language": "en-US"}
        )
        sinopsis = (alternativa.get("overview") or "").strip()
    nombres = [
        genero["name"].strip()
        for genero in generos
        if isinstance(genero.get("name"), str) and genero["name"].strip()
    ]
    if not titulo or not sinopsis or not nombres:
        return None

    # TMDB ofrece una sinopsis; el ejercicio permite usarla en ambos campos.
    return {
        "Título": titulo,
        "Reseña": sinopsis,
        "Resumen": sinopsis,
        "Género": " | ".join(nombres),
    }


def recopilar(cliente: ClienteTMDB, limite: int, idioma: str,
              salida: Path) -> int:
    terror_id = id_terror(cliente)
    vistos: set[int] = set()
    cantidad = 0
    ultima_pagina = 500
    temporal = salida.with_name(salida.name + ".tmp")
    salida.parent.mkdir(parents=True, exist_ok=True)

    with temporal.open("w", newline="", encoding="utf-8-sig") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=CAMPOS)
        escritor.writeheader()

        for pagina in range(1, 501):
            if pagina > ultima_pagina or cantidad >= limite:
                break
            datos = cliente.obtener("/discover/movie", {
                "with_genres": str(terror_id),
                "page": pagina,
                "language": idioma,
                "sort_by": "popularity.desc",
                "include_adult": "false",
            })
            ultima_pagina = min(int(datos.get("total_pages", 0)), 500)
            resultados = datos.get("results") or []
            if not resultados:
                break

            for pelicula in resultados:
                if cantidad >= limite:
                    break
                movie_id = pelicula.get("id")
                if not isinstance(movie_id, int) or movie_id <= 0:
                    continue
                if movie_id in vistos:
                    continue
                vistos.add(movie_id)
                fila = ficha_valida(cliente, movie_id, terror_id, idioma)
                if fila is None:
                    continue
                escritor.writerow(fila)
                cantidad += 1
            print(f"Página {pagina}/{ultima_pagina}: {cantidad} películas válidas", flush=True)

    temporal.replace(salida)
    return cantidad


def leer_token() -> str:
    """Lee el token del entorno o del archivo .env local, sin mostrarlo."""
    token = os.environ.get("TMDB_TOKEN", "").strip()
    if token:
        return token
    archivo_env = Path(__file__).resolve().parent / ".env"
    if not archivo_env.is_file():
        return ""
    for linea in archivo_env.read_text(encoding="utf-8").splitlines():
        clave, separador, valor = linea.partition("=")
        if separador and clave.strip() == "TMDB_TOKEN":
            valor = valor.strip()
            if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
                valor = valor[1:-1]
            return valor
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Guarda películas de terror de TMDB en un CSV."
    )
    parser.add_argument("--limite", type=int, default=750,
                        help="Número de películas; predeterminado: 750")
    parser.add_argument("--idioma", default="es-MX",
                        help="Idioma principal; predeterminado: es-MX")
    parser.add_argument("--pausa", type=float, default=0.5,
                        help="Segundos mínimos entre solicitudes; predeterminado: 0.5")
    parser.add_argument("--salida", type=Path,
                        default=Path(__file__).resolve().parent / "peliculas_terror_tmdb.csv")
    args = parser.parse_args()

    if not 1 <= args.limite <= 1000:
        parser.error("--limite debe estar entre 1 y 1000")
    if args.pausa < 0.5:
        parser.error("--pausa debe ser al menos 0.5 segundos")
    token = leer_token()
    if not token:
        print("Falta TMDB_TOKEN en el entorno o en .env. Consulta README.md.", file=sys.stderr)
        return 2

    try:
        cantidad = recopilar(ClienteTMDB(token, args.pausa),
                             args.limite, args.idioma, args.salida)
    except (requests.RequestException, ValueError, RuntimeError) as error:
        print(f"No se completó la extracción: {error}", file=sys.stderr)
        print("Si existe un archivo .tmp, contiene el progreso parcial.", file=sys.stderr)
        return 1
    print(f"CSV creado: {args.salida} ({cantidad} películas de terror)")
    if cantidad < min(args.limite, 500):
        print("Aviso: no se reunieron 500 fichas completas.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
