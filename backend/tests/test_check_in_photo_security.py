from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.check_ins import _matches_image_signature
from app.check_in_photos import local_photo_path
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
    monkeypatch.setattr("app.check_in_photos.UPLOAD_ROOT", tmp_path)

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
        check_in_date=datetime.utcnow().date(), photo_url=None, review_status=ReviewStatus.APPROVED,
    )
    db.add_all(users + [plan, check_in])
    db.commit()
    db.close()

    client = TestClient(app)
    yield client
    client.close()
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)


def headers(user_id):
    return {"Authorization": f"Bearer {create_access_token({'sub': user_id})}"}


def test_photo_file_requires_plan_access(photo_context):
    client = photo_context
    photo = b"\xff\xd8\xffphoto"
    upload = client.post("/api/check-ins/photo-check-in/photo/upload", headers=headers("photo-owner"),
                         files={"photo": ("photo.jpg", photo, "image/jpeg")})
    assert upload.status_code == 200
    retrieved = client.get(upload.json()["photo_url"], headers=headers("photo-owner"))
    assert retrieved.status_code == 200
    assert retrieved.content == photo
    assert retrieved.headers["content-type"] == "image/jpeg"
    assert client.get("/api/check-ins/photo-check-in/photo", headers=headers("photo-participant")).status_code == 200
    assert client.get("/api/check-ins/photo-check-in/photo", headers=headers("photo-outsider")).status_code == 403


def test_photo_paths_are_bound_to_their_record(tmp_path, monkeypatch):
    monkeypatch.setattr("app.check_in_photos.UPLOAD_ROOT", tmp_path)
    assert local_photo_path("first", "/uploads/checkins/second_photo.jpg") is None
    assert local_photo_path("first", "/uploads/checkins/first_../second_photo.jpg") is None
    (tmp_path / "first_alias.jpg").symlink_to(tmp_path / "second_photo.jpg")
    assert local_photo_path("first", "/uploads/checkins/first_alias.jpg") is None


def test_upload_signature_rejects_content_type_spoofing():
    assert _matches_image_signature(b"\xff\xd8\xff...", "image/jpeg")
    assert _matches_image_signature(b"<script>alert(1)</script>", "image/jpeg") is False
    assert _matches_image_signature(b"\x89PNG\r\n\x1a\n...", "image/png")
