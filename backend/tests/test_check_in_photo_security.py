from base64 import b64decode
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.check_ins import CheckInService, _matches_image_signature
from app.database import Base, get_db
from app.main import app
from app.models import BettingPlan, CheckIn, Gender, PlanStatus, ReviewStatus, User
from app.utils.security import create_access_token, hash_password


engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def photo_context(tmp_path, monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr("app.api.check_ins.UPLOAD_ROOT", tmp_path)

    db = Session()
    users = [
        User(id="photo-owner", email="owner@example.com", password_hash=hash_password("secret"), nickname="Owner", gender=Gender.OTHER, age=30, height=170, current_weight=70),
        User(id="photo-participant", email="participant@example.com", password_hash=hash_password("secret"), nickname="Participant", gender=Gender.OTHER, age=30, height=170, current_weight=70),
        User(id="photo-outsider", email="outsider@example.com", password_hash=hash_password("secret"), nickname="Outsider", gender=Gender.OTHER, age=30, height=170, current_weight=70),
    ]
    plan = BettingPlan(
        id="photo-plan", creator_id="photo-owner", participant_id="photo-participant", status=PlanStatus.ACTIVE,
        bet_amount=10, start_date=datetime.utcnow() - timedelta(days=2), end_date=datetime.utcnow() + timedelta(days=2),
        creator_initial_weight=80, creator_target_weight=75, creator_target_weight_loss=5,
        participant_initial_weight=80, participant_target_weight=75, participant_target_weight_loss=5,
    )
    check_in = CheckIn(
        id="photo-check-in", user_id="photo-owner", plan_id=plan.id, weight=79,
        check_in_date=datetime.utcnow().date(), photo_url="/uploads/checkins/photo-check-in_fixture.jpg", review_status=ReviewStatus.APPROVED,
    )
    db.add_all(users + [plan, check_in])
    db.commit()
    db.close()
    (tmp_path / "photo-check-in_fixture.jpg").write_bytes(b"\xff\xd8\xffphoto")

    client = TestClient(app)
    yield client
    client.close()
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)


def headers(user_id):
    return {"Authorization": f"Bearer {create_access_token({'sub': user_id})}"}


def test_photo_file_requires_plan_access(photo_context):
    client = photo_context
    owner_photo = client.get("/api/check-ins/photo-check-in/photo", headers=headers("photo-owner"))
    assert owner_photo.status_code == 200
    assert owner_photo.headers["Cache-Control"] == "private, no-store"
    assert client.get("/api/check-ins/photo-check-in/photo", headers=headers("photo-participant")).status_code == 200
    assert client.get("/api/check-ins/photo-check-in/photo", headers=headers("photo-outsider")).status_code == 403


def test_upload_signature_rejects_content_type_spoofing():
    assert _matches_image_signature(b"\xff\xd8\xff...", "image/jpeg")
    assert _matches_image_signature(b"<script>alert(1)</script>", "image/jpeg") is False
    assert _matches_image_signature(b"\x89PNG\r\n\x1a\n...", "image/png")


def test_rejected_upload_does_not_leave_new_photo(photo_context, tmp_path, monkeypatch):
    def reject(*_):
        raise HTTPException(status_code=404, detail="打卡记录不存在")

    monkeypatch.setattr(CheckInService, "upload_photo", staticmethod(reject))
    response = photo_context.post(
        "/api/check-ins/photo-check-in/photo/upload",
        headers=headers("photo-owner"),
        files={"photo": ("new.jpg", b"\xff\xd8\xffphoto", "image/jpeg")},
    )
    assert response.status_code == 404
    assert sorted(path.name for path in tmp_path.iterdir()) == ["photo-check-in_fixture.jpg"]


def test_check_in_rejects_a_different_expected_account(photo_context):
    result = photo_context.post(
        "/api/check-ins",
        headers=headers("photo-owner"),
        json={
            "plan_id": "photo-plan",
            "user_id": "photo-participant",
            "weight": 79,
            "check_in_date": datetime.utcnow().date().isoformat(),
        },
    )
    assert result.status_code == 403



def test_json_photo_update_cannot_point_at_private_file(photo_context):
    response = photo_context.post(
        "/api/check-ins/photo-check-in/photo",
        headers=headers("photo-owner"),
        json={"check_in_id": "photo-check-in", "photo_url": "/uploads/checkins/another-record_photo.jpg"},
    )
    assert response.status_code == 400


def test_plan_comments_follow_plan_access(photo_context):
    path = "/api/social/plans/photo-plan/comments"
    payload = {"content": "Private plan comment"}
    assert photo_context.get(path).status_code in (401, 403)
    assert photo_context.post(path, json=payload).status_code in (401, 403)
    assert photo_context.get("/api/betting-plans/photo-plan", headers=headers("photo-outsider")).status_code == 403
    assert photo_context.get(path, headers=headers("photo-outsider")).status_code == 403
    assert photo_context.post(path, headers=headers("photo-outsider"), json=payload).status_code == 403
    assert photo_context.post(path, headers=headers("photo-owner"), json=payload).status_code == 200
    rows = photo_context.get(path, headers=headers("photo-participant"))
    assert rows.status_code == 200
    assert [row["content"] for row in rows.json()] == [payload["content"]]


