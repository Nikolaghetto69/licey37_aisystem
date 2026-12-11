from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import Teacher, TeacherAssignment, Test, Student, Result
from app.ai_service import ask_ai
from app.routers.auth import get_session_data
import random
import string
import re

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/teacher", response_class=HTMLResponse)
async def teacher_dashboard(request: Request, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "teacher": return RedirectResponse("/login")

    teacher_id = session.get("id")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher: return RedirectResponse("/login")

    assignments = db.query(TeacherAssignment).filter(TeacherAssignment.teacher_id == teacher_id).all()
    tests = db.query(Test).filter(Test.teacher_id == teacher_id).order_by(Test.id.desc()).all()

    return templates.TemplateResponse(request=request, name="teacher/dashboard.html", context={
        "teacher": teacher, "assignments": assignments, "tests": tests
    })


@router.get("/teacher/class/{class_name}", response_class=HTMLResponse)
async def teacher_class_stats(request: Request, class_name: str, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "teacher": return RedirectResponse("/login")
    teacher_id = session.get("id")

    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    assignment = db.query(TeacherAssignment).filter(
        TeacherAssignment.teacher_id == teacher_id,
        TeacherAssignment.class_name == class_name
    ).first()

    if not assignment: return HTMLResponse("У вас нет доступа к этому классу", status_code=403)

    students = db.query(Student).filter(Student.class_name == class_name).all()
    student_stats = []

    for student in students:
        results = db.query(Result, Test.title, Test.subject).join(Test).filter(Result.student_id == student.id).all()
        if results:
            avg_grade = sum([r[0].grade for r in results]) / len(results)
            student_stats.append({
                "student": student,
                "avg_grade": round(avg_grade, 1)
            })

    if student_stats:
        avg_class = sum([s["avg_grade"] for s in student_stats]) / len(student_stats)
        prompt = f"Ты — методист. Класс {class_name} по предмету {assignment.subject} имеет средний балл {avg_class:.1f}. Дай краткую рекомендацию учителю (до 3 предложений)."
        ai_advice = await ask_ai(prompt, "Дай рекомендацию.")
    else:
        ai_advice = "Ученики пока не проходили тесты."

    return templates.TemplateResponse(request=request, name="teacher/class_stats.html", context={
        "teacher": teacher, "class_name": class_name, "subject": assignment.subject,
        "student_stats": student_stats, "ai_advice": ai_advice
    })


@router.get("/teacher/student/{student_id}", response_class=HTMLResponse)
async def teacher_student_stats(request: Request, student_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "teacher": return RedirectResponse("/login")
    teacher_id = session.get("id")

    student = db.query(Student).filter(Student.id == student_id).first()
    assignment = db.query(TeacherAssignment).filter(
        TeacherAssignment.teacher_id == teacher_id,
        TeacherAssignment.class_name == student.class_name
    ).first()
    if not assignment: return HTMLResponse("Нет доступа к ученику", status_code=403)

    results = db.query(Result, Test.title, Test.subject).join(Test).filter(Result.student_id == student.id).order_by(
        Result.id.desc()).all()

    if results:
        history = ", ".join([f"{r[1]} ({r[2]}): {r[0].grade}" for r in results])
        prompt = f"Ученик {student.login} имеет оценки: {history}. Дай краткий совет (до 3 предложений)."
        ai_advice = await ask_ai("Ты — репетитор.", prompt)
    else:
        ai_advice = "Ученик пока не проходил тесты."

    return templates.TemplateResponse(request=request, name="teacher/student_stats.html", context={
        "student": student, "results": results, "ai_advice": ai_advice
    })


@router.post("/teacher/generate")
async def generate_test(request: Request, title: str = Form(...), text_data: str = Form(...),
                        db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "teacher": return RedirectResponse("/login")
    teacher_id = session.get("id")

    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()

    prompt = f"""Ты — преподаватель {teacher.subject}. Составь РОВНО 5 вопросов по тексту, по 5 вариантов (A,B,C,D,E). В конце напиши 'ОТВЕТЫ:' и буквы подряд."""
    generated = await ask_ai(prompt, text_data)

    answers = ""
    lines = generated.split('\n')
    clean_content = []

    # СТРОГАЯ ВАЛИДАЦИЯ ЧЕРЕЗ REGEX
    for line in lines:
        if "ОТВЕТЫ:" in line.upper():
            match = re.search(r'ОТВЕТЫ:\s*([A-E](?:\s*[A-E]){4})', line.upper())
            if match:
                answers = "".join([c for c in match.group(1) if c in "ABCDE"])
            else:
                fallback = "".join([c for c in line.upper().split("ОТВЕТЫ:")[1].strip() if c in "ABCDE"])
                if len(fallback) == 5:
                    answers = fallback
        else:
            clean_content.append(line)

    if len(answers) != 5:
        return HTMLResponse("Ошибка: ИИ сгенерировал некорректный формат ответов. Попробуйте еще раз.", status_code=500)

    public_id = ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))

    new_test = Test(
        public_id=public_id, teacher_id=teacher_id, title=title, subject=teacher.subject,
        content="\n".join(clean_content).strip(), correct_answers=answers
    )
    db.add(new_test)
    db.commit()

    return RedirectResponse("/teacher", status_code=303)


@router.get("/teacher/test/{test_id}", response_class=HTMLResponse)
async def view_test(request: Request, test_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "teacher": return RedirectResponse("/login")
    teacher_id = session.get("id")

    test = db.query(Test).filter(Test.id == test_id, Test.teacher_id == teacher_id).first()
    if not test: return HTMLResponse("Тест не найден", status_code=404)
    return templates.TemplateResponse(request=request, name="teacher/edit_test.html", context={"test": test})


@router.post("/teacher/test/{test_id}/edit")
async def edit_test_ai(request: Request, test_id: int, prompt: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "teacher": return RedirectResponse("/login")
    teacher_id = session.get("id")

    test = db.query(Test).filter(Test.id == test_id, Test.teacher_id == teacher_id).first()
    if not test: return HTMLResponse("Тест не найден", status_code=404)

    sys_prompt = f"""Ты — эксперт по предмету {test.subject}. Перепиши тест по просьбе учителя.
Текущий текст теста:
{test.content}

ЖЕСТКИЕ ПРАВИЛА:
1. В тесте должно быть РОВНО 5 вопросов.
2. У каждого вопроса 5 вариантов ответа (A, B, C, D, E).
3. В самом конце напиши строку 'ОТВЕТЫ:' и перечисли ровно 5 правильных букв подряд (например: ОТВЕТЫ: A B C D E)."""

    generated = await ask_ai(sys_prompt, prompt)

    answers = test.correct_answers
    lines = generated.split('\n')
    clean_content = []

    # СТРОГАЯ ВАЛИДАЦИЯ ЧЕРЕЗ REGEX
    for line in lines:
        if "ОТВЕТЫ:" in line.upper():
            match = re.search(r'ОТВЕТЫ:\s*([A-E](?:\s*[A-E]){4})', line.upper())
            if match:
                answers = "".join([c for c in match.group(1) if c in "ABCDE"])
            else:
                fallback = "".join([c for c in line.upper().split("ОТВЕТЫ:")[1].strip() if c in "ABCDE"])
                if len(fallback) == 5:
                    answers = fallback
        else:
            clean_content.append(line)

    test.content = "\n".join(clean_content).strip()
    test.correct_answers = answers
    db.commit()

    return templates.TemplateResponse(request=request, name="teacher/edit_test.html",
                                      context={"test": test, "success": "Тест успешно обновлен!"})
