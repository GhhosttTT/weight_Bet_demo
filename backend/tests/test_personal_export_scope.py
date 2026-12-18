from datetime import date

import pytest

from app.models import CheckIn, ReviewStatus, Settlement
from tests.test_check_in_photo_security import Session, headers, photo_context  # noqa: F401


@pytest.mark.parametrize(("user_id", "expected_weights", "own_checkin"), [
    ("photo-owner", (74, None), "photo-check-in"),
    ("photo-participant", (None, 76), "qa-participant-checkin"),
])
def test_self_export_protects_other_final_weight_and_disables_caching(
    photo_context, user_id, expected_weights, own_checkin,
):
    with Session.begin() as db:
        db.add(CheckIn(id="qa-participant-checkin", plan_id="photo-plan",
                       user_id="photo-participant", check_in_date=date.today(),
                       weight=76, review_status=ReviewStatus.APPROVED))
        db.add(Settlement(id="qa-shared-summary", plan_id="photo-plan",
                          creator_achieved=True, participant_achieved=False,
                          creator_final_weight=74, participant_final_weight=76,
                          creator_weight_loss=6, participant_weight_loss=4,
                          creator_amount=1.25, participant_amount=2.5, platform_fee=0.75))
    response = photo_context.get(f"/api/users/{user_id}/export", headers=headers(user_id))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"] == f"attachment; filename=user_data_{user_id}.json"
    exported = response.json()
    assert exported["user"]["id"] == user_id
    assert [row["id"] for row in exported["check_ins"]] == [own_checkin]
    assert exported["transactions"] == []
    assert len(exported["settlements"]) == 1
    record = exported["settlements"][0]
    assert record["id"] == "qa-shared-summary"
    assert (record["creator_final_weight"], record["participant_final_weight"]) == expected_weights
    assert (record["creator_amount"], record["participant_amount"], record["platform_fee"]) == (1.25, 2.5, 0.75)
    with Session() as db:
        original = db.get(Settlement, "qa-shared-summary")
        assert (original.creator_final_weight, original.participant_final_weight) == (74, 76)
