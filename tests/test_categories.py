from __future__ import annotations

from sqlalchemy import select

from app.models import Category, Habit


def test_categories_list_shows_active_habit_counts(client, session, make_category, make_habit):
    cat = make_category(name="Здоровье", icon="❤️", color="#10B981")
    other = make_category(name="Учёба", icon="📚", color="#6366F1")
    make_habit("Вода", category_id=cat.id, color="#0EA5E9", icon="💧")
    make_habit("Сон", category_id=cat.id, color="#8B5CF6", icon="🌙")
    make_habit("Старая привычка", category_id=cat.id, is_archived=True, color="#F97316", icon="🚫")
    make_habit("Чтение", category_id=other.id, color="#F59E0B", icon="📖")

    response = client.get("/categories")

    assert response.status_code == 200
    assert "Категории" in response.text
    assert "Здоровье" in response.text
    assert "Учёба" in response.text
    assert "2 привычки" in response.text
    assert "1 привычка" in response.text
    # archived habit must not be counted
    assert "3 привычки" not in response.text


def test_category_new_page_renders_form(client):
    response = client.get("/categories/new")

    assert response.status_code == 200
    assert "Новая категория" in response.text
    assert 'name="name"' in response.text
    assert 'name="icon"' in response.text
    assert 'name="color"' in response.text
    assert "Создать категорию" in response.text


def test_category_edit_page_prefills_fields(client, make_category):
    category = make_category(name="Дом", icon="🏠", color="#F59E0B")

    response = client.get(f"/categories/{category.id}/edit")

    assert response.status_code == 200
    assert "Редактировать категорию" in response.text
    assert 'value="Дом"' in response.text
    assert f'value="{category.icon}"' in response.text
    assert f'value="{category.color}"' in response.text
    assert "Сохранить" in response.text


def test_create_category_success_redirects_and_persists(client, session):
    response = client.post(
        "/categories",
        data={"name": "Спорт", "icon": "🏃", "color": "#0EA5E9"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/categories")

    category = session.execute(select(Category).where(Category.name == "Спорт")).scalar_one()
    assert category.icon == "🏃"
    assert category.color == "#0EA5E9"
    assert category.is_default is False


def test_create_category_duplicate_case_insensitive_returns_422(client, session, make_category):
    make_category(name="Здоровье")

    response = client.post(
        "/categories",
        data={"name": "здоровье", "icon": "❤️", "color": "#10B981"},
        follow_redirects=False,
    )

    assert response.status_code == 422
    assert "Категория с таким названием уже есть" in response.text

    names = session.execute(select(Category.name)).scalars().all()
    assert names.count("Здоровье") == 1
    assert all(name.lower() != "здоровье" or name == "Здоровье" for name in names)
    assert len(names) == 1


def test_update_category_changes_only_category_not_habits(client, session, make_category, make_habit):
    category = make_category(name="Здоровье", icon="❤️", color="#10B981")
    habit = make_habit(
        "Утренняя зарядка",
        category_id=category.id,
        icon="💪",
        color="#F97316",
    )
    other = make_habit("Чтение", category_id=None, icon="📚", color="#6366F1")

    response = client.post(
        f"/categories/{category.id}",
        data={"name": "Здоровье и энергия", "icon": "🌿", "color": "#14B8A6"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/categories")

    session.expire_all()
    updated = session.get(Category, category.id)
    assert updated is not None
    assert updated.name == "Здоровье и энергия"
    assert updated.icon == "🌿"
    assert updated.color == "#14B8A6"

    updated_habit = session.get(Habit, habit.id)
    assert updated_habit is not None
    assert updated_habit.category_id == category.id
    assert updated_habit.icon == "💪"
    assert updated_habit.color == "#F97316"

    untouched = session.get(Habit, other.id)
    assert untouched is not None
    assert untouched.icon == "📚"
    assert untouched.color == "#6366F1"


def test_update_category_duplicate_case_insensitive_returns_422(client, session, make_category):
    first = make_category(name="Здоровье")
    second = make_category(name="Учёба")

    response = client.post(
        f"/categories/{second.id}",
        data={"name": "ЗДОРОВЬЕ", "icon": "📚", "color": "#6366F1"},
        follow_redirects=False,
    )

    assert response.status_code == 422
    assert "Категория с таким названием уже есть" in response.text

    session.expire_all()
    assert session.get(Category, second.id).name == "Учёба"
    assert session.get(Category, first.id).name == "Здоровье"


def test_category_missing_returns_404(client):
    response = client.get("/categories/99999/edit")
    assert response.status_code == 404

    post_response = client.post(
        "/categories/99999",
        data={"name": "Нет", "icon": "📁", "color": "#6366F1"},
        follow_redirects=False,
    )
    assert post_response.status_code == 404
