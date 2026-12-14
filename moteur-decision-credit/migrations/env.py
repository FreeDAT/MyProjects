from alembic import context
from sqlalchemy import create_engine

from moteur import config
from moteur.db import Base

url = context.config.attributes.get("url") or config.BASE_URL


def run_migrations_offline():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    moteur = create_engine(url)
    with moteur.connect() as connexion:
        context.configure(connection=connexion, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
