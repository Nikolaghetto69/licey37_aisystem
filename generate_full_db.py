import asyncio
import random
import os
import string
from app.database import SessionLocal, init_db
from app.models import Teacher, Student, TeacherAssignment, Test, Result
from app.ai_service import ask_ai

# Списки тем для генерации (по 20 на каждый предмет)
ENG_TOPICS = [
    "Present Simple vs Present Continuous", "Past Simple", "Present Perfect",
    "Articles (A/An/The)", "Prepositions of Time", "Modal Verbs (Can, Must, Should)",
    "Irregular Verbs", "Phrasal Verbs (Look/Get/Take)", "Degrees of Comparison",
    "Passive Voice", "Conditionals (Type 1, 2, 3)", "Gerunds and Infinitives",
    "Reported Speech", "Relative Clauses", "Question Tags",
    "Future Forms (Will/Going to)", "Adverbs of Frequency", "Countable/Uncountable Nouns",
    "Vocabulary: Travel", "Vocabulary: Environment"
]

MATH_TOPICS = [
    "Квадратные уравнения", "Теорема Пифагора", "Проценты", "Обыкновенные дроби",
    "Линейные функции", "Системы линейных уравнений", "Тригонометрия (Синус и Косинус)",
    "Логарифмы", "Арифметическая прогрессия", "Геометрическая прогрессия",
    "Вероятность", "Планиметрия (Треугольники)", "Планиметрия (Окружность)",
    "Степени и корни", "Многочлены", "Теория вероятностей",
    "Производная", "Интегралы", "Векторы", "Стереометрия"
]


async def generate_test_content(subject, topic):
    """Генерирует один тест через ИИ"""
    prompt = f"""Ты — опытный преподаватель. Составь тест по предмету '{subject}' на тему '{topic}'.
ПРАВИЛА:
1. Ровно 5 вопросов.
2. К каждому вопросу 5 вариантов ответа (A, B, C, D, E).
3. Вопросы должны быть реальными и осмысленными.
4. В САМОМ КОНЦЕ напиши строку: 'ОТВЕТЫ: A C B E D' (только буквы через пробел).
Не пиши никаких вступлений и лишнего текста."""

    max_retries = 3
    for attempt in range(max_retries):
        try:
            generated = await ask_ai(prompt, "Сгенерируй тест.")

            # Проверка на ошибку от GigaChat
            if "Ошибка ИИ" in generated:
                print(f"  ⚠️ Попытка {attempt + 1} провалена: {generated}")
                await asyncio.sleep(5)
                continue

            answers = ""
            lines = generated.split('\n')
            clean_content = []

            for line in lines:
                if "ОТВЕТЫ:" in line.upper():
                    # Извлекаем только буквы
                    ans_part = line.upper().split("ОТВЕТЫ:")[1].strip()
                    answers = "".join([c for c in ans_part if c in "ABCDE"])
                else:
                    clean_content.append(line)

            # Если ИИ сделал ровно 5 ответов — возвращаем результат
            if len(answers) == 5:
                content = "\n".join(clean_content).strip()
                return content, answers

            print(f"  ⚠️ ИИ выдал {len(answers)} ответов вместо 5. Повтор...")
            await asyncio.sleep(2)

        except Exception as e:
            print(f"  ❌ Ошибка: {e}")
            await asyncio.sleep(5)

    return None, None


