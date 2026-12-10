"""Baja las estadísticas diarias de todas las marcas, sin la PC de Erik.

Fuentes (cuentas en robot/cuentas_stats.json):
  - Instagram: Graph API de Facebook (graph.facebook.com, inicio de sesión unificado) con los
    tokens IG_TOKEN_<MARCA> y el id de cada cuenta (cuentas_stats.json o IG_ID_<MARCA>).
    Sin token, intenta el perfil público (solo seguidores).
  - YouTube: YouTube Data API v3 con la clave YT_API_KEY (seguidores, vistas, videos).
    Sin clave, usa la página pública y el feed RSS del canal.
  - TikTok: perfil público (seguidores, likes, videos). Su API exige auditoría.
  - Pinterest: perfil público (seguidores, pines, vistas mensuales si aparecen).

Salidas en stats/:
  diario.csv         una fila por fecha, marca, red y métrica (histórico; un rerun del día la reemplaza)
  publicaciones.csv  última foto de cada publicación (vistas, likes, comentarios...)
  publicaciones_diario.csv  una foto por día de cada publicación (histórico; un rerun del día la reemplaza)
  panel_pubs.json    la foto de hoy por publicación, lista para el mapa del panel (panel/pubs/dias/<fecha>)
  ultimo.json        resumen de hoy + filas listas para el panel (panel/kpis) + errores
Nunca imprime tokens. Un error en una cuenta no detiene las demás.
"""
import csv, html, json, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

LIMA = timezone(timedelta(hours=-5))
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
STATS = os.path.join(BASE, "stats")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
RED_PANEL = {"instagram": "ig", "youtube": "yt", "tiktok": "tt", "pinterest": "pin"}

hoy = datetime.now(LIMA).date()
ayer = hoy - timedelta(days=1)
metricas, publicaciones, errores, avisos = [], [], [], []


def http(url, headers=None, data=None, as_json=True, timeout=40):
    h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"HTTP {e.code}: {limpia(msg)}")
    return json.loads(body) if as_json else body


def limpia(texto):
    """Quita cualquier token que la API devuelva en un mensaje de error."""
    return re.sub(r"(access_token=|key=)[^&\s\"']+", r"\1***", str(texto))


def anota(marca, red, cuenta, metrica, valor):
    if valor is None or valor == "":
        return
    metricas.append({"fecha": hoy.isoformat(), "marca": marca, "red": red, "cuenta": cuenta,
                     "metrica": metrica, "valor": int(valor) if float(valor).is_integer() else valor})


def falla(marca, red, cuenta, e):
    errores.append({"marca": marca, "red": red, "cuenta": cuenta, "error": limpia(e)[:300]})
    print(f"ERROR {red} {cuenta}: {limpia(e)[:300]}")


def fecha_lima(ts):
    """'2026-12-10T00:43:00+0000' o '...Z' -> fecha en Lima ('2026-12-09')."""
    if not ts:
        return ""
    try:
        t = ts.replace("Z", "+00:00")
        if re.search(r"[+-]\d{4}$", t):
            t = t[:-2] + ":" + t[-2:]
        return datetime.fromisoformat(t).astimezone(LIMA).date().isoformat()
    except Exception:
        return ts[:10]


def tipo_ig(p):
    if p.get("media_product_type") == "REELS":
        return "reel"
    return {"CAROUSEL_ALBUM": "carrusel", "IMAGE": "imagen", "VIDEO": "video"}.get(p.get("media_type"), "post")


def num(texto):
    """'1.2K' -> 1200, '3,456' -> 3456, '1,2 mil' -> 1200."""
    t = texto.strip().lower().replace(" ", " ")
    mult = 1
    for suf, m in (("k", 1e3), ("mil", 1e3), ("m", 1e6), ("b", 1e9)):
        if t.endswith(suf):
            mult, t = m, t[: -len(suf)].strip()
            break
    if mult > 1:
        t = t.replace(",", ".")
    else:
        t = t.replace(",", "").replace(".", "")
    return int(round(float(t) * mult))


