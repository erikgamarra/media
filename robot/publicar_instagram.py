"""Publica en Instagram las filas vencidas de cola.csv (red=instagram, estado=pendiente).

Usa la Graph API de Facebook con token de usuario del sistema (portafolio Mnetzar).
Tokens por marca en variables de entorno: IG_TOKEN_SUELDOCLEAN, IG_TOKEN_METALAB, IG_TOKEN_QUARTERLINE.
"""
import csv, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

LIMA = timezone(timedelta(hours=-5))
RAW = "https://raw.githubusercontent.com/erikgamarra/media/main/"
API = "https://graph.facebook.com/v23.0"
# Token de usuario del sistema (inicio de sesión unificado): se publica sobre el id de la cuenta de IG
IG_IDS = {"METALAB": "17841422467115002", "SUELDOCLEAN": "17841454255372631", "CIERRELAB": "17841461152931861"}
COLA = os.path.join(os.path.dirname(__file__), "..", "cola.csv")


MAX_INTENTOS = 3


def call(method, path, params):
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(url + "?" + data.decode())
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode()[:300]}")


def _url(a):
    a = a.strip()
    return a if a.startswith("http") else RAW + urllib.parse.quote(a)


def _esperar(cont, token):
    for _ in range(60):  # hasta ~10 min
        st = call("GET", cont, {"fields": "status_code", "access_token": token}).get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"contenedor {cont}: {st}")
        time.sleep(10)
    raise RuntimeError(f"contenedor {cont}: no terminó de procesar")


def publicar_carrusel(token, ig_id, archivos, texto):
    """archivos: 2-10 imágenes JPEG (rutas o URLs) separadas por |"""
    hijos = []
    for a in archivos:
        # las imágenes quedan listas al crearlas; no se consulta su estado (ahorra llamadas: límite de la app)
        hijos.append(call("POST", f"{ig_id}/media", {"access_token": token, "image_url": _url(a), "is_carousel_item": "true"})["id"])
    time.sleep(5)
    cont = call("POST", f"{ig_id}/media", {"access_token": token, "media_type": "CAROUSEL",
                                           "children": ",".join(hijos), "caption": texto})["id"]
    _esperar(cont, token)
    return call("POST", f"{ig_id}/media_publish", {"creation_id": cont, "access_token": token})["id"]


def publicar(token, ig_id, archivo, texto):
    if "|" in archivo:
        return publicar_carrusel(token, ig_id, [a for a in archivo.split("|") if a.strip()], texto)
    url = _url(archivo)
    es_video = archivo.lower().endswith((".mp4", ".mov"))
    params = {"access_token": token, "caption": texto}
    if es_video:
        params.update(media_type="REELS", video_url=url, share_to_feed="true")
    else:
        params.update(image_url=url)
    try:
        cont = call("POST", f"{ig_id}/media", params)["id"]
    except RuntimeError as e:
        raise RuntimeError(f"[crear contenedor] {e}")
    for _ in range(60):  # hasta ~10 min
        st = call("GET", cont, {"fields": "status_code", "access_token": token}).get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            det = call("GET", cont, {"fields": "status", "access_token": token}).get("status")
            raise RuntimeError(f"[procesar video] contenedor {cont}: {st} {det}")
        time.sleep(10)
    else:
        raise RuntimeError(f"[procesar video] contenedor {cont}: no terminó de procesar")
    try:
        return call("POST", f"{ig_id}/media_publish", {"creation_id": cont, "access_token": token})["id"]
    except RuntimeError as e:
        if "2207085" not in str(e):
            raise RuntimeError(f"[publicar] {e}")
        # error interno de Meta al publicar un contenedor ya procesado: esperar y reintentar con el mismo contenedor
        time.sleep(90)
        previo = ya_publicado(token, ig_id, texto, "VIDEO" if es_video else "IMAGE")
        if previo:
            return previo
        try:
            return call("POST", f"{ig_id}/media_publish", {"creation_id": cont, "access_token": token})["id"]
        except RuntimeError as e2:
            raise RuntimeError(f"[publicar, 2 intentos] {e2}")


def verificar():
    """Muestra a qué cuenta llega cada token (sin imprimir el token)."""
    for marca, ig_id in IG_IDS.items():
        token = os.environ.get(f"IG_TOKEN_{marca}")
        if not token:
            print(f"[verificar] {marca}: sin token")
            continue
        try:
            d = call("GET", os.environ.get(f"IG_ID_{marca}") or ig_id,
                     {"fields": "username,media_count", "access_token": token})
            print(f"[verificar] {marca}: OK @{d.get('username')} ({d.get('media_count')} publicaciones)")
            ult = call("GET", f"{os.environ.get(f'IG_ID_{marca}') or ig_id}/media",
                       {"fields": "timestamp,media_product_type,caption", "limit": 3, "access_token": token})
            for m in ult.get("data", []):
                print(f"[verificar]   {m.get('timestamp')} {m.get('media_product_type')} {(m.get('caption') or '')[:50]!r}")
        except Exception as e:
            print(f"[verificar] {marca}: ERROR {e}")


