"""Exploration du catalogue DiDo (SDES) pour le RPLS : fichiers, millésimes, colonnes."""
import json
import requests

BASE = "https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1"
DATASET = "6390f7cb84f0679b04942fc2"

r = requests.get(f"{BASE}/datasets/{DATASET}", timeout=60)
print(r.status_code)
d = r.json()
print(json.dumps({k: v for k, v in d.items() if k not in ("datafiles", "attachments")}, ensure_ascii=False)[:1500])
for f in d.get("datafiles", []):
    print("DATAFILE", f.get("rid"), f.get("title"), [m.get("millesime") for m in f.get("millesimes", [])][-3:])
for a in d.get("attachments", []):
    print("ATTACH", a.get("rid"), a.get("title"), a.get("url"))
for f in d.get("datafiles", [])[:3]:
    rid = f["rid"]
    mil = f["millesimes"][-1]["millesime"]
    m = requests.get(f"{BASE}/datafiles/{rid}/millesimes/{mil}", timeout=60)
    print("META", rid, mil, m.status_code)
    try:
        j = m.json()
        for c in j.get("columns", []):
            print("  COL", c.get("name"), "|", c.get("type"), "|", (c.get("description") or "")[:110])
        print("  ROWS", j.get("rows"))
    except Exception as e:
        print(m.text[:800])
    s = requests.get(f"{BASE}/datafiles/{rid}/csv", params={"millesime": mil, "withColumnName": "true", "withColumnDescription": "false", "withColumnUnit": "false"}, stream=True, timeout=120)
    print("CSV", s.status_code, s.headers.get("content-type"))
    for i, line in enumerate(s.iter_lines()):
        print("  ", line.decode("utf-8", "replace")[:600])
        if i >= 3:
            break
