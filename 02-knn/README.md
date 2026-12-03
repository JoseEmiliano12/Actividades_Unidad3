# Funcionamiento del algoritmo k-NN

El archivo principal es **`funcionamiento_knn.ipynb`**, un Jupyter Notebook en español. Explica las distancias euclidiana y Manhattan, la elección de los `k` vecinos, el voto mayoritario y la diferencia entre clasificación y clustering. Genera datos artificiales con `sklearn.datasets.make_blobs`, implementa k-NN paso a paso, lo compara con `sklearn.neighbors.KNeighborsClassifier` y muestra gráficas y exactitudes.

## Abrir el notebook

Desde esta carpeta:

```bash
.venv/bin/jupyter notebook
```

Abre `funcionamiento_knn.ipynb` y selecciona el kernel **Python 3 (k-NN)**. El entorno `.venv` ya está preparado en esta carpeta.

Si necesitas recrearlo:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m ipykernel install --prefix .venv --name knn --display-name "Python 3 (k-NN)"
.venv/bin/jupyter notebook
```

Ejecuta las celdas de arriba abajo. Puedes modificar `k`, la métrica de distancia y las coordenadas del punto nuevo en las secciones de experimentación.
