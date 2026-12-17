# Banco de evaluación

- `datasets/images/` (fuera de git): fotos autorizadas por ALBY.
- `ground_truth/<orden>.json`: transcripción humana verificada de cada foto (encabezado + filas).
- `run_eval.py` (Fase 4): compara cada motor contra la transcripción y reporta precisión por tipo de
  campo (números, insumos, encabezado), asociación fila/columna, % de campos a corregir y tiempos.

Ningún motor se declara apto para manuscritos hasta pasar por este banco.