# ---------------------------------------------------------------- Instagram
IG = "https://graph.facebook.com/v23.0"


def ig_get(path, token, **params):
    params["access_token"] = token
    return http(f"{IG}/{path}?{urllib.parse.urlencode(params)}")


def instagram(c):
    marca, usuario = c["marca"], c["usuario"]
    token = os.environ.get(c["secreto"], "").strip()
    ig_id = os.environ.get(c["secreto"].replace("TOKEN", "ID"), "").strip() or c.get("ig_id", "")
    if token and not ig_id:
        avisos.append(f"Instagram @{usuario}: falta su id de cuenta (IG_ID_...); solo datos públicos")
        token = ""
    if not token:
        avisos.append(f"Instagram @{usuario}: falta el secreto {c['secreto']}; solo datos públicos")
        return instagram_publico(c)
    try:
        me = ig_get(ig_id, token, fields="username,followers_count,follows_count,media_count")
    except Exception as e:
        falla(marca, "instagram", usuario, e)
        return instagram_publico(c)
    anota(marca, "instagram", usuario, "seguidores", me.get("followers_count"))
    anota(marca, "instagram", usuario, "publicaciones", me.get("media_count"))

    # Métricas de la cuenta del día de ayer (hora de Lima)
    desde = int(datetime.combine(ayer, datetime.min.time(), LIMA).timestamp())
    hasta = int(datetime.combine(hoy, datetime.min.time(), LIMA).timestamp())
    nombres = {"views": "vistas_dia", "reach": "alcance_dia", "total_interactions": "interacciones_dia",
               "accounts_engaged": "cuentas_interactuaron_dia", "profile_views": "visitas_perfil_dia",
               "website_clicks": "clics_enlace_dia", "follows_and_unfollows": "seguidores_netos_dia"}
    for m, nombre in nombres.items():
        try:
            r = ig_get(f"{ig_id}/insights", token, metric=m, period="day", metric_type="total_value",
                       since=desde, until=hasta)
            for d in r.get("data", []):
                tv = d.get("total_value", {})
                valor = tv.get("value")
                if valor is None and tv.get("breakdowns"):
                    valor = sum(x.get("value", 0) for b in tv["breakdowns"] for x in b.get("results", []))
                anota(marca, "instagram", usuario, nombre, valor)
        except Exception as e:
            avisos.append(f"Instagram @{usuario} métrica {m}: {limpia(e)[:120]}")

    # Publicaciones (las 50 más recientes)
    total_vistas = 0
    try:
        media = ig_get(f"{ig_id}/media", token, limit=50,
                       fields="id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count")
        for p in media.get("data", []):
            ins = {}
            for grupo in ("views,reach,saved,shares,total_interactions", "reach,saved,shares", "views"):
                try:
                    r = ig_get(f"{p['id']}/insights", token, metric=grupo)
                    for d in r.get("data", []):
                        vals = d.get("values") or [{}]
                        ins.setdefault(d["name"], vals[0].get("value", d.get("total_value", {}).get("value")))
                    if "views" in ins:
                        break
                except Exception:
                    continue
            total_vistas += ins.get("views") or 0
            publicaciones.append({
                "marca": marca, "red": "instagram", "cuenta": usuario, "id": p["id"],
                "publicado": fecha_lima(p.get("timestamp", "")), "tipo": tipo_ig(p),
                "titulo": (p.get("caption") or "").split("\n")[0][:90],
                "url": p.get("permalink", ""), "vistas": ins.get("views", ""),
                "alcance": ins.get("reach", ""), "likes": p.get("like_count", ""),
                "comentarios": p.get("comments_count", ""), "guardados": ins.get("saved", ""),
                "compartidos": ins.get("shares", "")})
        anota(marca, "instagram", usuario, "vistas_total", total_vistas)
    except Exception as e:
        falla(marca, "instagram", usuario, e)


