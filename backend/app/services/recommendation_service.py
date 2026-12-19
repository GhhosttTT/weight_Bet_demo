"""
推荐服务 - 调用模型侧获取个性化推荐
"""
import json
import re
from urllib.parse import urlsplit
import httpx
from typing import Optional, List
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import desc
from fastapi import HTTPException, status
from app.models.user import User
from app.models.check_in import CheckIn
from app.schemas.recommendation import (
    UserProfileForRecommendation,
    CheckInRecordForRecommendation,
    RecommendationRequest,
    RecommendationResponse,
    ExerciseRecommendation,
    DietRecommendation
)
from app.config import settings
from app.redis_client import get_redis
from app.logger import get_logger

logger = get_logger()


class RecommendationService:
    """推荐服务类"""
    
    def __init__(self):
        self.redis = get_redis()
        self.model_url = settings.RECOMMENDATION_MODEL_URL
        self.cache_ttl = 3600
    
    def _get_cache_key(self, user_id: str) -> str:
        return f"recommendation:{user_id}"
    
    def _get_user_initial_weight(self, db: Session, user_id: str) -> Optional[float]:
        try:
            first_check_in = db.query(CheckIn)\
                .filter(CheckIn.user_id == user_id)\
                .order_by(CheckIn.check_in_date)\
                .first()
            return first_check_in.weight if first_check_in else None
        except Exception as e:
            logger.error("Error getting initial weight: {}", e)
            return None
    
    def _get_user_check_in_records(self, db: Session, user_id: str, limit: int = 30) -> List[CheckInRecordForRecommendation]:
        try:
            check_ins = db.query(CheckIn)\
                .filter(CheckIn.user_id == user_id)\
                .order_by(desc(CheckIn.check_in_date))\
                .limit(limit)\
                .all()
            
            return [
                CheckInRecordForRecommendation(
                    check_in_date=check_in.check_in_date,
                    weight=check_in.weight,
                    note=check_in.note
                )
                for check_in in check_ins
            ]
        except Exception as e:
            logger.error("Error getting check-in records: {}", e)
            return []
    
    def _build_recommendation_request(
        self, 
        db: Session, 
        user_id: str, 
        request_type: str
    ) -> RecommendationRequest:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="用户不存在"
            )
        
        initial_weight = self._get_user_initial_weight(db, user_id)
        
        user_profile = UserProfileForRecommendation(
            user_id=user_id,
            age=user.age,
            gender=user.gender.value if hasattr(user.gender, 'value') else str(user.gender),
            height=user.height,
            current_weight=user.current_weight,
            target_weight=user.target_weight,
            initial_weight=initial_weight
        )
        
        check_in_records = self._get_user_check_in_records(db, user_id)
        
        return RecommendationRequest(
            user_profile=user_profile,
            check_in_records=check_in_records,
            request_type=request_type
        )
    
    async def _call_model_service(self, request: RecommendationRequest) -> RecommendationResponse:
        try:
            # The original local Qwen setup runs llama.cpp's OpenAI-compatible
            # server instead of exposing the old /api/recommend contract.
            # Keep the legacy contract first, then adapt to Qwen locally.
            url = f"{self.model_url}/api/recommend"
            
            # Keep local health data off environment-configured HTTP proxies.
            local = urlsplit(self.model_url).hostname in {"localhost", "127.0.0.1", "::1"}
            async with httpx.AsyncClient(timeout=90.0, trust_env=not local) as client:
                response = await client.post(
                    url,
                    content=request.model_dump_json(),
                    headers={"Content-Type": "application/json"}
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return RecommendationResponse(**data)
                if response.status_code == 404:
                    return await self._call_local_qwen(client, request)
                else:
                    logger.warning(
                        "Model service returned error: status={}",
                        response.status_code
                    )
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="推荐服务暂时不可用"
                    )
                    
        except httpx.TimeoutException:
            logger.error("Model service timeout")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="推荐服务响应超时"
            )
        except httpx.ConnectError:
            logger.error("Model service connection error")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="无法连接到推荐服务"
            )
        except HTTPException:
            # Preserve the service-specific status (503/504) instead of
            # converting it into a misleading generic 500 error.
            raise
        except Exception as e:
            logger.error("Error calling model service: {}", e)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="推荐服务返回了无效响应"
            )

    async def _call_local_qwen(
        self,
        client: httpx.AsyncClient,
        request: RecommendationRequest,
    ) -> RecommendationResponse:
        """通过本机 llama.cpp 的 OpenAI 兼容接口调用 Qwen Coder。"""
        prompt = (
            "你是一个严谨的减重教练。根据用户资料和最近打卡记录，生成安全、可执行的今日运动和饮食建议。"
            "只返回一个合法 JSON 对象，不要 Markdown，不要额外解释。"
            "字段必须包含：success、exercise_recommendations、diet_recommendations、"
            "daily_calories_target、water_intake_target、sleep_target、tips。"
            "exercise_recommendations 最多2项，每项包含 type、duration、intensity、description；"
            "diet_recommendations 最多3项，每项包含 meal_type、food_items、calories、tips。"
            "保持内容简洁，避免长篇解释。\n\n"
            f"输入数据：{request.model_dump_json()}"
        )
        response = await client.post(
            f"{self.model_url}/v1/chat/completions",
            json={
                "messages": [
                    {"role": "system", "content": "你只输出符合要求的 JSON。"},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 640,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "weight_loss_recommendation",
                        "strict": True,
                        "schema": {
                            "type": "object",
                            "properties": {
                                "success": {"type": "boolean"},
                                "exercise_recommendations": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "type": {"type": "string"},
                                            "duration": {"type": "integer"},
                                            "intensity": {"type": "string"},
                                            "description": {"type": "string"},
                                        },
                                        "required": ["type", "duration", "intensity", "description"],
                                        "additionalProperties": False,
                                    },
                                },
                                "diet_recommendations": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "meal_type": {"type": "string"},
                                            "food_items": {"type": "array", "items": {"type": "string"}},
                                            "calories": {"type": "integer"},
                                            "tips": {"type": "string"},
                                        },
                                        "required": ["meal_type", "food_items", "calories", "tips"],
                                        "additionalProperties": False,
                                    },
                                },
                                "daily_calories_target": {"type": "integer"},
                                "water_intake_target": {"type": "integer"},
                                "sleep_target": {"type": "integer"},
                                "tips": {"type": "string"},
                            },
                            "required": [
                                "success", "exercise_recommendations", "diet_recommendations",
                                "daily_calories_target", "water_intake_target", "sleep_target", "tips",
                            ],
                            "additionalProperties": False,
                        },
                    },
                },
            },
            headers={"Content-Type": "application/json"},
        )
        if response.status_code != 200:
            logger.warning("Local Qwen returned error: status={}", response.status_code)
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="本地 Qwen 模型暂时不可用")

        payload = response.json()
        content = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if not match:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="本地 Qwen 返回格式无效")
        try:
            data = json.loads(match.group(0))
            # Qwen may keep the unit in a human-readable numeric field even
            # when the JSON shape is correct (for example, "30 minutes").
            # Normalize those values at the adapter boundary so the public
            # API remains strongly typed.
            for item in data.get("exercise_recommendations", []):
                item["duration"] = self._first_number(item.get("duration"), default=0)
            data["daily_calories_target"] = self._first_number(
                data.get("daily_calories_target"), default=None
            )
            water = self._first_number(data.get("water_intake_target"), default=None)
            if isinstance(data.get("water_intake_target"), str) and "l" in data["water_intake_target"].lower():
                water = water * 1000 if water is not None else None
            data["water_intake_target"] = water
            sleep_value = data.get("sleep_target")
            sleep_numbers = re.findall(r"\d+(?:\.\d+)?", str(sleep_value)) if sleep_value is not None else []
            data["sleep_target"] = round(sum(float(v) for v in sleep_numbers) / len(sleep_numbers)) if sleep_numbers else None
            for item in data.get("diet_recommendations", []):
                item["calories"] = self._first_number(item.get("calories"), default=None)
            return RecommendationResponse.model_validate(data)
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("Local Qwen returned invalid JSON: {}", exc)
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="本地 Qwen 返回格式无效") from exc

    @staticmethod
    def _first_number(value, default=None):
        if isinstance(value, (int, float)):
            return int(value)
        numbers = re.findall(r"\d+(?:\.\d+)?", str(value)) if value is not None else []
        return int(float(numbers[0])) if numbers else default
    
    def _get_cached_recommendation(self, user_id: str) -> Optional[RecommendationResponse]:
        try:
            key = self._get_cache_key(user_id)
            data = self.redis.get(key)
            if data:
                return RecommendationResponse.model_validate_json(data)
            return None
        except Exception as e:
            logger.error("Error getting cached recommendation: {}", e)
            return None
    
    def _cache_recommendation(self, user_id: str, recommendation: RecommendationResponse):
        try:
            key = self._get_cache_key(user_id)
            self.redis.setex(
                key,
                self.cache_ttl,
                recommendation.model_dump_json()
            )
        except Exception as e:
            logger.error("Error caching recommendation: {}", e)
    
    def _invalidate_cache(self, user_id: str):
        try:
            key = self._get_cache_key(user_id)
            self.redis.delete(key)
        except Exception as e:
            logger.error("Error invalidating cache: {}", e)
    
    async def get_recommendation(
        self,
        db: Session,
        user_id: str,
        request_type: str = "login",
        use_cache: bool = True
    ) -> RecommendationResponse:
        if use_cache:
            cached = self._get_cached_recommendation(user_id)
            if cached:
                logger.info("Returning cached recommendation for user: {}", user_id)
                return cached
        
        request = self._build_recommendation_request(db, user_id, request_type)
        
        logger.info("Calling model service for user: {}, type: {}", user_id, request_type)
        recommendation = await self._call_model_service(request)
        
        self._cache_recommendation(user_id, recommendation)
        
        logger.info("Recommendation generated for user: {}", user_id)
        return recommendation
    
    async def refresh_recommendation(
        self,
        db: Session,
        user_id: str
    ) -> RecommendationResponse:
        return await self.get_recommendation(
            db=db,
            user_id=user_id,
            request_type="check_in",
            use_cache=False
        )


recommendation_service = RecommendationService()