@pytest.mark.parametrize(("plan_status", "invite_status", "hours_until_expiry", "expected"), [
    (PlanStatus.PENDING, "pending", 1, 200),
    (PlanStatus.PENDING, "viewed", 1, 200),
    (PlanStatus.PENDING, "pending", -1, 403),
    (PlanStatus.PENDING, "pending", 0, 403),
    (PlanStatus.PENDING, "viewed", -1, 403),
    (PlanStatus.PENDING, "expired", 1, 403),
    (PlanStatus.PENDING, "rejected", 1, 403),
    (PlanStatus.CANCELLED, "pending", 1, 403),
    (PlanStatus.ACTIVE, "viewed", 1, 403),
    (PlanStatus.WAITING_DOUBLE_CHECK, "pending", 1, 403),
    (PlanStatus.COMPLETED, "pending", 1, 403),
])
def test_plan_comments_match_invitation_visibility(
    photo_context, monkeypatch, plan_status, invite_status, hours_until_expiry, expected
):
    from app.models.invitation import Invitation, InvitationStatus, invitation_expired

    clock = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "app.middleware.plan_access.invitation_expired",
        lambda expires_at: invitation_expired(expires_at, now=clock),
    )
    with Session.begin() as db:
        db.get(BettingPlan, "photo-plan").status = plan_status
        db.add(Invitation(
            id="comment-invite", plan_id="photo-plan", inviter_id="photo-owner",
            invitee_id="photo-outsider", invitee_email="outsider@example.com",
            status=InvitationStatus(invite_status),
            expires_at=clock + timedelta(hours=hours_until_expiry),
        ))

    detail = "/api/betting-plans/photo-plan"
    comments = "/api/social/plans/photo-plan/comments"
    auth = headers("photo-outsider")
    responses = (
        photo_context.get(detail, headers=auth),
        photo_context.get(comments, headers=auth),
        photo_context.post(comments, headers=auth, json={"content": "Invite response"}),
    )
    assert tuple(response.status_code for response in responses) == (expected,) * 3

    # Access from true membership is not dependent on an invitation's state or expiry.
    for user in ("photo-owner", "photo-participant"):
        member = headers(user)
        assert photo_context.get(detail, headers=member).status_code == 200
        assert photo_context.get(comments, headers=member).status_code == 200


def test_invitation_expiration_uses_the_same_utc_instant_for_naive_and_aware_values():
    from app.models.invitation import invitation_expired

    now = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    offset = timezone(timedelta(hours=8))
    assert invitation_expired(None, now=now)
    assert invitation_expired(now.replace(tzinfo=None), now=now)
    assert invitation_expired(now.astimezone(offset), now=now)
    assert not invitation_expired((now + timedelta(microseconds=1)).astimezone(offset), now=now)
    assert invitation_expired((now - timedelta(microseconds=1)).replace(tzinfo=None), now=now)


# Real, synthetic one-pixel images. No image library is required to run the tests.
@pytest.mark.parametrize(("extension", "expected_type", "encoded"), [
    ("jpg", "image/jpeg",
        '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a'
        'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy'
        'MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIA'
        'AhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFAEB'
        'AAAAAAAAAAAAAAAAAAAAAP/EABQRAQAAAAAAAAAAAAAAAAAAAAD/2gAMAwEAAhEDEQA/AL+AD//Z',
    ),
    ("png", "image/png",
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR42mP4//8/AAX+Av4zEpUU'
        'AAAAAElFTkSuQmCC',
    ),
    ("webp", "image/webp",
        'UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAUAmJaQAA3AA/vz0AAA=',
    ),
], ids=["jpeg", "png", "webp"])
def test_uploaded_photo_preserves_image_media_type(photo_context, extension, expected_type, encoded):
    contents = b64decode(encoded)
    endpoint = "/api/check-ins/photo-check-in/photo"
    owner = headers("photo-owner")
    upload = photo_context.post(
        endpoint + "/upload", headers=owner,
        files={"photo": (f"synthetic.{extension}", contents, expected_type)},
    )
    assert upload.status_code == 200
    assert upload.json()["photo_url"] == endpoint

    response = photo_context.get(endpoint, headers=owner)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.content == contents
    assert photo_context.get(endpoint, headers=headers("photo-outsider")).status_code == 403
    assert response.headers["Content-Type"] == expected_type


def test_unknown_existing_photo_extension_keeps_binary_fallback(photo_context, tmp_path):
    name = "photo-check-in_legacy.bin"
    contents = b"synthetic historical format"
    (tmp_path / name).write_bytes(contents)
    with Session.begin() as db:
        check_in = db.get(CheckIn, "photo-check-in")
        check_in.photo_url = f"/uploads/checkins/{name}"
    response = photo_context.get("/api/check-ins/photo-check-in/photo", headers=headers("photo-owner"))
    assert response.status_code == 200
    assert response.headers["Content-Type"] == "application/octet-stream"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.content == contents
