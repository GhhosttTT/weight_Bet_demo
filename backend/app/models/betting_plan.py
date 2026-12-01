"""
对赌计划数据模型
"""
from sqlalchemy import Column, String, Float, Numeric, DateTime, Enum as SQLEnum, ForeignKey, Text, Boolean, Integer
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from app.database import Base


class PlanStatus(str, enum.Enum):
    """计划状态枚举"""
    PENDING = "pending"  # 等待对方接受
    WAITING_DOUBLE_CHECK = "waiting_double_check"  # 等待双方确认目标
    ACTIVE = "active"  # 进行中
    COMPLETED = "completed"  # 已完成
    CANCELLED = "cancelled"  # 已取消
    REJECTED = "rejected"  # 已拒绝
    EXPIRED = "expired"  # 已过期


class BettingPlan(Base):
    """对赌计划模型"""
    __tablename__ = "betting_plans"
    
    # 主键
    id = Column(String(36), primary_key=True, index=True)
    
    # 参与者
    creator_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    participant_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    
    # 计划状态
    status = Column(SQLEnum(PlanStatus), default=PlanStatus.PENDING, nullable=False, index=True)
    
    # 赌金
    bet_amount = Column(Numeric(12, 2, asdecimal=False), nullable=False)
    
    # 时间
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=False)
    
    # 描述
    description = Column(Text, nullable=True)
    
    # 创建者目标
    creator_initial_weight = Column(Float, nullable=False)
    creator_target_weight = Column(Float, nullable=False)
    creator_target_weight_loss = Column(Float, nullable=False)
    
    # 参与者目标
    participant_initial_weight = Column(Float, nullable=True)
    participant_target_weight = Column(Float, nullable=True)
    participant_target_weight_loss = Column(Float, nullable=True)
    
    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    
    # 放弃计划相关字段
    abandoned_by = Column(String(36), ForeignKey("users.id"), nullable=True)
    abandoned_at = Column(DateTime(timezone=True), nullable=True)
    expiry_checked_at = Column(DateTime(timezone=True), nullable=True)

    # 分享页使用的开关。默认关闭，避免任何计划在未明确同意时被公开展示。
    share_enabled = Column(Boolean, default=False, server_default="0", nullable=False)

    # 结算选择当前轮次，必须持久化，避免“不匹配后进入下一轮”只停留在响应中。
    settlement_round = Column(Integer, default=1, server_default="1", nullable=False)

    # 关系
    creator = relationship("User", foreign_keys=[creator_id])
    participant = relationship("User", foreign_keys=[participant_id])
    invitation = relationship("Invitation", back_populates="plan", uselist=False)
    
    def __repr__(self):
        return f"<BettingPlan(id={self.id}, status={self.status}, bet_amount={self.bet_amount})>"
