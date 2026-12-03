# Crawler de películas de terror de TMDB

Este proyecto genera un CSV con **películas reales del género Terror** obtenidas
exclusivamente de The Movie Database (TMDB). El programa consulta la lista oficial
de géneros, descubre películas por páginas y comprueba la ficha y el género de cada
película antes de guardarla. El objetivo predeterminado es 750 películas únicas.

## Archivos

- `crawler_tmdb.py`: programa que genera `peliculas_terror_tmdb.csv` mediante la API oficial.
- `inspeccionar_html.py`: ejemplo HTTP → HTML → enlaces de géneros, películas y paginación; también analiza una ficha, sujeto a `robots.txt` y a la estructura HTML actual.
- `requirements.txt`: bibliotecas necesarias.

## Preparación

```bash
cd /home/emiliano/Documentos/crawler
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

En tu cuenta de TMDB, solicita un **API Read Access Token** en la sección API de la
configuración. Configúralo en la terminal donde ejecutarás el programa:

Puedes usar la variable de entorno o crear un archivo `.env` en esta carpeta
con una sola línea `TMDB_TOKEN=TU_TOKEN`. Protege ese archivo con `chmod 600 .env`.
No envíes el token por chat ni lo subas a un repositorio.

```bash
python3 crawler_tmdb.py
```

El CSV aparecerá en esta misma carpeta. No compartas ni subas el token a un
repositorio. Para una prueba corta puedes usar `python3 crawler_tmdb.py --limite 5`.
La entrega final puede generarse con `--limite 750` o un valor entre 500 y 1000.

## Columnas

`Título`, `Reseña`, `Resumen`, `Género`. TMDB ofrece la sinopsis como `overview`;
se coloca el mismo texto en Reseña y Resumen, como permite el enunciado. La columna
Género contiene todos los géneros asignados a la película, separados por ` | `.
Si falta una sinopsis en español de México, se consulta la versión en inglés;
por eso algunas filas pueden contener sinopsis en inglés. Se omiten fichas sin
sinopsis, título o géneros. El CSV usa UTF-8 con BOM para abrirlo en Excel.

## Flujo y límites

`/genre/movie/list` → identifica Horror → `/discover/movie?with_genres=...&page=...`
→ `/movie/{id}` → valida género y campos → CSV. Una película similar no se guarda
sin volver a comprobar que pertenece a Terror.

El script espera al menos 0.5 segundos entre solicitudes, reintenta errores
transitorios y respeta respuestas `429`. Si se interrumpe, puede quedar un archivo
`.tmp` parcial. Al ejecutar de nuevo, el proceso rehace la extracción para evitar
mezclar datos incompletos o duplicados.

Para practicar HTML: `python3 inspeccionar_html.py 'URL_REAL_DE_TMDB'`.
Puede recibir una página de listado o una ficha de película y muestra los enlaces
que encuentre en el HTML. No obtiene datos que el sitio cargue después con JavaScript.
El script consulta `robots.txt` y se detiene si la página está prohibida o si los
selectores no coinciden. El programa principal usa la API porque sus campos y
paginación están documentados y son más estables para 500–1000 registros.

## Fuentes oficiales

- Géneros: https://developer.themoviedb.org/reference/genre-movie-list
- Descubrimiento y paginación: https://developer.themoviedb.org/reference/discover-movie
- Ficha: https://developer.themoviedb.org/reference/movie-details
- Autenticación: https://developer.themoviedb.org/docs/authentication-application
- Límites: https://developer.themoviedb.org/docs/rate-limiting

TMDB requiere atribución para el uso no comercial de la API. Al presentar el
trabajo, cita TMDB como fuente: https://developer.themoviedb.org/docs/faq

## Crawler integrado con HTML y títulos similares

`crawler_completo_terror.py` amplía el ejercicio de la pizarra. Usa la API oficial
para descubrir y **validar** el género Terror, pero obtiene el HTML de cada ficha
para extraer título, sinopsis y géneros, encontrar URLs de géneros y descubrir
el HTML de recomendaciones que la ficha carga mediante JavaScript. Sigue esos enlaces
que encuentre, vuelve a validar que cada destino sea de Terror y sigue los enlaces
`rel="next"` de la página del género cuando están presentes en el HTML.

```bash
cd /home/emiliano/Documentos/crawler
source .venv/bin/activate
python3 crawler_completo_terror.py --limite 750
```

Genera estos archivos sin sobrescribir el CSV original:

- `peliculas_terror_completo.csv`: las cuatro columnas solicitadas.
- `enlaces_html_terror.csv`: URL de origen, destino y tipo de enlace encontrado.
- `fuentes_peliculas_terror.csv`: ID, URL y procedencia HTML/API de cada fila.
- `reporte_crawler_terror.json`: cantidades y verificación de requisitos HTML.

Si cambia el HTML de TMDB y faltan campos, el programa usa la ficha oficial de la
API para conservar los datos, pero lo **marca como API** en la procedencia y
`cumple_html` será `false`. No presenta esa ejecución como extracción íntegra del
HTML. Si el sitio bloquea el acceso o `robots.txt` lo prohíbe, el programa se
detiene. Las URLs de películas recomendadas son candidatas: se descartan si la ficha
oficial no confirma el género Terror.

El equipo tiene 12 procesadores lógicos y 15 GiB de RAM, pero al revisar había
aproximadamente 4 GiB disponibles y la memoria de intercambio estaba ocupada.
Por ello el crawler trabaja en un solo hilo, sin navegador automatizado, procesa
un HTML a la vez y escribe los CSV de forma incremental. Espera al menos 1 segundo
entre solicitudes al sitio y 0.5 segundos entre solicitudes a la API. Las
solicitudes se reintentan ante `429` y errores transitorios.

El script consulta `robots.txt` con su identificador propio antes de cada visita.
Revisa el reporte para saber si los selectores coincidieron con las páginas reales.

## Si el reporte indica cero enlaces similares

TMDB carga las recomendaciones desde un fragmento HTML indicado dentro de cada ficha.
`reparar_similares.py` sigue esa URL sin repetir las 750 filas del CSV. Lee las
URLs de `fuentes_peliculas_terror.csv`, obtiene el fragmento HTML, visita los
enlaces de películas y confirma el género Terror en el HTML de cada destino.
Este reparador no necesita el token de la API.

```bash
cd /home/emiliano/Documentos/crawler
source .venv/bin/activate
python3 reparar_similares.py
```

El script actualiza `enlaces_html_terror.csv` y `reporte_crawler_terror.json`, y crea
`similares_terror.csv`. El CSV principal de las 750 películas permanece intacto.
Por defecto busca 10 enlaces similares de Terror; puedes cambiarlo con `--objetivo`.
Si no encuentra ninguno, mantiene `cumple_html: false`.
