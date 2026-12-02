from app.database import SessionLocal, init_db
from app.models import Teacher, Student, TeacherAssignment, Test, Result
import random
import os
import string

if os.path.exists("licey37_v2.db"):
    os.remove("licey37_v2.db")
init_db()
db = SessionLocal()

print("1. Создание учителей...")
eng_teachers = [
    {"name": "Смирнова А.И.", "classes": ["7б", "7в"]},
    {"name": "Иванов П.С.", "classes": ["8а", "8с"]},
    {"name": "Кузнецова Е.В.", "classes": ["9в", "9г"]},
    {"name": "Петрова М.М.", "classes": ["7б", "8а"]},
    {"name": "Сидорова О.Н.", "classes": ["7в", "8с", "9в", "9г"]}
]
math_teachers = [
    {"name": "Орлов А.А.", "classes": ["7б", "7в"]},
    {"name": "Соколов Д.В.", "classes": ["8а", "8с"]},
    {"name": "Михайлова Н.К.", "classes": ["9в", "9г"]}
]

all_teachers = []
for i, t in enumerate(eng_teachers, 1):
    teacher = Teacher(login=f"T_ENG_{i}", password="123", name=t["name"], subject="Английский язык")
    db.add(teacher)
    db.commit()
    all_teachers.append((teacher, t["classes"]))

for i, t in enumerate(math_teachers, 1):
    teacher = Teacher(login=f"T_MATH_{i}", password="123", name=t["name"], subject="Математика")
    db.add(teacher)
    db.commit()
    all_teachers.append((teacher, t["classes"]))

print("2. Создание учеников...")
classes_data = {"7б": 31, "7в": 32, "8а": 29, "8с": 29, "9в": 29, "9г": 32}
all_students = []

# Словарь для перевода русских букв в английские для логинов
translit = {'а': 'A', 'б': 'B', 'в': 'V', 'г': 'G', 'с': 'S'}

for cls, count in classes_data.items():
    # cls[0] - цифра (7, 8, 9), cls[1] - буква (а, б и т.д.)
    number = cls[0]
    letter_eng = translit.get(cls[1], cls[1].upper())

    for i in range(1, count + 1):
        login = f"37{number}{letter_eng}{i}"  # Например: 377B1
        student = Student(login=login, password="123", class_name=cls, subgroup=1 if i % 2 != 0 else 2)
        db.add(student)
        all_students.append(student)
db.commit()

print("3. Создание тестов и результатов...")
for teacher, classes in all_teachers:
    for cls in classes:
        db.add(TeacherAssignment(teacher_id=teacher.id, class_name=cls, subject=teacher.subject))

    teacher_tests = []
    for t_num in range(1, 11):
        public_id = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))
        test = Test(public_id=public_id, teacher_id=teacher.id, title=f"{teacher.subject}: Тема {t_num}",
                    subject=teacher.subject, content=f"Вопрос 1...\nВопрос 2...", correct_answers="ABCDE")
        db.add(test)
        teacher_tests.append(test)
    db.commit()

    for cls in classes:
        students_in_class = [s for s in all_students if s.class_name == cls]
        for student in students_in_class:
            for test in teacher_tests:
                grade = random.choices([2, 3, 4, 5], weights=[10, 30, 40, 20])[0]
                db.add(Result(test_id=test.id, student_id=student.id, score=grade, grade=grade))

db.commit()
db.close()
print("✅ База пересоздана! Логины учеников теперь на английских буквах (например, 377B1).")