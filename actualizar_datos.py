"""Actualiza datos.json (estacion Telpin + mareas) para el tablero publico.
Lo ejecuta GitHub Actions cada 30 minutos. Usa solo la libreria estandar."""
import datetime as dt
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

TZ_OFFSET = dt.timezone(dt.timedelta(hours=-3))  # Buenos Aires
UA = "TableroPinamar/1.0 (uso personal sin fines de lucro; datos publicos)"
TELPIN_URL = "https://eltiempo.telpin.com.ar/clima.json"
MAREAS_URL = "https://tablademareas.com/ar/buenos-aires/pinamar"
MOSTRAR_AVISO_ESTACION = True
SALIDA = Path(__file__).resolve().parent / "datos.json"


def http_get(url, intentos=3):
    ultimo = None
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-AR,es;q=0.9"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"No pude leer {url}: {ultimo}")


# ---------------------------------------------------------------- datos
def datos_telpin():
    j = json.loads(http_get(TELPIN_URL))
    a, h, s = j["ahora"], j["hoy"], j["astro"]
    ult = a.get("ultimaLluvia", "")
    m = re.match(r"\d{4}-(\d\d)-(\d\d) (\d\d:\d\d)", ult)
    ultima = f"{m.group(2)}/{m.group(1)} {m.group(3)}" if m else (ult or "—")
    g = j["generado"]
    mg = re.match(r"\d{4}-(\d\d)-(\d\d) (\d\d:\d\d)", g)
    generado = f"{mg.group(2)}/{mg.group(1)} {mg.group(3)}" if mg else g
    aviso = ""
    if MOSTRAR_AVISO_ESTACION and a.get("pronostico"):
        aviso = a["pronostico"] + " (texto de la estación; no confirmado por el SMN)"
    return {
        "temp": a["temp"], "feels": a["sensacion"], "hum": a["hum"],
        "wind": f"{a['vientoActual']} km/h {a['direccionTxt']}", "gust": f"{a['rafaga']} km/h",
        "rainToday": f"{a['lluviaHoy']} mm", "lastRain": ultima,
        "max": f"{h['tempMax']} °C a las {h['tempMaxT']}", "min": f"{h['tempMin']} °C a las {h['tempMinT']}",
        "sun": f"{s['salidaSol']} / {s['puestaSol']}", "moon": s["faseLunar"],
        "warn": aviso, "generado": generado,
    }


def _hora24(txt):
    m = re.search(r"(\d{1,2}):(\d\d)\s*(?:<[^>]*>\s*)*(am|pm)", txt, re.I)
    if not m:
        return None
    hh, mm, ap = int(m.group(1)), int(m.group(2)), m.group(3).lower()
    if ap == "pm" and hh != 12:
        hh += 12
    if ap == "am" and hh == 12:
        hh = 0
    return f"{hh:02d}:{mm:02d}"


def datos_mareas():
    """Devuelve [[ 'AAAA-MM-DDTHH:MM', altura_m, 'H'|'L' ], ...] para hoy y manana."""
    html = http_get(MAREAS_URL)
    hoy = dt.datetime.now(TZ_OFFSET).date()
    dias = [hoy, hoy + dt.timedelta(days=1)]
    partes = re.split(r"""(?=<tr[^>]*onclick="Day\(')""", html)
    resultado = []
    for dia in dias:
        marca = f"Day('{dia.isoformat()}')"
        bloque = next((p for p in partes if marca in p[:300]), None)
        if not bloque:
            raise RuntimeError(f"tablademareas no trae el dia {dia}.")
        # una fila por dia: cortar en la siguiente fila de dia
        celdas = re.findall(r'<td class="tabla_mareas_marea[^"]*">(.*?)</td>', bloque, re.S)
        tides = []
        for c in celdas:
            hora = _hora24(c)
            if not hora:
                continue
            es_pleamar = bool(re.search(r"(?<!\w)tabla_mareas_marea_pleamar(?!\w)", c))
            es_bajamar = bool(re.search(r"(?<!\w)tabla_mareas_marea_bajamar(?!\w)", c))
            if es_pleamar == es_bajamar:
                continue
            alt = re.search(r'tabla_mareas_marea_altura_numero">([\d.,]+)<', c)
            if not alt:
                continue
            tides.append([f"{dia.isoformat()}T{hora}", float(alt.group(1).replace(",", ".")), "H" if es_pleamar else "L"])
        if len(tides) < 3:
            raise RuntimeError(f"tablademareas: solo {len(tides)} mareas el {dia}.")
        resultado += sorted(tides)
    return resultado


def main():
    datos = {
        "generado": dt.datetime.now(TZ_OFFSET).isoformat(timespec="seconds"),
        "telpin": datos_telpin(),
        "mareas": datos_mareas(),
    }
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    print("datos.json actualizado", datos["generado"])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
