# Pinamar en vivo

Tablero con las cámaras en vivo de Pinamar (Planta depuradora, Muelle y Domo), pronóstico, viento, lluvia y mareas.

- `index.html`: la página. Las cámaras se reproducen con hls.js desde las señales públicas de Telpin; el pronóstico viene de Open-Meteo.
- `datos.json`: estación Telpin y mareas (tablademareas.com). Lo regenera `actualizar_datos.py` mediante GitHub Actions cada 30 minutos.
- `hls.min.js`: reproductor hls.js (licencia Apache 2.0).
