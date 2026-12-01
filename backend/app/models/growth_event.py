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
    event_metadata = Column("metadata", JSONText, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("ix_growth_events_funnel", "event_name", "source", "created_at"),
    )