def instagram_publico(c):
    marca, usuario = c["marca"], c["usuario"]
    try:
        r = http(f"https://i.instagram.com/api/v1/users/web_profile_info/?username={usuario}",
                 headers={"x-ig-app-id": "936619743392459"})
        u = r["data"]["user"]
        anota(marca, "instagram", usuario, "seguidores", u["edge_followed_by"]["count"])
        anota(marca, "instagram", usuario, "publicaciones", u["edge_owner_to_timeline_media"]["count"])
    except Exception as e:
        avisos.append(f"Instagram @{usuario} público no disponible: {limpia(e)[:120]}")


# ---------------------------------------------------------------- YouTube
YT = "https://www.googleapis.com/youtube/v3"


def youtube(c):
    marca, handle = c["marca"], c["handle"]
    key = os.environ.get("YT_API_KEY", "").strip()
    if not key:
        avisos.append(f"YouTube {handle}: falta el secreto YT_API_KEY; datos públicos aproximados")
        return youtube_publico(c)
    try:
        r = http(f"{YT}/channels?" + urllib.parse.urlencode(
            {"part": "statistics,contentDetails", "forHandle": handle, "key": key}))
        if not r.get("items"):
            raise RuntimeError("canal no encontrado")
        ch = r["items"][0]
        st = ch["statistics"]
        if not st.get("hiddenSubscriberCount"):
            anota(marca, "youtube", handle, "seguidores", int(st.get("subscriberCount", 0)))
        anota(marca, "youtube", handle, "publicaciones", int(st.get("videoCount", 0)))
        vistas_canal, vistas_videos = int(st.get("viewCount", 0)), 0
        ids = []
        if int(st.get("videoCount", 0)) > 0:  # sin videos públicos la lista de subidas da 404
            uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
            pl = http(f"{YT}/playlistItems?" + urllib.parse.urlencode(
                {"part": "contentDetails", "playlistId": uploads, "maxResults": 50, "key": key}))
            ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
        if ids:
            vs = http(f"{YT}/videos?" + urllib.parse.urlencode(
                {"part": "snippet,statistics", "id": ",".join(ids), "key": key}))
            for v in vs.get("items", []):
                s = v.get("statistics", {})
                publicaciones.append({
                    "marca": marca, "red": "youtube", "cuenta": handle, "id": v["id"],
                    "publicado": fecha_lima(v["snippet"]["publishedAt"]), "tipo": "short", "titulo": v["snippet"]["title"][:90],
                    "url": f"https://www.youtube.com/shorts/{v['id']}", "vistas": s.get("viewCount", ""),
                    "alcance": "", "likes": s.get("likeCount", ""), "comentarios": s.get("commentCount", ""),
                    "guardados": "", "compartidos": ""})
                vistas_videos += int(s.get("viewCount", 0) or 0)
        # el total del canal se actualiza con retraso; se usa el mayor de los dos
        anota(marca, "youtube", handle, "vistas_total", max(vistas_canal, vistas_videos))
    except Exception as e:
        falla(marca, "youtube", handle, e)
        youtube_publico(c)


