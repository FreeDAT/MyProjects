import io, requests
import pandas as pd
d = requests.get("https://www.data.gouv.fr/api/1/datasets/panorama-des-grands-projets-numeriques-de-letat/", timeout=60).json()
for res in d["resources"]:
    if res["format"].lower() not in ("xlsx", "csv") : continue
    c = requests.get(res["url"], timeout=120).content
    try:
        if res["format"].lower() == "csv":
            df = pd.read_csv(io.BytesIO(c), sep=None, engine="python", encoding="latin-1")
        else:
            x = pd.read_excel(io.BytesIO(c), sheet_name=None)
            print("SHEETS", list(x.keys()))
            df = list(x.values())[0]
    except Exception as e:
        print("ERR", res["title"], e); continue
    print("===", res["title"], df.shape)
    print("COLS", [str(c)[:60] for c in df.columns])
    r = df.iloc[min(3, len(df)-1)].to_dict()
    print("ROW", {str(k)[:40]: str(v)[:80] for k, v in r.items()})
