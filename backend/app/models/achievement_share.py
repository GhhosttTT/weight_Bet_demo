"""结算成果分享授权。每个参与者单独授权，使用不可猜测的分享令牌。"""
from sqlalchemy import Column, String, DateTime, ForeignKey, Boolean, UniqueConstraint, Index
from sqlalchemy.sql import func
from app.database import Base


class AchievementShare(Base):
    __tablename__ = "achievement_shares"

    id = Column(String(36), primary_key=True, index=True)
    plan_id = Column(String(36), ForeignKey("betting_plans.id"), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    share_token = Column(String(64), unique=True, nullable=False, index=True)
    # metric: 展示具体减重数值；completion: 只展示已完成，降低健康数据外泄风险。
    display_mode = Column(String(20), default="metric", server_default="metric", nullable=False)
    enabled = Column(Boolean, default=True, server_default="1", nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("plan_id", "user_id", name="uq_achievement_share_plan_user"),
        Index("ix_achievement_shares_plan_user", "plan_id", "user_id"),
    )