async def main():
    print("🛠️ Подготовка базы данных...")
    if os.path.exists("licey37_v2.db"):
        os.remove("licey37_v2.db")
    init_db()
    db = SessionLocal()

    print("1. Создание 8 учителей (5 английский, 3 математика)...")
    eng_teachers = ["Смирнова А.И.", "Иванов П.С.", "Кузнецова Е.В.", "Петрова М.М.", "Сидорова О.Н."]
    math_teachers = ["Орлов А.А.", "Соколов Д.В.", "Михайлова Н.К."]

    all_teachers = []
    for i, name in enumerate(eng_teachers, 1):
        t = Teacher(login=f"T_ENG_{i}", password="123", name=name, subject="Английский язык")
        db.add(t)
        db.commit()
        all_teachers.append(t)

    for i, name in enumerate(math_teachers, 1):
        t = Teacher(login=f"T_MATH_{i}", password="123", name=name, subject="Математика")
        db.add(t)
        db.commit()
        all_teachers.append(t)

    print("2. Создание 182 учеников (6 классов)...")
    classes_data = {"7б": 31, "7в": 32, "8а": 29, "8с": 29, "9в": 29, "9г": 32}
    all_students = []
    translit = {'а': 'A', 'б': 'B', 'в': 'V', 'г': 'G', 'с': 'S'}

    for cls, count in classes_data.items():
        number = cls[0]
        letter_eng = translit.get(cls[1], cls[1].upper())
        for i in range(1, count + 1):
            s = Student(login=f"37{number}{letter_eng}{i}", password="123", class_name=cls,
                        subgroup=1 if i % 2 != 0 else 2)
            db.add(s)
            all_students.append(s)
    db.commit()

    print("\n3. Генерация 40 тестов через GigaChat (займет 5-10 минут)...")
    print("   Пожалуйста, не закрывайте терминал.\n")

    for teacher in all_teachers:
        # Каждый учитель получает по 5 тем из списка своего предмета
        topics = ENG_TOPICS if teacher.subject == "Английский язык" else MATH_TOPICS
        # Учитель берет 5 тем, сдвигая индекс, чтобы темы не повторялись у всех
        start_idx = (int(teacher.login.split('_')[-1]) - 1) * 5
        teacher_topics = topics[start_idx:start_idx + 5]

        print(f"👨‍🏫 Учитель {teacher.login} ({teacher.subject}) - генерация {len(teacher_topics)} тестов...")

        for i, topic in enumerate(teacher_topics, 1):
            print(f"   [{i}/5] Тема: {topic}...")
            content, answers = await generate_test_content(teacher.subject, topic)

            if content and answers:
                public_id = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))
                test = Test(
                    public_id=public_id, teacher_id=teacher.id,
                    title=topic, subject=teacher.subject,
                    content=content, correct_answers=answers
                )
                db.add(test)
                db.commit()
                print(f"      ✅ Сохранено! (ID: {public_id})")
            else:
                print(f"      ❌ Не удалось сгенерировать. Пропущено.")

    print("\n4. Назначение классов и генерация результатов учеников...")
    # Распределение классов между учителями
    assignments = {
        "T_ENG_1": ["7б", "7в"], "T_ENG_2": ["8а", "8с"], "T_ENG_3": ["9в", "9г"],
        "T_ENG_4": ["7б", "8а"], "T_ENG_5": ["7в", "8с", "9в", "9г"],
        "T_MATH_1": ["7б", "7в"], "T_MATH_2": ["8а", "8с"], "T_MATH_3": ["9в", "9г"]
    }

    for teacher in all_teachers:
        classes = assignments.get(teacher.login, [])
        for cls in classes:
            db.add(TeacherAssignment(teacher_id=teacher.id, class_name=cls, subject=teacher.subject))

        # Получаем тесты этого учителя
        teacher_tests = db.query(Test).filter(Test.teacher_id == teacher.id).all()

        # Выставляем оценки
        for cls in classes:
            students_in_class = [s for s in all_students if s.class_name == cls]
            for student in students_in_class:
                for test in teacher_tests:
                    # Имитируем разную успеваемость
                    grade = random.choices([2, 3, 4, 5], weights=[10, 30, 40, 20])[0]
                    db.add(Result(test_id=test.id, student_id=student.id, score=grade, grade=grade))

    db.commit()
    db.close()

    print("\n" + "=" * 50)
    print("🎉 ГЕНЕРАЦИЯ ЗАВЕРШЕНА УСПЕШНО!")
    print("Создано:")
    print(f" - Учителей: {len(all_teachers)}")
    print(f" - Учеников: {len(all_students)}")
    print(f" - Тестов: 40 (сгенерированы ИИ с реальными вопросами)")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())