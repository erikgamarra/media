"""Programa en Upload-Post (upload-post.com) las filas de cola.csv de TikTok, YouTube y Pinterest.

Sin PC: corre en GitHub Actions. Upload-Post publica con sus apps ya aprobadas por TikTok y Google,
así que los videos salen públicos (nuestras propias apps sin auditoría solo publican en privado).

- Secreto UPLOADPOST_API_KEY (lo pega Erik).
- Perfil de Upload-Post por marca: UP_USER_<MARCA> o, si no existe, el nombre de la marca (metalab, sueldoclean...).
- Pinterest: UP_PINTEREST_BOARD_<MARCA> (id del tablero).
- Programa con scheduled_date todo lo que cae en los próximos DIAS días (Upload-Post lo publica a la hora exacta,
  sin depender del cron de GitHub). Lo vencido de hoy se publica al momento; lo de días pasados se deja como está.
- Deja estado "programado-up:<job_id>" o "error-up:<motivo>".
- Sin clave hace una prueba en seco (solo imprime).
"""
import csv
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
COLA = os.path.join(os.path.dirname(__file__), "..", "cola.csv")
RAW = "https://raw.githubusercontent.com/erikgamarra/media/main/"
API = "https://api.upload-post.com/api/upload"
REDES = {"tiktok", "youtube", "pinterest"}
DIAS = int(os.environ.get("UP_DIAS", "14"))


def url_de(archivo):
    a = archivo.strip()
    return a if a.startswith("http") else RAW + urllib.parse.quote(a)


def multipart(campos):
    limite = uuid.uuid4().hex
    partes = []
    for k, v in campos:
        partes.append(f"--{limite}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n")
    partes.append(f"--{limite}--\r\n")
    return "".join(partes).encode(), f"multipart/form-data; boundary={limite}"


def subir(clave, campos, idem):
    cuerpo, tipo = multipart(campos)
    req = urllib.request.Request(API, data=cuerpo, method="POST", headers={
        "Authorization": f"Apikey {clave}", "Content-Type": tipo, "Idempotency-Key": idem})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode()[:300]}")


def campos_de(fila, cuando, ahora):
    marca = fila["marca"].strip().lower()
    red = fila["red"].strip().lower()
    texto = fila["texto"].strip()
    usuario = os.environ.get(f"UP_USER_{marca.upper()}") or marca
    c = [("user", usuario), ("platform[]", red), ("video", url_de(fila["archivo"])), ("async_upload", "true")]
    if red == "youtube":
        titulo, _, desc = texto.partition(" | ")
        if not desc:
            titulo, desc = texto.split("\n")[0][:95], texto
        c += [("title", titulo[:100]), ("description", desc), ("privacyStatus", "public"),
              ("selfDeclaredMadeForKids", "false")]
    elif red == "tiktok":
        c += [("title", texto[:2200])]
    elif red == "pinterest":
        tablero = os.environ.get(f"UP_PINTEREST_BOARD_{marca.upper()}")
        if not tablero:
            raise RuntimeError(f"falta UP_PINTEREST_BOARD_{marca.upper()}")
        titulo, _, desc = texto.partition(" | ")
        c += [("pinterest_board_id", tablero), ("pinterest_title", titulo[:100]), ("pinterest_description", desc or texto)]
    if cuando > ahora + timedelta(minutes=10):
        c += [("scheduled_date", cuando.strftime("%Y-%m-%dT%H:%M:%S")), ("timezone", "America/Lima")]
    return c


def main():
    clave = os.environ.get("UPLOADPOST_API_KEY")
    if not clave:
        print("Sin UPLOADPOST_API_KEY: prueba en seco, no se sube nada.")
    ahora = datetime.now(LIMA)
    with open(COLA, newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    campos_csv = list(filas[0].keys())
    cambios = 0
    for fila in filas:
        red = fila["red"].strip().lower()
        if red not in REDES or fila["estado"].strip().lower() not in ("pendiente", "requiere-erik"):
            continue
        cuando = datetime.strptime(f"{fila['fecha']} {fila['hora']}", "%Y-%m-%d %H:%M").replace(tzinfo=LIMA)
        if cuando.date() < ahora.date() or cuando > ahora + timedelta(days=DIAS):
            continue
        etiqueta = f"{fila['fecha']} {fila['hora']} {fila['marca']} {red} {fila['archivo'][-60:]}"
        try:
            c = campos_de(fila, cuando, ahora)
            if not clave:
                print("[seco]", etiqueta)
                continue
            idem = uuid.uuid5(uuid.NAMESPACE_URL, f"{fila['marca']}|{red}|{fila['archivo']}|{fila['fecha']}").hex
            r = subir(clave, c, idem)
            ref = r.get("job_id") or r.get("request_id") or r.get("post_id") or "ok"
            fila["estado"] = f"programado-up:{ref}"
            print("OK", etiqueta, "->", ref)
        except Exception as e:
            fila["estado"] = f"error-up:{str(e)[:120]}"
            print("ERROR", etiqueta, e)
        cambios += 1
    if cambios:
        with open(COLA, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos_csv)
            w.writeheader()
            w.writerows(filas)
    print(f"{cambios} fila(s) procesadas")


if __name__ == "__main__":
    sys.exit(main())
