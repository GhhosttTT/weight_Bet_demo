import pytest

from app.models.badge import BadgeType, UserBadge
from app.services.social_service import SocialService
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


@pytest.mark.parametrize("metric,method", [
    ("weight_loss", "get_weight_loss_leaderboard"),
    ("check_in_streak", "get_check_in_streak_leaderboard"),
    ("win_rate", "get_win_rate_leaderboard"),
])
def test_inactive_leaderboard_never_reads_private_data(photo_context, monkeypatch, metric, method):
    def unexpected_read(*args, **kwargs):
        pytest.fail("Inactive leaderboard must not consult its data service or cached results")

    monkeypatch.setattr(SocialService, method, staticmethod(unexpected_read))
    for user in (None, "photo-outsider", "photo-participant", "photo-owner"):
        response = photo_context.get(
            f"/api/social/leaderboard/{metric}",
            headers={} if user is None else headers(user),
        )
        assert response.status_code == 403
        assert response.json()["message"] == "榜单暂未开放"
        assert set(response.json()) == {"error", "message", "timestamp"}


def test_health_badges_are_visible_only_to_the_owner(photo_context):
    with Session.begin() as db:
        db.add(UserBadge(id="qa-badge", user_id="photo-owner", badge_type=BadgeType.WEIGHT_LOSS_MASTER))
    url = "/api/social/users/photo-owner/badges"
    assert photo_context.get(url).status_code in (401, 403)
    for other in ("photo-participant", "photo-outsider"):
        response = photo_context.get(url, headers=headers(other))
        assert response.status_code == 403
        assert response.json()["message"] == "只能查看自己的勋章"
    owner = photo_context.get(url, headers=headers("photo-owner"))
    assert owner.status_code == 200
    assert [item["badge_type"] for item in owner.json()] == ["weight_loss_master"]
    assert all(item["user_id"] == "photo-owner" for item in owner.json())
