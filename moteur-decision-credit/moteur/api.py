"""API du moteur de décision.

Lancement : uvicorn moteur.api:app        (après `alembic upgrade head`)
Documentation interactive : /docs
"""
from __future__ import annotations

import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from sqlalchemy import func, select

from . import config
from .db import Artefact, Decision, Rejeu, fabrique
from .decision import decider
from .politique import Politique
from .schemas import Demande, RejeuReponse, Reponse, SimulationDemande
from .scorecard import Grille


class Etat:
    grille: Grille
    politique: Politique
    Session = None


etat = Etat()


def charger_politique(chemin: Path) -> Politique:
    return Politique(yaml.safe_load(Path(chemin).read_text()))


def enregistrer_artefact(session, objet, type_: str) -> None:
    if session.get(Artefact, objet.empreinte) is None:
        session.add(Artefact(empreinte=objet.empreinte, type=type_, version=objet.version, contenu=objet.contenu))


def demarrer(url: str | None = None, grille: Path | None = None, politique: Path | None = None) -> None:
    _, etat.Session = fabrique(url or config.BASE_URL)
    etat.grille = Grille(json.loads(Path(grille or config.GRILLE).read_text()))
    etat.politique = charger_politique(politique or config.POLITIQUE)
    with etat.Session.begin() as s:
        enregistrer_artefact(s, etat.grille, "grille")
        enregistrer_artefact(s, etat.politique, "politique")


@asynccontextmanager
async def cycle(app_):
    if etat.Session is None:
        demarrer()
    yield


app = FastAPI(title="Moteur de décision de crédit", version="1.0",
              description="Décisions explicables (grille de score + politique versionnée), journalisées et rejouables.", lifespan=cycle)


def role(*permis: str):
    def verifier(x_cle_api: str = Header(..., alias="X-Cle-API")) -> str:
        for r in permis:
            if hmac.compare_digest(x_cle_api.encode(), config.CLES[r].encode()):
                return r
        raise HTTPException(401, "Clé d'API absente ou sans ce droit")
    return verifier


def vers_reponse(d: Decision) -> Reponse:
    r = d.resultat
    return Reponse(id=d.id, cree_le=d.cree_le.isoformat(), issue=d.issue, score=d.score, probabilite_defaut=d.probabilite_defaut,
                   motifs=r["motifs"], regles=r["regles"], contributions=r["contributions"], grille=r["grille"],
                   politique=r["politique"], duree_ms=d.duree_ms)


@app.get("/sante", summary="État du service et versions en service")
def sante():
    with etat.Session() as s:
        s.execute(select(1))
    return {"statut": "ok", "grille": etat.grille.version, "politique": etat.politique.version}


@app.post("/decisions", response_model=Reponse, status_code=201, summary="Décider d'une demande de crédit")
def creer(demande: Demande, _: str = Depends(role("decision"))):
    t0 = time.perf_counter()
    entree = demande.model_dump(exclude={"reference_client"})
    try:
        res = decider(entree, etat.grille, etat.politique)
    except ValueError as e:
        raise HTTPException(422, str(e))
    d = Decision(id=str(uuid.uuid4()), reference_client=demande.reference_client, demande=entree, resultat=res, issue=res["issue"],
                 score=res["score"], probabilite_defaut=res["probabilite_defaut"], grille=etat.grille.empreinte,
                 politique=etat.politique.empreinte, duree_ms=0.0)
    d.duree_ms = round((time.perf_counter() - t0) * 1000, 3)
    with etat.Session.begin() as s:
        s.add(d)
    return vers_reponse(d)


@app.get("/decisions/{id_}", response_model=Reponse, summary="Lire une décision du journal")
def lire(id_: str, _: str = Depends(role("audit"))):
    with etat.Session() as s:
        d = s.get(Decision, id_)
        if d is None:
            raise HTTPException(404, "Décision inconnue")
        return vers_reponse(d)


@app.get("/decisions", summary="Lister et filtrer le journal")
def lister(issue: str | None = None, reference_client: str | None = None, limite: int = Query(50, ge=1, le=500),
           _: str = Depends(role("audit"))):
    q = select(Decision).order_by(Decision.cree_le.desc()).limit(limite)
    if issue:
        q = q.where(Decision.issue == issue)
    if reference_client:
        q = q.where(Decision.reference_client == reference_client)
    with etat.Session() as s:
        return [{"id": d.id, "cree_le": d.cree_le.isoformat(), "issue": d.issue, "score": d.score,
                 "probabilite_defaut": d.probabilite_defaut, "reference_client": d.reference_client} for d in s.scalars(q)]


