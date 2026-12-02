# -*- coding: utf-8 -*-
"""Persistent delivery state for scheduled notifications."""
from sqlalchemy import Column, Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.sql import func

from app.database import Base


class NotificationDelivery(Base):
    """One scheduled notification attempt per user/plan/day/type."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "plan_id", "notification_type", "delivery_date",
            name="uq_notification_delivery_day",
        ),
    )

    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    plan_id = Column(String, ForeignKey("betting_plans.id"), nullable=False, index=True)
    notification_type = Column(String, nullable=False)
    delivery_date = Column(Date, nullable=False, index=True)
    status = Column(String, nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    failed_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(String, nullable=True)
