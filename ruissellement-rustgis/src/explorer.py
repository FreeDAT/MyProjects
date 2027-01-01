"""Liste les outils GeoLibre disponibles dans RustGIS (hydrologie, relief) et leurs paramètres."""

import json

import rustgis

s = rustgis.Session()
print(s.run("gp.installGeolibre"))
outils = s.tools()
print(len(outils), "outils")
mots = ("fill", "breach", "depress", "sink", "flow", "d8", "accum", "watershed", "basin", "stream", "wetness", "twi", "slope", "hand", "elevation_above", "storage", "pour", "catchment")
retenus = [o for o in outils if any(m in (o["id"] + " " + o.get("name", "")).lower() for m in mots)]
for o in retenus:
    d = s.describe(o["id"])
    print(json.dumps({"id": o["id"], "name": o.get("name"), "params": [(p["name"], str(p.get("kind")), p.get("default")) for p in d["params"]]}, ensure_ascii=False))
