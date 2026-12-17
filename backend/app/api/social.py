# -*- coding: utf-8 -*-
"""
Social API Routes
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.middleware.auth import get_current_user
from app.models.user import User
from app.middleware.plan_access import require_plan_visibility
from app.services.social_service import SocialService
from app.schemas.social import (
    LeaderboardEntry,
    LeaderboardType,
    CommentRequest,
    CommentResponse,
    BadgeResponse
)
from app.logger import get_logger

logger = get_logger()

router = APIRouter()


@router.get(
    "/leaderboard/{leaderboard_type}",
    response_model=List[LeaderboardEntry],
    responses={403: {"description": "榜单暂未开放"}},
)
async def get_leaderboard(
    leaderboard_type: LeaderboardType,
    limit: int = Query(100, ge=1, le=100),
):
    """榜单尚未开放；不读取私有进度、用户数据或旧榜单缓存。"""
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="榜单暂未开放")


@router.post("/plans/{plan_id}/comments", response_model=CommentResponse)
async def create_comment(
    plan_id: str,
    request: CommentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Create a comment on a betting plan
    
    Args:
        plan_id: Plan ID
        request: Comment request
        db: Database session
        current_user: Current user
        
    Returns:
        CommentResponse: Comment response
    """
    require_plan_visibility(db, plan_id, current_user.id)
    return SocialService.create_comment(db, plan_id, current_user.id, request)


@router.get("/plans/{plan_id}/comments", response_model=List[CommentResponse])
async def get_comments(
    plan_id: str,
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get comments for a betting plan
    
    Args:
        plan_id: Plan ID
        limit: Number of comments to return
        db: Database session
        
    Returns:
        List[CommentResponse]: List of comments
    """
    require_plan_visibility(db, plan_id, current_user.id)
    return SocialService.get_comments(db, plan_id, limit)


@router.get("/users/{user_id}/badges", response_model=List[BadgeResponse])
async def get_user_badges(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """勋章只对获得它的本人可见。"""
    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="只能查看自己的勋章")
    return SocialService.get_user_badges(db, current_user.id)


@router.post("/users/{user_id}/check-badges")
async def check_and_award_badges(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Check and award badges to a user
    
    Args:
        user_id: User ID
        db: Database session
        current_user: Current user
        
    Returns:
        dict: Success message
    """
    # Only allow users to check their own badges
    if user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only check your own badges"
        )
    
    SocialService.check_and_award_badges(db, user_id)
    return {"message": "Badges checked and awarded"}
