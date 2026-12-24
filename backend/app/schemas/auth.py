"""
认证相关的 Pydantic 模式
"""
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    """登录请求"""
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    """注册请求"""
    email: EmailStr
    password: str = Field(..., min_length=8)
    nickname: str = Field(..., min_length=2, max_length=50)
    gender: str
    age: int = Field(..., ge=13, le=120)
    height: float = Field(..., ge=100.0, le=250.0)
    current_weight: float = Field(..., ge=30.0, le=300.0)
    referral_code: Optional[str] = Field(default=None, max_length=100)
    growth_source: Optional[str] = Field(default=None, max_length=50)
    growth_campaign: Optional[str] = Field(default=None, max_length=100)


class TokenResponse(BaseModel):
    """令牌响应"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AuthResult(BaseModel):
    """认证结果"""
    user_id: str
    email: str
    nickname: str
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshTokenRequest(BaseModel):
    """刷新令牌请求"""
    refresh_token: str


class HandoffRequest(BaseModel):
    invitation_token: str = Field(min_length=1, max_length=64)


class RedeemedHandoff(AuthResult):
    invitation_id: Optional[str] = None


class HandoffRedeemRequest(BaseModel):
    code: str = Field(..., min_length=32, max_length=128)


class HandoffResponse(BaseModel):
    handoff_url: str
    expires_in: int


class GoogleLoginRequest(BaseModel):
    """Google 登录请求"""
    id_token: str
    # Account management must never create a new identity or link one by email.
    existing_only: bool = False
    # 原生客户端必须提交与 Google 请求绑定的随机 nonce。
    nonce: str = Field(..., min_length=16, max_length=255)
    referral_code: Optional[str] = Field(default=None, max_length=100)
    growth_source: Optional[str] = Field(default=None, max_length=50)
    growth_campaign: Optional[str] = Field(default=None, max_length=100)
