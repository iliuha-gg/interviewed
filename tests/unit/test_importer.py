"""Unit-тесты вспомогательных функций импорта."""

from interview_app.modules.catalog.importer import content_hash


def test_content_hash_is_stable_for_key_order() -> None:
    left = {"id": "bank-001", "version": 1, "options": [{"id": "a"}]}
    right = {"options": [{"id": "a"}], "version": 1, "id": "bank-001"}

    assert content_hash(left) == content_hash(right)


def test_content_hash_changes_with_content() -> None:
    original = {"id": "bank-001", "version": 1, "prompt": "Вопрос"}
    changed = {"id": "bank-001", "version": 1, "prompt": "Другой вопрос"}

    assert content_hash(original) != content_hash(changed)
