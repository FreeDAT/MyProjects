"""Schéma de la base : artefacts versionnés (grilles, politiques) et journal des décisions.

Les tables sont créées par les migrations Alembic (`migrations/`), pas par l'application.
Le journal est en ajout seul : une décision n'est jamais modifiée, un rejeu crée une ligne de rejeu.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


class Artefact(Base):
    __tablename__ = "artefacts"
    empreinte: Mapped[str] = mapped_column(String(64), primary_key=True)
    type: Mapped[str] = mapped_column(String(20))            # grille ou politique
    version: Mapped[str] = mapped_column(String(50))
    contenu: Mapped[dict] = mapped_column(JSON)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, index=True)
    reference_client: Mapped[str | None] = mapped_column(String(100), index=True)
    demande: Mapped[dict] = mapped_column(JSON)
    resultat: Mapped[dict] = mapped_column(JSON)
    issue: Mapped[str] = mapped_column(String(10), index=True)
    score: Mapped[float] = mapped_column(Float)
    probabilite_defaut: Mapped[float] = mapped_column(Float)
    grille: Mapped[str] = mapped_column(ForeignKey("artefacts.empreinte"))
    politique: Mapped[str] = mapped_column(ForeignKey("artefacts.empreinte"))
    duree_ms: Mapped[float] = mapped_column(Float)


class Rejeu(Base):
    __tablename__ = "rejeux"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.id"), index=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    grille: Mapped[str] = mapped_column(ForeignKey("artefacts.empreinte"))
    politique: Mapped[str] = mapped_column(ForeignKey("artefacts.empreinte"))
    identique: Mapped[bool]
    resultat: Mapped[dict] = mapped_column(JSON)


def fabrique(url: str):
    moteur = create_engine(url, pool_pre_ping=True)
    return moteur, sessionmaker(moteur, expire_on_commit=False)
