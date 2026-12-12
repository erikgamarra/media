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

## Robot de Instagram (sin PC)
`.github/workflows/publicar-instagram.yml` corre cada 30 min y publica las filas `red=instagram`, `estado=pendiente`
cuya fecha/hora (Lima) ya pasó, con la API oficial de Instagram. Deja `publicado:<id>` o `error:<motivo>` en `estado`.
Tokens en los secretos del repo: IG_TOKEN_SUELDOCLEAN, IG_TOKEN_METALAB, IG_TOKEN_QUARTERLINE (duran 60 días; se renuevan el domingo).
Las filas de YouTube se programan el domingo en YouTube Studio; TikTok queda `requiere-erik`.

Notas (tanda del 2026-12-09):
- En YouTube, `texto` = "Título | Descripción" (separados por " | ").
- Textos completos por video: metalab/textos.json y sueldoclean/textos-15-26.json.
- Meta Lab 01, 04 y 07 se rehicieron: el CTA ya no dice "plantilla en la bio", ahora lleva a fiverr.com/metalabventas.

## Carruseles de Instagram (robot)
En la columna `archivo`, pon de 2 a 10 imágenes separadas por `|` (rutas en main o URLs completas). Deben ser **JPEG** (la API de Instagram no acepta PNG). Ejemplo: `cierrelab/carruseles/d02/1.jpg|cierrelab/carruseles/d02/2.jpg`.

## TikTok, YouTube y Pinterest sin PC (Upload-Post)
`robot/programar_uploadpost.py` corre en el mismo workflow y programa en upload-post.com las filas `tiktok`, `youtube` y `pinterest`
(`pendiente` o `requiere-erik`) de hoy a 14 días, con hora exacta (`scheduled_date`, zona Lima). Deja `programado-up:<id>`.
Necesita el secreto `UPLOADPOST_API_KEY`; sin él solo hace prueba en seco. Perfil por marca = nombre de la marca
(o `UP_USER_<MARCA>`). Pinterest necesita `UP_PINTEREST_BOARD_<MARCA>`. YouTube: `texto` = "Título | Descripción".
