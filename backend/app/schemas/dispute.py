"""
争议相关的 Pydantic 模式
"""
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional
from datetime import datetime
from app.models.dispute import DisputeStatus


class DisputeCreate(BaseModel):
    """创建争议请求"""
    reason: str = Field(..., min_length=10, max_length=500, description="争议原因")
    description: Optional[str] = Field(None, max_length=2000, description="详细描述")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 10:
            raise ValueError("争议原因至少需要 10 个有效字符")
        return normalized


class DisputeResponse(BaseModel):
    """争议响应"""
    id: str
    settlement_id: str
    user_id: str
    reason: str
    description: Optional[str]
    status: DisputeStatus
    admin_notes: Optional[str]
    resolved_by: Optional[str]
    resolved_at: Optional[datetime]
    review_due_at: Optional[datetime] = None
    refund_amount: Optional[float] = None
    refund_transaction_id: Optional[str] = None
    refund_method: Optional[str] = None
    external_refund_id: Optional[str] = None
    refund_status: Optional[str] = None
    refunded_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    
    model_config = ConfigDict(from_attributes=True)


class DisputeUpdate(BaseModel):
    """更新争议状态 (管理员使用)"""
    status: DisputeStatus
    admin_notes: Optional[str] = Field(None, max_length=2000, description="管理员备注")
