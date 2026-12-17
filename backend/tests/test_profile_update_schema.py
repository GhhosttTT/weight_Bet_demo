import pytest
from pydantic import ValidationError

from app.schemas.user import UserUpdate


@pytest.mark.parametrize("field", ["nickname", "gender", "age", "height", "current_weight"])
def test_profile_update_rejects_null_for_required_profile_values(field):
    with pytest.raises(ValidationError) as error:
        UserUpdate.model_validate({field: None})
    assert error.value.errors()[0]["loc"] == (field,)


def test_optional_target_can_be_cleared_but_omitted_fields_are_unchanged():
    assert UserUpdate.model_validate({}).model_dump(exclude_unset=True) == {}
    assert UserUpdate.model_validate({"target_weight": None}).model_dump(exclude_unset=True) == {
        "target_weight": None
    }
