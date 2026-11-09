"""Refresh the orrery's embedded data from Small Body Explorer (sbx.dirac.dev).

Pulls every X05-discovered object with its MPC orbit through the Object Browser's Dash callback (paged, since it
caps results at 20k rows), packs elements into the 13-byte/object gzip+base64 blob the orrery and the personal
site's hero both decode, packs designations into a second blob in the same order, and writes both in place.

    python3 update_data.py [path/to/gerenjie.github.io]
"""
import base64, csv, gzip, io, json, re, sys, urllib.request
from pathlib import Path

import numpy as np

SQL = "SELECT primary_designation AS designation FROM discovery WHERE discovery_stn = 'X05' ORDER BY 1 LIMIT {n} OFFSET {o}"
EPOCH, D0, PAGE = 61200, 60615, 15000


def query(sql):
    body = {"output": "..object-browser-results.children...object-browser-csv-store.data..",
            "outputs": [{"id": "object-browser-results", "property": "children"},
                        {"id": "object-browser-csv-store", "property": "data"}],
            "inputs": [{"id": "object-browser-run", "property": "n_clicks", "value": 1},
                       {"id": "object-browser-url-sql", "property": "data"}],
            "changedPropIds": ["object-browser-run.n_clicks"],
            "state": [{"id": "object-browser-sql", "property": "value", "value": sql},
                      {"id": "object-browser-col-prefs", "property": "data", "value": ["Designation"]}]}
    req = urllib.request.Request("https://sbx.dirac.dev/_dash-update-component", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    out = json.loads(urllib.request.urlopen(req, timeout=900).read())["response"]["object-browser-csv-store"]["data"]
    return list(csv.DictReader(io.StringIO(out or "")))


rows = []
while True:
    rows += (page := query(SQL.format(n=PAGE, o=len(rows))))
    if len(page) < PAGE:
        break
rows = sorted((r for r in rows if r["a_au"] and r["M_deg"]), key=lambda r: r["designation"])  # drops orbitless comets
f = lambda k: np.array([float(r[k]) for r in rows])
a, e, i, q, H = f("a_au"), f("e"), f("i_deg"), f("q_au"), f("H")
M = (f("M_deg") + np.degrees(0.01720209895) * a**-1.5 * (EPOCH - f("epoch_mjd"))) % 360  # move every orbit to one common epoch
disc = np.rint(np.array([np.datetime64(r["disc_obstime"], "m") for r in rows]).astype(int) / 1440) + 40587 - D0  # nearest MJD: one date per Chilean night
# 0 NEO, 1 Mars-crosser, 2 main belt, 3 Hilda, 6 between Hildas and Trojans, 4 Trojan, 5 Centaur, 7 TNO
cls = np.select([q < 1.3, q < 1.666, a < 3.7, a < 4.2, a < 5.05, a < 5.35, a < 30], [0, 1, 2, 3, 6, 4, 5], 7)

u = lambda x, hi, dt: np.clip(np.rint(x), 0, hi).astype(dt).tobytes()
blob = b"".join([u((np.log10(a) + 0.1) / 3.6 * 65535, 65535, "<u2"), u(e * 65535, 65535, "<u2"), u(i * 2, 255, "u1"),
                 u(f("node_deg") / 360 * 256 % 256, 255, "u1"), u(f("argperi_deg") / 360 * 256 % 256, 255, "u1"),
                 u(M / 360 * 65536 % 65536, 65535, "<u2"), u((H - 4) * 10, 255, "u1"), cls.astype("u1").tobytes(),
                 u(disc, 65535, "<u2")])
b64 = lambda b: base64.b64encode(gzip.compress(b, 9, mtime=0)).decode()
B64, NAMES = b64(blob), b64("\n".join(r["designation"] for r in rows).encode())

here = Path(__file__).parent / "index.html"
s = re.sub(r'const B64 = "[^"]*";', f'const B64 = "{B64}";', here.read_text(), count=1)
here.write_text(re.sub(r'const NAMES_B64 = "[^"]*";', f'const NAMES_B64 = "{NAMES}";', s, count=1))
if len(sys.argv) > 1:
    (Path(sys.argv[1]) / "assets/x05-data.js").write_text(f'window.X05_B64="{B64}";\n')
print(f"{len(rows):,} objects, disc {disc.min() + D0}-{disc.max() + D0} MJD, classes {np.bincount(cls, minlength=8)}")