def ya_publicado(token, ig_id, texto, tipo):
    """Busca en las últimas publicaciones de la cuenta una con el mismo texto y tipo.
    Meta a veces publica y aun así responde error (p. ej. 403 por límite de llamadas):
    sin esta revisión el robot repetía la publicación en cada corrida."""
    clave = " ".join((texto or "").split())[:80]
    if not clave:
        return None
    d = call("GET", f"{ig_id}/media", {"fields": "id,caption,media_type,timestamp", "limit": 25, "access_token": token})
    for m in d.get("data", []):
        if " ".join((m.get("caption") or "").split())[:80] == clave and m.get("media_type") == tipo:
            return m["id"]
    return None


def main():
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        verificar()  # solo en corridas manuales: cada llamada cuenta para el límite de la app
    ahora = datetime.now(LIMA)
    with open(COLA, newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
        campos = list(filas[0].keys()) if filas else ["fecha", "hora", "marca", "red", "archivo", "texto", "estado"]
    cambios = 0
    hechas = set()  # máximo una publicación por marca en cada corrida: evita ráfagas de atrasados
    for fila in filas:
        est = fila["estado"].strip().lower()
        intentos = int(est.split(":")[1]) if est.startswith("reintentar:") and est.split(":")[1].isdigit() else 0
        if fila["red"].strip().lower() != "instagram" or not (est == "pendiente" or 0 < intentos < MAX_INTENTOS):
            continue
        cuando = datetime.strptime(f"{fila['fecha']} {fila['hora']}", "%Y-%m-%d %H:%M").replace(tzinfo=LIMA)
        if cuando > ahora:
            continue
        marca = fila['marca'].strip().upper()
        if marca in hechas:
            continue
        token = os.environ.get(f"IG_TOKEN_{marca}")
        ig_id = os.environ.get(f"IG_ID_{marca}") or IG_IDS.get(marca)
        if not token or not ig_id:
            print(f"Sin token para {fila['marca']}; se salta {fila['archivo']}")
            continue
        tipo = "CAROUSEL_ALBUM" if "|" in fila["archivo"] else ("VIDEO" if fila["archivo"].lower().endswith((".mp4", ".mov")) else "IMAGE")
        try:
            previo = ya_publicado(token, ig_id, fila["texto"], tipo)
        except Exception as e:
            print(f"No se pudo revisar duplicados ({str(e)[:80]}); se salta {fila['archivo'][-50:]} en esta corrida")
            break
        if previo:
            fila["estado"] = f"publicado:{previo}"
            print(f"YA ESTABA {fila['marca']} {fila['archivo'][-50:]} -> {previo} (no se repite)")
            cambios += 1
            continue
        try:
            pid = publicar(token, ig_id, fila["archivo"].strip(), fila["texto"])
            fila["estado"] = f"publicado:{pid}"
            hechas.add(marca)
            print(f"OK {fila['marca']} {fila['archivo']} -> {pid}")
        except Exception as e:  # deja constancia y sigue con las demás
            if "request limit" in str(e).lower() or '"code":4,' in str(e).replace(" ", ""):
                print(f"LIMITE de la app de Meta en {fila['archivo'][-50:]}: {str(e)[:200]}")
                try:
                    previo = ya_publicado(token, ig_id, fila["texto"], tipo)
                except Exception:
                    previo = None
                # si no se puede confirmar, se marca para revisión en vez de reintentar (evita duplicados)
                fila["estado"] = f"publicado:{previo}" if previo else "revisar:limite-meta"
                cambios += 1
                break
            hechas.add(marca)
            txt = str(e)
            if (intentos + 1 < MAX_INTENTOS) and ('"is_transient":true' in txt.replace(" ", "") or "2207085" in txt or "interno" in txt.lower()):
                # error interno de Meta: se reintenta en la próxima corrida (antes quedaba en error para siempre)
                fila["estado"] = f"reintentar:{intentos + 1}"
                print(f"REINTENTO {fila['marca']} {fila['archivo']} ({intentos + 1}/{MAX_INTENTOS}): {txt[:400]}")
            else:
                fila["estado"] = f"error:{txt[:120]}"
                print(f"ERROR {fila['marca']} {fila['archivo']}: {txt}")
        cambios += 1
    if cambios:
        with open(COLA, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos)
            w.writeheader()
            w.writerows(filas)
    print(f"{cambios} fila(s) procesadas")


if __name__ == "__main__":
    sys.exit(main())