def differences(a: dict, b: dict) -> list[str]:
    out = [f"{k} : {a.get(k)} → {b.get(k)}" for k in ("issue", "score", "probabilite_defaut") if a.get(k) != b.get(k)]
    ra, rb = {r["code"] for r in a["regles"]}, {r["code"] for r in b["regles"]}
    if ra != rb:
        out.append(f"règles : {sorted(ra)} → {sorted(rb)}")
    return out


@app.post("/decisions/{id_}/rejeu", response_model=RejeuReponse, summary="Rejouer une décision")
def rejouer(id_: str, mode: str = Query("memes_artefacts", pattern="^(memes_artefacts|artefacts_actuels)$"),
            _: str = Depends(role("audit"))):
    """Recalcule une décision. `memes_artefacts` : avec la grille et la politique d'origine, lues dans la base
    (preuve de reproductibilité). `artefacts_actuels` : avec les versions en service (analyse d'impact)."""
    with etat.Session.begin() as s:
        d = s.get(Decision, id_)
        if d is None:
            raise HTTPException(404, "Décision inconnue")
        if mode == "memes_artefacts":
            g, p = Grille(s.get(Artefact, d.grille).contenu), Politique(s.get(Artefact, d.politique).contenu)
        else:
            g, p = etat.grille, etat.politique
        res = decider(d.demande, g, p)
        ecarts = differences(d.resultat, res)
        s.add(Rejeu(decision_id=d.id, grille=g.empreinte, politique=p.empreinte, identique=not ecarts, resultat=res))
        return RejeuReponse(decision_id=d.id, identique=not ecarts, mode=mode, issue_origine=d.issue, issue_rejeu=res["issue"],
                            differences=ecarts, resultat=res)


@app.post("/simulations", summary="Simuler une politique candidate sur le journal")
def simuler(req: SimulationDemande, _: str = Depends(role("audit"))):
    """Rejoue les décisions journalisées avec une politique candidate (même grille) : matrice de bascule."""
    chemin = config.ROOT / "politiques" / f"{req.politique_candidate}.yml"
    if not chemin.exists() or not chemin.resolve().is_relative_to((config.ROOT / "politiques").resolve()):
        raise HTTPException(404, "Politique inconnue")
    cand = charger_politique(chemin)
    q = select(Decision).order_by(Decision.cree_le.desc()).limit(req.limite)
    if req.depuis:
        q = q.where(Decision.cree_le >= req.depuis)
    matrice: dict[str, dict[str, int]] = {}
    regles: dict[str, int] = {}
    with etat.Session.begin() as s:
        enregistrer_artefact(s, cand, "politique")
        cache: dict[str, Grille] = {}
        n = 0
        for d in s.scalars(q):
            g = cache.setdefault(d.grille, Grille(s.get(Artefact, d.grille).contenu))
            res = decider(d.demande, g, cand)
            matrice.setdefault(d.issue, {}).setdefault(res["issue"], 0)
            matrice[d.issue][res["issue"]] += 1
            for r in res["regles"]:
                regles[r["code"]] = regles.get(r["code"], 0) + 1
            n += 1
    bascules = sum(v for a, l in matrice.items() for b, v in l.items() if a != b)
    return {"politique_candidate": cand.version, "decisions": n, "bascules": bascules, "matrice": matrice, "regles_declenchees": regles}


@app.get("/statistiques", summary="Volumes, latences, rejeux")
def statistiques(_: str = Depends(role("audit"))):
    with etat.Session() as s:
        par_issue = dict(s.execute(select(Decision.issue, func.count()).group_by(Decision.issue)).all())
        durees = sorted(x for (x,) in s.execute(select(Decision.duree_ms)))
        rejeux = dict(s.execute(select(Rejeu.identique, func.count()).group_by(Rejeu.identique)).all())
    q = lambda p: durees[min(len(durees) - 1, int(p * len(durees)))] if durees else None  # noqa: E731
    return {"decisions": sum(par_issue.values()), "par_issue": par_issue, "duree_ms_p50": q(.5), "duree_ms_p95": q(.95),
            "rejeux_identiques": rejeux.get(True, 0), "rejeux_differents": rejeux.get(False, 0)}


@app.get("/artefacts", summary="Grilles et politiques enregistrées")
def artefacts(_: str = Depends(role("audit"))):
    with etat.Session() as s:
        return [{"empreinte": a.empreinte, "type": a.type, "version": a.version, "cree_le": a.cree_le.isoformat()}
                for a in s.scalars(select(Artefact).order_by(Artefact.cree_le))]