def youtube_publico(c):
    marca, handle = c["marca"], c["handle"]
    try:
        page = http(f"https://www.youtube.com/{handle}?hl=en&gl=US", as_json=False,
                    headers={"Cookie": "CONSENT=YES+1; SOCS=CAI"})
        m = re.search(r'"externalId":"(UC[\w-]{22})"', page) or re.search(r'channel_id=(UC[\w-]{22})', page)
        s = re.search(r'([\d.,]+[KMB]?)\s+subscribers?"', page)
        if s:
            anota(marca, "youtube", handle, "seguidores", num(s.group(1)))
        if not m:
            raise RuntimeError("no se halló el id del canal en la página")
        feed = http(f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}", as_json=False)
        ns = {"a": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/",
              "yt": "http://www.youtube.com/xml/schemas/2015"}
        total = 0
        for e in ET.fromstring(feed).findall("a:entry", ns):
            st = e.find("media:group/media:community/media:statistics", ns)
            vistas = int(st.get("views", 0)) if st is not None else 0
            total += vistas
            vid = e.findtext("yt:videoId", "", ns)
            publicaciones.append({
                "marca": marca, "red": "youtube", "cuenta": handle, "id": vid,
                "publicado": fecha_lima(e.findtext("a:published", "", ns)), "tipo": "short", "titulo": e.findtext("a:title", "", ns)[:90],
                "url": f"https://www.youtube.com/shorts/{vid}", "vistas": vistas, "alcance": "", "likes": "",
                "comentarios": "", "guardados": "", "compartidos": ""})
        anota(marca, "youtube", handle, "vistas_ultimos_15", total)
    except Exception as e:
        falla(marca, "youtube", handle, e)


# ---------------------------------------------------------------- TikTok (público)
def tiktok(c):
    marca, usuario = c["marca"], c["usuario"]
    try:
        page = http(f"https://www.tiktok.com/@{usuario}?lang=en", as_json=False)
        m = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', page, re.S)
        if not m:
            raise RuntimeError("TikTok no entregó los datos del perfil (posible bloqueo)")
        d = json.loads(m.group(1))["__DEFAULT_SCOPE__"].get("webapp.user-detail", {})
        info = d.get("userInfo")
        if not info:
            raise RuntimeError(f"perfil sin datos (statusCode {d.get('statusCode')})")
        st = info.get("statsV2") or info.get("stats") or {}
        anota(marca, "tiktok", usuario, "seguidores", int(st.get("followerCount", 0)))
        anota(marca, "tiktok", usuario, "likes_total", int(st.get("heartCount", st.get("heart", 0))))
        anota(marca, "tiktok", usuario, "publicaciones", int(st.get("videoCount", 0)))
    except Exception as e:
        falla(marca, "tiktok", usuario, e)


# ---------------------------------------------------------------- Pinterest (público)
def pinterest(c):
    marca, usuario = c["marca"], c["usuario"]
    try:
        data = json.dumps({"options": {"username": usuario, "field_set_key": "profile"}, "context": {}})
        r = http("https://www.pinterest.com/resource/UserResource/get/?" + urllib.parse.urlencode(
            {"source_url": f"/{usuario}/", "data": data}),
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
                     "X-Pinterest-PWS-Handler": "www/[username].js"})
        u = r["resource_response"]["data"]
        anota(marca, "pinterest", usuario, "seguidores", u.get("follower_count"))
        anota(marca, "pinterest", usuario, "publicaciones", u.get("pin_count"))
        mv = u.get("monthly_views") or u.get("profile_views")
        if isinstance(mv, (int, float)) and mv >= 0:
            anota(marca, "pinterest", usuario, "vistas_mensuales", mv)
    except Exception as e:
        try:
            page = http(f"https://www.pinterest.com/{usuario}/", as_json=False)
            f = re.search(r'"follower_count":(\d+)', page)
            if not f:
                raise RuntimeError("sin datos en la página")
            anota(marca, "pinterest", usuario, "seguidores", int(f.group(1)))
            p = re.search(r'"pin_count":(\d+)', page)
            if p:
                anota(marca, "pinterest", usuario, "publicaciones", int(p.group(1)))
            mv = re.search(r'"monthly_views":(\d+)', page)
            if mv:
                anota(marca, "pinterest", usuario, "vistas_mensuales", int(mv.group(1)))
        except Exception as e2:
            falla(marca, "pinterest", usuario, f"{e} / {e2}")


