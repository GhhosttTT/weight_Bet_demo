"""未注册邀请的可配置邮件投递。"""
from email.message import EmailMessage
import smtplib
from typing import Optional, Tuple

from app.config import settings
from app.models.betting_plan import BettingPlan
from app.models.invitation import Invitation
from app.models.user import User


class InvitationEmailService:
    """使用 SMTP 发送邀请；未配置时返回明确的待发送状态。"""

    @staticmethod
    def is_configured() -> bool:
        return bool(settings.INVITATION_SMTP_HOST.strip() and settings.INVITATION_SMTP_FROM.strip())

    @staticmethod
    def deliver(invitation: Invitation, plan: BettingPlan, inviter: User) -> Tuple[str, Optional[str]]:
        if not InvitationEmailService.is_configured():
            return "pending_delivery", None

        invite_url = f"{settings.PUBLIC_APP_URL.rstrip('/')}/api/invite/{invitation.invite_token}"
        duration_days = max(1, (plan.end_date - plan.start_date).days)
        message = EmailMessage()
        message["Subject"] = f"{inviter.nickname} 邀请你一起完成 Weight Bet 目标"
        message["From"] = settings.INVITATION_SMTP_FROM
        message["To"] = invitation.invitee_email
        message.set_content(
            f"{inviter.nickname} 邀请你一起完成一个 {duration_days} 天的目标。\n\n"
            f"查看邀请：{invite_url}\n\n"
            "链接有效期为 7 天。注册或登录后，你可以先查看详情，再决定是否接受。"
        )
        try:
            with smtplib.SMTP(settings.INVITATION_SMTP_HOST, settings.INVITATION_SMTP_PORT, timeout=10) as client:
                if settings.INVITATION_SMTP_USE_TLS:
                    client.starttls()
                if settings.INVITATION_SMTP_USERNAME:
                    client.login(settings.INVITATION_SMTP_USERNAME, settings.INVITATION_SMTP_PASSWORD)
                client.send_message(message)
            return "sent", None
        except Exception as exc:
            return "failed", str(exc)[:500]
