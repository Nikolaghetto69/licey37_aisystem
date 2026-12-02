import requests
from app.database import SessionLocal
from app.models import Teacher, Student

# URL вашего локального сервера
BASE_URL = "http://127.0.0.1:8000"


def test_all_logins():
    print("🚀 Запуск автоматического тестирования входа...")
    print("Убедитесь, что сервер (python main.py) запущен!\n")

    db = SessionLocal()
    teachers = db.query(Teacher).all()
    students = db.query(Student).all()
    db.close()

    success_count = 0
    fail_count = 0
    errors = []

    # 1. ТЕСТИРУЕМ АДМИНА
    print("--- Проверка Администратора ---")
    admin_data = {"login": "admin37li", "password": "37liceytop"}
    # Отключаем автоматический редирект, чтобы поймать код 303
    resp = requests.post(f"{BASE_URL}/login", data=admin_data, allow_redirects=False)
    if resp.status_code == 303 and "admin_role=true" in str(resp.cookies):
        print("✅ Админ: Вход успешен.")
        success_count += 1
    else:
        print(f"❌ Админ: Ошибка входа (Код: {resp.status_code})")
        fail_count += 1

    # 2. ТЕСТИРУЕМ ВСЕХ УЧИТЕЛЕЙ
    print(f"\n--- Проверка Учителей ({len(teachers)} чел.) ---")
    for t in teachers:
        data = {"login": t.login, "password": t.password}
        resp = requests.post(f"{BASE_URL}/login", data=data, allow_redirects=False)

        # Успех: код 303 и наличие куки teacher_id
        if resp.status_code == 303 and "teacher_id" in str(resp.cookies):
            success_count += 1
        else:
            fail_count += 1
            errors.append(f"Учитель {t.login} (Пароль: {t.password}) - Код ответа: {resp.status_code}")

    print(f"✅ Учителя проверены. Успешно: {len(teachers) - len(errors)}, Ошибок: {len(errors)}")

    # 3. ТЕСТИРУЕМ ВСЕХ УЧЕНИКОВ
    print(f"\n--- Проверка Учеников ({len(students)} чел.) ---")
    student_errors = 0
    for s in students:
        data = {"login": s.login, "password": s.password}
        resp = requests.post(f"{BASE_URL}/login", data=data, allow_redirects=False)

        if resp.status_code == 303 and "student_id" in str(resp.cookies):
            success_count += 1
        else:
            fail_count += 1
            student_errors += 1
            if student_errors <= 5:  # Выводим только первые 5 ошибок, чтобы не засорять консоль
                errors.append(f"Ученик {s.login} (Пароль: {s.password}) - Код ответа: {resp.status_code}")

    print(f"✅ Ученики проверены. Успешно: {len(students) - student_errors}, Ошибок: {student_errors}")

    # ИТОГИ
    print("\n" + "=" * 40)
    print(f"ИТОГО УСПЕШНЫХ ВХОДОВ: {success_count}")
    print(f"ИТОГО ОШИБОК: {fail_count}")
    print("=" * 40)

    if fail_count == 0:
        print("🎉 ВСЕ ПОЛЬЗОВАТЕЛИ МОГУТ УСПЕШНО ВОЙТИ В СИСТЕМУ!")
    else:
        print("⚠️ ВНИМАНИЕ! НЕКОТОРЫЕ ПОЛЬЗОВАТЕЛИ НЕ МОГУТ ВОЙТИ:")
        for err in errors:
            print(f"   - {err}")


if __name__ == "__main__":
    test_all_logins()