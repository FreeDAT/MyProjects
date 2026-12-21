"""Exploration temporaire des sources de trafic (retirée ensuite)."""
import io, zipfile, requests, csv, sys
R = "https://www.data.gouv.fr/api/1/datasets/r/"
def entetes(url, origin=True):
    h = {"Origin": "https://freedat.github.io"} if origin else {}
    r = requests.get(url, headers=h, timeout=120, allow_redirects=True)
    print("URL", url, "->", r.url, r.status_code, len(r.content))
    for k, v in r.headers.items():
        if k.lower().startswith("access-control") or k.lower() in ("content-type", "cache-control", "last-modified"):
            print("   ", k, v)
    for x in r.history:
        print("   redirection", x.status_code, x.headers.get("Location"), x.headers.get("Access-Control-Allow-Origin"))
    return r
r = entetes(R + "625048a9-9d8f-4a6b-a7bf-b62094fb2c2e")
print(r.text[:3000]); print("..."); 
import re
print("measurementSiteReference count", len(re.findall("measurementSiteReference", r.text)))
s = entetes(R + "501e1cee-2961-41dc-b229-d14ba96819a8")
lignes = s.content.decode("utf-8", "replace").splitlines()
print("\n".join(lignes[:5]))
print("lignes 13 / Marseille:", [l for l in lignes if "A7" in l[:200] or "A50" in l[:200] or "A55" in l[:200] or "A507" in l[:200]][:15])
t = entetes(R + "82673e5e-904f-41ae-8e1f-c64ff4095c1b")
print(t.text[:2500])
z = entetes(R + "665913c4-abac-4f53-a526-b62d7e2f3f25", origin=False)
try:
    zf = zipfile.ZipFile(io.BytesIO(z.content)); print(zf.namelist())
except Exception as e:
    print("zip", e)
c = requests.get(R + "12f21a08-5806-4b45-9054-f66612cffee1", timeout=300, stream=True)
tete = next(c.iter_content(4000)); print(tete.decode("utf-8", "replace")[:3000])
g = entetes(R + "ffdaa9ae-688e-43b1-abca-11afee4a4f4e", origin=False)
print(g.text[:1500])