# ---------------------------------------------------------------- salida
def guarda():
    os.makedirs(STATS, exist_ok=True)
    campos = ["fecha", "marca", "red", "cuenta", "metrica", "valor"]
    ruta = os.path.join(STATS, "diario.csv")
    previas = []
    if os.path.exists(ruta):
        with open(ruta, newline="", encoding="utf-8") as f:
            previas = [r for r in csv.DictReader(f) if r["fecha"] != hoy.isoformat()]
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(previas + metricas)

    campos_p = ["marca", "red", "cuenta", "id", "publicado", "tipo", "titulo", "url", "vistas", "alcance",
                "likes", "comentarios", "guardados", "compartidos"]
    orden = sorted(publicaciones, key=lambda p: (p["marca"], p["red"], p["publicado"]), reverse=True)
    with open(os.path.join(STATS, "publicaciones.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos_p)
        w.writeheader()
        w.writerows(orden)

    # Una foto por día de cada publicación: base del mapa diario del panel
    ruta = os.path.join(STATS, "publicaciones_diario.csv")
    previas = []
    if os.path.exists(ruta):
        with open(ruta, newline="", encoding="utf-8") as f:
            previas = [r for r in csv.DictReader(f) if r["fecha"] != hoy.isoformat()]
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["fecha"] + campos_p)
        w.writeheader()
        w.writerows(previas + [dict(p, fecha=hoy.isoformat()) for p in orden])
    with open(os.path.join(STATS, "panel_pubs.json"), "w", encoding="utf-8") as f:
        json.dump({"fecha": hoy.isoformat(), "doc": f"panel/pubs/dias/{hoy.isoformat()}",
                   "data": {"d": hoy.isoformat(), "items": [fila_mapa(p) for p in orden]}},
                  f, ensure_ascii=False, indent=1)

    # Filas para el panel central (doc panel/kpis: f=seguidores, v=vistas, c=clics)
    panel = {}
    for m in metricas:
        k = (m["marca"], RED_PANEL[m["red"]])
        panel.setdefault(k, {})[m["metrica"]] = m["valor"]
    filas = []
    for (b, r), d in sorted(panel.items()):
        v = d.get("vistas_total", d.get("vistas_ultimos_15", d.get("vistas_mensuales", "")))
        filas.append({"id": f"auto-{hoy.isoformat()}-{b}-{r}", "d": hoy.isoformat(), "b": b, "r": r,
                      "f": d.get("seguidores", ""), "p": d.get("publicaciones", ""), "v": v, "c": d.get("clics_enlace_dia", ""), "auto": 1})
    resumen = {"fecha": hoy.isoformat(), "generado": datetime.now(LIMA).isoformat(timespec="minutes"),
               "panel_kpis": filas, "metricas": metricas, "errores": errores, "avisos": avisos}
    with open(os.path.join(STATS, "ultimo.json"), "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=1)


def entero(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return ""


def fila_mapa(p):
    """Fila compacta para el panel: k=clave única, b=marca, r=red, t=tipo, ti=título, u=enlace,
    pub=fecha de publicación, v=vistas, l=likes, cm=comentarios, g=guardados, sh=compartidos, al=alcance."""
    return {"k": f"{RED_PANEL[p['red']]}:{p['id']}", "b": p["marca"], "r": RED_PANEL[p["red"]],
            "t": p.get("tipo", ""), "ti": p.get("titulo", ""), "u": p.get("url", ""), "pub": p.get("publicado", ""),
            "v": entero(p.get("vistas")), "l": entero(p.get("likes")), "cm": entero(p.get("comentarios")),
            "g": entero(p.get("guardados")), "sh": entero(p.get("compartidos")), "al": entero(p.get("alcance"))}


def main():
    cfg = json.load(open(os.path.join(BASE, "robot", "cuentas_stats.json"), encoding="utf-8"))
    for red, fn in (("instagram", instagram), ("youtube", youtube), ("tiktok", tiktok), ("pinterest", pinterest)):
        for c in cfg.get(red, []):
            fn(c)
            time.sleep(1)
    guarda()
    print(f"{len(metricas)} métricas, {len(publicaciones)} publicaciones, {len(errores)} errores")
    for a in avisos:
        print("AVISO", a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
