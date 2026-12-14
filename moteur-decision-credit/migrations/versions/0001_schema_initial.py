"""Schéma initial : artefacts versionnés, journal des décisions, rejeux.

Révision : 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "artefacts",
        sa.Column("empreinte", sa.String(64), primary_key=True),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("version", sa.String(50), nullable=False),
        sa.Column("contenu", sa.JSON, nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("cree_le", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reference_client", sa.String(100)),
        sa.Column("demande", sa.JSON, nullable=False),
        sa.Column("resultat", sa.JSON, nullable=False),
        sa.Column("issue", sa.String(10), nullable=False),
        sa.Column("score", sa.Float, nullable=False),
        sa.Column("probabilite_defaut", sa.Float, nullable=False),
        sa.Column("grille", sa.String(64), sa.ForeignKey("artefacts.empreinte"), nullable=False),
        sa.Column("politique", sa.String(64), sa.ForeignKey("artefacts.empreinte"), nullable=False),
        sa.Column("duree_ms", sa.Float, nullable=False),
    )
    op.create_index("ix_decisions_cree_le", "decisions", ["cree_le"])
    op.create_index("ix_decisions_issue", "decisions", ["issue"])
    op.create_index("ix_decisions_reference_client", "decisions", ["reference_client"])
    op.create_table(
        "rejeux",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("decision_id", sa.String(36), sa.ForeignKey("decisions.id"), nullable=False),
        sa.Column("cree_le", sa.DateTime(timezone=True), nullable=False),
        sa.Column("grille", sa.String(64), sa.ForeignKey("artefacts.empreinte"), nullable=False),
        sa.Column("politique", sa.String(64), sa.ForeignKey("artefacts.empreinte"), nullable=False),
        sa.Column("identique", sa.Boolean, nullable=False),
        sa.Column("resultat", sa.JSON, nullable=False),
    )
    op.create_index("ix_rejeux_decision_id", "rejeux", ["decision_id"])


def downgrade():
    op.drop_table("rejeux")
    op.drop_table("decisions")
    op.drop_table("artefacts")
