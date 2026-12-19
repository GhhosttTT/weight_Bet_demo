"""后台管理接口数据结构。"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.check_in import ReviewStatus
from app.models.dispute import DisputeStatus


class AdminDisputeUpdate(BaseModel):
    status: DisputeStatus
    admin_notes: Optional[str] = Field(None, max_length=2000)


class AdminDisputeRefund(BaseModel):
    amount: float = Field(gt=0, le=100000000)
    reason: str = Field(min_length=10, max_length=1000)
    method: str = Field(default="balance_credit", pattern="^(balance_credit|stripe_original)$")
    source_transaction_id: Optional[str] = Field(None, min_length=1, max_length=36)


class AdminCheckInReview(BaseModel):
    review_status: ReviewStatus
    review_comment: Optional[str] = Field(None, max_length=500)


class AdminUserRow(BaseModel):
    id: str
    email: str
    nickname: str
    role: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
