# Estadísticas diarias

El robot `robot/estadisticas.py` corre todos los días a las 7:00 a. m. de Lima (GitHub Actions, workflow "Estadísticas diarias") y guarda aquí:

- `diario.csv`: histórico, una fila por fecha, marca, red y métrica.
- `publicaciones.csv`: última foto de cada publicación (vistas, likes, comentarios, guardados, compartidos).
- `publicaciones_diario.csv`: histórico, una foto por día de cada publicación (base del mapa diario del panel; 9 y 10 dic reconstruidos del historial de git).
- `panel_pubs.json`: la foto de hoy por publicación, en el formato del documento `panel/pubs/dias/<fecha>` del panel.
- `ultimo.json`: resumen del día, filas para el panel (`panel_kpis`), errores y avisos.

Marcas: `sc` SueldoClean, `ml` Meta Lab Ventas, `ql` Quarterline, `cl` Cierre Lab. Cuentas en `robot/cuentas_stats.json`.

Secretos que usa (los pega Erik en Settings → Secrets → Actions): `IG_TOKEN_SUELDOCLEAN`, `IG_TOKEN_METALAB`, `IG_TOKEN_QUARTERLINE` (los mismos del robot de publicación) y `YT_API_KEY`. Sin ellos, el robot usa datos públicos.
TikTok y Pinterest: solo datos públicos (seguidores, likes, número de publicaciones).
