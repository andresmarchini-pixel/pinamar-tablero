"""Actualiza datos.json (observacion oficial SMN + mareas) para el tablero publico.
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
MAREAS_URL = "https://tablademareas.com/ar/buenos-aires/pinamar"
SALIDA = Path(__file__).resolve().parent / "datos.json"


def http_get_bytes(url, intentos=3, timeout=30):
    ultimo = None
    for k in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"No pude leer {url}: {ultimo}")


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
SMN_URL = "https://ssl.smn.gob.ar/dpd/zipopendata.php?dato=tiepre"
SMN_ESTACION = "Villa Gesell"  # estacion oficial del SMN mas cercana a Pinamar (no hay estacion SMN en Pinamar)


def datos_smn():
    """Ultima observacion oficial del SMN (datos abiertos, 'Estado del tiempo presente')."""
    import io
    import zipfile
    raw = http_get_bytes(SMN_URL)
    z = zipfile.ZipFile(io.BytesIO(raw))
    txt = z.read(z.namelist()[0]).decode("latin-1")
    for linea in txt.splitlines():
        c = [x.strip() for x in linea.split(";")]
        if len(c) >= 10 and c[0].lower() == SMN_ESTACION.lower():
            viento = re.sub(r"\s+", " ", c[8])
            m = re.match(r"(.+?) (\d+)$", viento)
            viento_txt = f"{int(m.group(2))} km/h {m.group(1)}" if m else viento
            sens = c[6]
            return {
                "estado": c[3], "temp": c[5],
                "feels": sens if re.match(r"^-?\d", sens) else None,
                "hum": c[7], "wind": viento_txt,
                "press": c[9].split("/")[0].strip(), "vis": c[4],
                "fecha": c[1], "hora": c[2], "estacion": "Villa Gesell Aero",
            }
    raise RuntimeError("SMN: no aparece la estacion " + SMN_ESTACION)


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


def _previos():
    """Datos de la corrida anterior, para no perder todo si una fuente falla un rato."""
    try:
        return json.loads(SALIDA.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def main():
    previos = _previos()
    avisos = []
    try:
        smn = datos_smn()
    except Exception as e:  # noqa: BLE001
        # La estacion Villa Gesell Aero a veces no figura en el archivo del SMN
        # (sobre todo de noche): se mantiene la ultima observacion valida.
        smn = previos.get("smn")
        avisos.append(f"SMN: {e}")
        if smn:
            smn = dict(smn, desactualizado=True)
    try:
        mareas = datos_mareas()
    except Exception as e:  # noqa: BLE001
        mareas = previos.get("mareas")
        avisos.append(f"Mareas: {e}")
    for a in avisos:
        print("AVISO:", a, "- se conserva el dato anterior", file=sys.stderr)
    if not smn or not mareas:
        raise RuntimeError("; ".join(avisos) or "sin datos")
    datos = {
        "generado": dt.datetime.now(TZ_OFFSET).isoformat(timespec="seconds"),
        "smn": smn,
        "mareas": mareas,
    }
    SALIDA.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    print("datos.json actualizado", datos["generado"], "(con avisos)" if avisos else "")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
