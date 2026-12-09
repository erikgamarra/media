# Cola de publicación

Cada fila de `cola.csv` es una publicación pendiente. Cada domingo Claude programa en los programadores oficiales
(YouTube Studio, Meta Business Suite) todo lo que cae en los próximos 7 días y cambia `estado` a `programado`.

- fecha: AAAA-MM-DD (hora de Lima)
- hora: HH:MM
- marca: sueldoclean | metalab | quarterline
- red: youtube | instagram | tiktok | pinterest
- archivo: ruta dentro de este repo (p. ej. sueldoclean/videos/15-xxx.mp4)
- texto: título/descripción (entre comillas si tiene comas)
- estado: pendiente | programado | requiere-erik (TikTok, mientras no haya vía sin arrastrar)
