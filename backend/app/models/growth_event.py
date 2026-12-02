"""用户增长事件：记录分享、落地页访问和关键转化节点。"""
from sqlalchemy import Column, String, DateTime, ForeignKey, Index
from sqlalchemy.sql import func
from app.database import Base
from app.models.audit_log import JSONText


class GrowthEvent(Base):
    __tablename__ = "growth_events"

    id = Column(String(36), primary_key=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    event_name = Column(String(50), nullable=False, index=True)
    source = Column(String(50), nullable=True, index=True)
    campaign = Column(String(100), nullable=True, index=True)
    referral_code = Column(String(100), nullable=True, index=True)
    anonymous_id = Column(String(100), nullable=True, index=True)
    # 只给需要一次性计数的事件写入；为空时保留普通事件的多次记录能力。
    idempotency_key = Column(String(255), nullable=True, unique=True, index=True)
    event_metadata = Column("metadata", JSONText, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("ix_growth_events_funnel", "event_name", "source", "created_at"),
    )


def add_growth_event_once(db, *, idempotency_key: str, **values):
    """以数据库冲突策略写入一次性增长事件，兼容 SQLite 与 PostgreSQL。"""
    values["idempotency_key"] = idempotency_key
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    elif dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        event = GrowthEvent(**values)
        db.add(event)
        return event
    statement = insert(GrowthEvent).values(**values).on_conflict_do_nothing(
        index_elements=[GrowthEvent.idempotency_key]
    )
    db.execute(statement)
    return db.query(GrowthEvent).filter(
        GrowthEvent.idempotency_key == idempotency_key
    ).first()
