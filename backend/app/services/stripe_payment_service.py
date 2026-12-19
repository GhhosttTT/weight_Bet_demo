"""Stripe 充值编排：创建 PaymentIntent，并由 Webhook 最终入账。"""

from datetime import datetime
import uuid

try:
    import stripe
except ImportError:  # Demo 模式不应因为可选支付 SDK 缺失而无法启动。
    stripe = None
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.models.balance import Balance
from app.models.transaction import Transaction, TransactionStatus, TransactionType
from app.models.user import User
from app.models.growth_event import GrowthEvent, add_growth_event_once
from app.models.dispute import Dispute
from app.models.platform_ledger import PlatformLedgerEntry
from app.services.payment_service import PaymentService


class StripePaymentService:
    """把 Stripe 状态转换为本地待处理/完成/失败交易。"""

    @staticmethod
    def _require_stripe_mode() -> None:
        if settings.PAYMENT_PROVIDER.lower() != "stripe":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="真实支付尚未启用，请配置 PAYMENT_PROVIDER=stripe",
            )
        if not settings.STRIPE_SECRET_KEY or settings.STRIPE_SECRET_KEY.endswith("dummy"):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Stripe 密钥尚未配置",
            )
        if stripe is None:
            raise HTTPException(status_code=503, detail="Stripe SDK 未安装")

    @classmethod
    def create_charge_intent(
        cls, db: Session, user_id: str, amount: float, payment_method_id: Optional[str] = None,
        idempotency_key: Optional[str] = None
    ) -> dict:
        cls._require_stripe_mode()
        normalized = PaymentService._normalize_amount(amount)
        if normalized is None:
            raise HTTPException(status_code=400, detail="金额必须至少为 0.01")
        balance = db.query(Balance).filter(Balance.user_id == user_id).first()
        if not balance:
            raise HTTPException(status_code=404, detail="账户不存在")

        amount_float = float(normalized)
        transaction = None
        if idempotency_key:
            # 幂等键在 transactions 表中是全局唯一的。先做全局冲突检查，
            # 避免第二个用户复用同一键时落到数据库 IntegrityError/500。
            existing_key_transaction = db.query(Transaction).filter(
                Transaction.type == TransactionType.CHARGE,
                Transaction.idempotency_key == idempotency_key,
            ).with_for_update().first()
            if existing_key_transaction and existing_key_transaction.user_id != user_id:
                raise HTTPException(status_code=409, detail="幂等键已被其他用户使用")
            transaction = db.query(Transaction).filter(
                Transaction.user_id == user_id,
                Transaction.type == TransactionType.CHARGE,
                Transaction.idempotency_key == idempotency_key,
            ).with_for_update().first()
            if transaction and abs(transaction.amount - amount_float) > 0.000001:
                raise HTTPException(status_code=409, detail="幂等键已用于其他充值金额")
        if transaction is None:
            transaction = Transaction(
                id=str(uuid.uuid4()),
                user_id=user_id,
                type=TransactionType.CHARGE,
                amount=amount_float,
                status=TransactionStatus.PENDING,
                idempotency_key=idempotency_key,
            )
            db.add(transaction)
            db.commit()
            db.refresh(transaction)

        stripe.api_key = settings.STRIPE_SECRET_KEY
        try:
            intent_params = dict(
                amount=int(normalized * 100),
                currency=settings.STRIPE_CURRENCY,
                metadata={
                    "transaction_id": transaction.id,
                    "user_id": user_id,
                },
                idempotency_key=f"weight-bet-charge-{idempotency_key or transaction.id}",
            )
            if payment_method_id:
                intent_params.update(payment_method=payment_method_id, confirm=True)
            intent = stripe.PaymentIntent.create(**intent_params)
        except stripe.error.StripeError as error:
            transaction.status = TransactionStatus.FAILED
            db.commit()
            raise HTTPException(status_code=402, detail="Stripe 支付创建失败") from error

        transaction.external_payment_id = intent.id
        db.commit()

        return {
            "transaction_id": transaction.id,
            "payment_intent_id": intent.id,
            "client_secret": getattr(intent, "client_secret", None),
            "amount": amount_float,
            "status": intent.status,
        }

    @classmethod
    def create_setup_intent(cls, db: Session, user_id: str) -> dict:
        """创建由 Stripe PaymentSheet 收集卡信息的 SetupIntent。"""
        cls._require_stripe_mode()
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        stripe.api_key = settings.STRIPE_SECRET_KEY
        try:
            intent = stripe.SetupIntent.create(
                payment_method_types=["card"],
                metadata={"user_id": user_id},
            )
        except stripe.error.StripeError as error:
            raise HTTPException(status_code=502, detail="Stripe 支付方式初始化失败") from error
        return {
            "setup_intent_id": intent.id,
            "client_secret": getattr(intent, "client_secret", None),
            "status": intent.status,
        }

    @classmethod
    def create_refund(cls, payment_intent_id: str, amount: float, idempotency_key: str) -> dict:
        """创建 Stripe 原路退款；调用方负责校验本地订单归属和余额业务。"""
        cls._require_stripe_mode()
        normalized = PaymentService._normalize_amount(amount)
        if normalized is None:
            raise HTTPException(status_code=422, detail="退款金额必须至少为 0.01")
        stripe.api_key = settings.STRIPE_SECRET_KEY
        try:
            refund = stripe.Refund.create(
                payment_intent=payment_intent_id,
                amount=int(normalized * 100),
                reason="requested_by_customer",
                idempotency_key=idempotency_key,
            )
        except stripe.error.StripeError as error:
            raise HTTPException(status_code=502, detail="Stripe 原路退款失败，请稍后重试") from error
        refund_id = refund.get("id") if isinstance(refund, dict) else getattr(refund, "id", None)
        refund_status = refund.get("status") if isinstance(refund, dict) else getattr(refund, "status", None)
        if not refund_id or refund_status not in {"succeeded", "pending"}:
            raise HTTPException(status_code=502, detail="Stripe 原路退款返回了不可确认的状态")
        return {"id": refund_id, "status": refund_status, "amount": float(normalized)}

    @classmethod
    def resume_charge_intent(cls, db: Session, user_id: str, transaction_id: str) -> dict:
        """恢复当前用户的待处理充值，避免应用中断后丢失 PaymentSheet。"""
        cls._require_stripe_mode()
        transaction = db.query(Transaction).filter(
            Transaction.id == transaction_id,
            Transaction.user_id == user_id,
            Transaction.type == TransactionType.CHARGE,
        ).first()
        if not transaction:
            raise HTTPException(status_code=404, detail="充值交易不存在")
        if transaction.status != TransactionStatus.PENDING:
            raise HTTPException(status_code=409, detail="充值交易已结束，不能恢复支付")
        if not transaction.external_payment_id:
            raise HTTPException(status_code=409, detail="充值交易尚未生成 Stripe PaymentIntent")

        stripe.api_key = settings.STRIPE_SECRET_KEY
        try:
            intent = stripe.PaymentIntent.retrieve(transaction.external_payment_id)
        except stripe.error.StripeError as error:
            raise HTTPException(status_code=502, detail="Stripe 充值订单查询失败") from error

        metadata = intent.get("metadata") if isinstance(intent, dict) else getattr(intent, "metadata", {})
        if metadata.get("transaction_id") != transaction.id or metadata.get("user_id") != user_id:
            raise HTTPException(status_code=400, detail="Stripe 充值订单与当前用户不匹配")
        intent_id = intent.get("id") if isinstance(intent, dict) else getattr(intent, "id", None)
        client_secret = intent.get("client_secret") if isinstance(intent, dict) else getattr(intent, "client_secret", None)
        intent_status = intent.get("status") if isinstance(intent, dict) else getattr(intent, "status", None)
        if not intent_id or not intent_status:
            raise HTTPException(status_code=502, detail="Stripe 充值订单缺少恢复信息")
        actual_amount = intent.get("amount") if isinstance(intent, dict) else getattr(intent, "amount", None)
        raw_currency = intent.get("currency") if isinstance(intent, dict) else getattr(intent, "currency", None)
        actual_currency = (raw_currency or "").lower()
        if actual_amount is None or int(actual_amount) != int(round(transaction.amount * 100)):
            raise HTTPException(status_code=400, detail="Stripe 充值金额与本地交易不匹配")
        if actual_currency != settings.STRIPE_CURRENCY.lower():
            raise HTTPException(status_code=400, detail="Stripe 充值币种与本地配置不匹配")
        if intent_status == "canceled":
            # Stripe 已将 PaymentIntent 终止，本地订单不能继续保持 pending，
            # 否则客户端每次启动都会重复恢复同一笔不可支付的订单。
            transaction.status = TransactionStatus.FAILED
            db.commit()
            return {
                "transaction_id": transaction.id,
                "payment_intent_id": intent_id,
                "client_secret": None,
                "amount": float(transaction.amount),
                "status": "canceled",
            }
        if not client_secret:
            raise HTTPException(status_code=502, detail="Stripe 充值订单缺少恢复信息")
        if intent_status == "requires_capture":
            raise HTTPException(status_code=409, detail="Stripe 充值订单已无法继续支付")
        return {
            "transaction_id": transaction.id,
            "payment_intent_id": intent_id,
            "client_secret": client_secret,
            "amount": float(transaction.amount),
            "status": intent_status,
        }

    @staticmethod
    def handle_webhook(db: Session, payload: bytes, signature: str) -> dict:
        if stripe is None:
            raise HTTPException(status_code=503, detail="Stripe SDK 未安装")
        if not settings.STRIPE_WEBHOOK_SECRET or settings.STRIPE_WEBHOOK_SECRET.endswith("dummy"):
            raise HTTPException(status_code=503, detail="Stripe Webhook 密钥尚未配置")
        try:
            event = stripe.Webhook.construct_event(
                payload, signature, settings.STRIPE_WEBHOOK_SECRET
            )
        except (ValueError, stripe.error.SignatureVerificationError) as error:
            raise HTTPException(status_code=400, detail="无效的 Stripe Webhook") from error

        event_type = event["type"]
        intent = event["data"]["object"]
        if event_type in ("payout.paid", "payout.failed", "payout.canceled"):
            from app.services.stripe_payout_service import StripePayoutService
            return StripePayoutService.handle_payout_webhook(
                db, event_type, intent, connected_account=event.get("account")
            )
        if event_type in (
            "refund.created", "refund.succeeded", "refund.failed", "refund.canceled",
            "refund.updated", "charge.refund.updated",
        ):
            refund_id = intent.get("id")
            dispute = db.query(Dispute).filter(
                Dispute.external_refund_id == refund_id
            ).with_for_update().first() if refund_id else None
            # 其他 Stripe 退款不属于本平台争议，正常确认收到，避免无关事件反复重试。
            if not dispute:
                return {"received": True, "handled": False}
            transaction = db.query(Transaction).filter(
                Transaction.external_payment_id == refund_id,
                Transaction.type == TransactionType.REFUND,
            ).with_for_update().first()
            if not transaction:
                raise HTTPException(status_code=404, detail="本地退款交易不存在")
            # 失败后若后台已经改走站内补偿，旧 Stripe 尝试的迟到事件
            # 不能覆盖争议当前最终处理结果。
            if dispute.refund_method != "stripe_original" or dispute.refund_transaction_id != transaction.id:
                return {"received": True, "handled": False, "stale": True}
            actual_amount = intent.get("amount")
            expected_amount = int(round(float(transaction.amount) * 100))
            if actual_amount is not None and int(actual_amount) != expected_amount:
                raise HTTPException(status_code=400, detail="Stripe 退款金额与本地记录不匹配")
            refund_status = intent.get("status") or {
                "refund.succeeded": "succeeded",
                "refund.failed": "failed",
                "refund.canceled": "failed",
            }.get(event_type, "pending")
            if refund_status not in {"pending", "succeeded", "failed", "canceled"}:
                raise HTTPException(status_code=400, detail="Stripe 退款状态无法识别")
            dispute.refund_status = "failed" if refund_status in {"failed", "canceled"} else refund_status
            if refund_status == "succeeded":
                transaction.status = TransactionStatus.COMPLETED
                transaction.completed_at = transaction.completed_at or datetime.utcnow()
            elif refund_status in {"failed", "canceled"}:
                transaction.status = TransactionStatus.FAILED
                # pending 时已经预记了一笔负向支出；失败后用独立正向分录冲回，
                # 保留完整审计轨迹而不是直接修改历史分录。
                reversal_exists = db.query(PlatformLedgerEntry.id).filter(
                    PlatformLedgerEntry.dispute_id == dispute.id,
                    PlatformLedgerEntry.entry_type == "dispute_refund_reversal",
                ).first()
                if not reversal_exists:
                    db.add(PlatformLedgerEntry(
                        id=str(uuid.uuid4()), settlement_id=None, dispute_id=dispute.id,
                        amount=float(transaction.amount), entry_type="dispute_refund_reversal",
                    ))
            db.commit()
            return {"received": True, "handled": True, "status": dispute.refund_status,
                    "idempotent": refund_status == "pending" and transaction.status == TransactionStatus.PENDING}
        if event_type in ("setup_intent.succeeded", "setup_intent.setup_failed", "setup_intent.canceled"):
            metadata = intent.get("metadata") or {}
            user_id = metadata.get("user_id")
            if not user_id:
                raise HTTPException(status_code=400, detail="Stripe SetupIntent 缺少用户标识")
            user = db.query(User).filter(User.id == user_id).first()
            if not user:
                raise HTTPException(status_code=404, detail="用户不存在")
            if event_type == "setup_intent.succeeded":
                payment_method_id = intent.get("payment_method")
                if isinstance(payment_method_id, dict):
                    payment_method_id = payment_method_id.get("id")
                if not payment_method_id or not str(payment_method_id).startswith("pm_"):
                    raise HTTPException(status_code=400, detail="Stripe SetupIntent 缺少有效支付方式")
                user.payment_method_id = payment_method_id
                db.commit()
                return {"received": True, "handled": True, "status": "completed"}
            return {"received": True, "handled": True, "status": "failed"}
        if event_type not in (
            "payment_intent.succeeded",
            "payment_intent.payment_failed",
        ):
            return {"received": True, "handled": False}

        payment_intent_id = intent.get("id")
        transaction_id = (intent.get("metadata") or {}).get("transaction_id")
        if not transaction_id:
            raise HTTPException(status_code=400, detail="Stripe PaymentIntent 缺少本地交易号")
        transaction = db.query(Transaction).filter(
            Transaction.external_payment_id == payment_intent_id
        ).with_for_update().first() if payment_intent_id else None
        if transaction is None:
            transaction = db.query(Transaction).filter(Transaction.id == transaction_id).with_for_update().first()
        if not transaction:
            raise HTTPException(status_code=404, detail="本地交易不存在")

        metadata = intent.get("metadata") or {}
        if metadata.get("user_id") and metadata.get("user_id") != transaction.user_id:
            raise HTTPException(status_code=400, detail="Stripe 用户与本地交易不匹配")
        if transaction.external_payment_id and payment_intent_id != transaction.external_payment_id:
            raise HTTPException(status_code=400, detail="Stripe PaymentIntent 与本地交易不匹配")
        if transaction.type != TransactionType.CHARGE:
            raise HTTPException(status_code=400, detail="Stripe PaymentIntent 不能处理非充值交易")
        if event_type == "payment_intent.succeeded":
            actual_amount = intent.get("amount_received", intent.get("amount"))
            actual_currency = (intent.get("currency") or "").lower()
            expected_amount = int(round(transaction.amount * 100))
            if actual_amount is None or int(actual_amount) != expected_amount:
                raise HTTPException(status_code=400, detail="Stripe 支付金额与本地交易不匹配")
            if not actual_currency or actual_currency != settings.STRIPE_CURRENCY.lower():
                raise HTTPException(status_code=400, detail="Stripe 支付币种与本地配置不匹配")

        if transaction.status == TransactionStatus.COMPLETED:
            return {"received": True, "handled": True, "idempotent": True}
        if transaction.status == TransactionStatus.FAILED:
            return {"received": True, "handled": True, "idempotent": True}
        if transaction.status != TransactionStatus.PENDING:
            raise HTTPException(status_code=409, detail="充值交易当前状态不允许处理 Stripe 回调")
        if event_type == "payment_intent.payment_failed":
            transaction.status = TransactionStatus.FAILED
            db.commit()
            return {"received": True, "handled": True, "status": "failed"}

        balance = db.query(Balance).filter(Balance.user_id == transaction.user_id).with_for_update().first()
        if not balance:
            raise HTTPException(status_code=404, detail="账户不存在")
        had_completed_charge = db.query(Transaction.id).filter(
            Transaction.user_id == transaction.user_id,
            Transaction.type == TransactionType.CHARGE,
            Transaction.status == TransactionStatus.COMPLETED,
        ).first() is not None
        balance.available_balance = PaymentService._add_money(
            balance.available_balance, transaction.amount
        )
        balance.updated_at = datetime.utcnow()
        transaction.status = TransactionStatus.COMPLETED
        transaction.completed_at = datetime.utcnow()
        if not had_completed_charge:
            user = db.query(User).filter(User.id == transaction.user_id).first()
            add_growth_event_once(
                db, idempotency_key=f"first_charge:{transaction.user_id}",
                id=str(uuid.uuid4()), user_id=transaction.user_id,
                event_name="first_charge",
                referral_code=getattr(user, "growth_referral_code", None),
                source=getattr(user, "growth_source", None),
                campaign=getattr(user, "growth_campaign", None),
                event_metadata={"channel": "stripe", "transaction_id": transaction.id},
            )
        db.commit()
        return {"received": True, "handled": True, "status": "completed"}
