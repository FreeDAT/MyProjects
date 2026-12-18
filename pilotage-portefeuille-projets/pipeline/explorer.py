import io, json, requests
import pandas as pd
for slug in ["panorama-des-grands-projets-numeriques-de-letat", "panorama-des-grands-projets-si-de-letat-1"]:
    r = requests.get(f"https://www.data.gouv.fr/api/1/datasets/{slug}/", timeout=60)
    print("DATASET", slug, r.status_code)
    if r.status_code != 200: continue
    d = r.json(); print(d.get("title"), d.get("last_update"))
    for res in d.get("resources", []):
        print(" RES", res.get("title"), res.get("format"), res.get("filesize"), res.get("last_modified"), res.get("url"))
    for res in d.get("resources", [])[:30]:
        if (res.get("format") or "").lower() in ("csv", "xlsx", "xls"):
            try:
                c = requests.get(res["url"], timeout=120).content
                df = pd.read_csv(io.BytesIO(c), sep=None, engine="python", encoding_errors="replace") if res["format"].lower()=="csv" else pd.read_excel(io.BytesIO(c))
                print("  ===", res.get("title"), df.shape); print(df.head(3).T.to_string()[:4000])
            except Exception as e:
                print("  ERR", e)
