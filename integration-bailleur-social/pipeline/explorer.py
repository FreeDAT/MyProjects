"""Exploration de l'API DiDo (SDES) pour le RPLS : millésimes, colonnes, filtre départemental."""
import io
import json
import requests

BASE = "https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1"
DATASET = "6390f7cb84f0679b04942fc2"
RID = "f3c2f2cb-8fb1-40fd-8733-964247744c9a"

d = requests.get(f"{BASE}/datasets/{DATASET}", timeout=60).json()
f = d["datafiles"][0]
print("MILLESIMES", [(m.get("millesime"), m.get("rows")) for m in f["millesimes"]])
print("KEYS", list(f["millesimes"][0].keys()))
for path in (f"/datafiles/{RID}", f"/datafiles/{RID}/millesimes/2024-01/columns", f"/datafiles/{RID}/columns"):
    r = requests.get(BASE + path, params={"millesime": "2024-01"}, timeout=60)
    print("TRY", path, r.status_code, r.text[:300].replace("\n", " "))
for params in ({"DEP_CODE": "eq:13"}, {"DEP_CODE": "13"}):
    p = {"millesime": "2024-01", "withColumnName": "true", "withColumnDescription": "true", "withColumnUnit": "false", **params}
    s = requests.get(f"{BASE}/datafiles/{RID}/csv", params=p, stream=True, timeout=300)
    n = 0
    for i, line in enumerate(s.iter_lines()):
        if i < 2:
            print("LINE", i, line.decode("utf-8", "replace")[:6000])
        n += 1
        if n > 400000:
            break
    print("PARAMS", params, s.status_code, "lignes", n)
dico = requests.get("https://data.statistiques.developpement-durable.gouv.fr/dido/api/files/c6a10559-a936-4bee-9be0-a2fc7d36e18e", timeout=60)
print("DICO", dico.status_code, dico.headers.get("content-type"), dico.headers.get("content-disposition"), len(dico.content))
if "pdf" not in (dico.headers.get("content-type") or ""):
    try:
        import pandas as pd
        x = pd.read_excel(io.BytesIO(dico.content), sheet_name=None)
        for k, v in x.items():
            print("SHEET", k)
            print(v.to_string(max_colwidth=90)[:12000])
    except Exception as e:
        print("XLS?", e, dico.content[:300])
else:
    open("dico.pdf", "wb").write(dico.content)
    import subprocess
    print(subprocess.run(["pdftotext", "-layout", "dico.pdf", "-"], capture_output=True, text=True).stdout[:15000])
