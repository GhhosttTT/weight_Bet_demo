from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
import sys
from pathlib import Path

# Add the parent directory to the path so we can import app
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import Base
from app.models import user, betting_plan, balance, transaction, check_in, settlement, badge, comment, dispute, audit_log, device_token, invitation, refresh_token, platform_ledger, auth_handoff, notification_delivery

target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    from app.config import settings
    url = settings.DATABASE_URL
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    from app.config import settings
    from sqlalchemy import create_engine
    
    # Use DATABASE_URL from settings instead of alembic.ini
    connectable = create_engine(
        settings.DATABASE_URL,
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        # 历史链从 001 开始时默认业务表已经存在，空库直接升级会在
        # invitations 外键和 betting_plans 字段处失败。空库使用当前完整
        # metadata 建立初始结构，再记录当前 head；已有库仍按历史迁移顺序升级。
        if not inspect(connection).get_table_names():
            Base.metadata.create_all(bind=connection)
            # create_all bootstraps the current schema, so record the current
            # Alembic head explicitly. Calling MigrationContext.stamp alone
            # here can be rolled back when the outer connection closes.
            heads = ScriptDirectory.from_config(config).get_heads()
            connection.execute(text(
                "CREATE TABLE alembic_version ("
                "version_num VARCHAR(32) NOT NULL, "
                "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
            ))
            for head in heads:
                connection.execute(
                    text("INSERT INTO alembic_version (version_num) VALUES (:version)"),
                    {"version": head},
                )
            connection.commit()
            return
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()
        # SQLAlchemy 2.x connections use an explicit transaction. Without an
        # explicit commit here, the schema changes may be visible in-process
        # but alembic_version is rolled back when the connection closes.
        connection.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
