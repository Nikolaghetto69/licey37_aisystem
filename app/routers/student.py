from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import Student, Test, Result, TeacherAssignment
from app.ai_service import ask_ai
from app.routers.auth import get_session_data
import json

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/student", response_class=HTMLResponse)
async def student_dashboard(request: Request, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "student": return RedirectResponse("/login")

    student_id = session.get("id")
    student = db.query(Student).filter(Student.id == student_id).first()
    results = db.query(Result, Test.title, Test.subject, Test.public_id).join(Test).filter(
        Result.student_id == student_id).order_by(Result.id.desc()).all()

    if results:
        grades_str = ", ".join([f"{r[1]}: {r[0].grade}" for r in results[:10]])
        ai_advice = await ask_ai("Ты — школьный психолог и репетитор.",
                                 f"Ученик {student.login} имеет оценки: {grades_str}. Дай краткий совет (до 3 предложений).")
    else:
        ai_advice = "Сдай первый тест, чтобы получить рекомендации от ИИ!"

    chat_history = request.cookies.get("student_chat")
    history = json.loads(chat_history) if chat_history else []

    return templates.TemplateResponse(request=request, name="student/dashboard.html", context={
        "student": student, "results": results, "ai_advice": ai_advice, "chat_history": history
    })


@router.post("/student/chat", response_class=HTMLResponse)
async def student_chat(request: Request, user_message: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "student": return RedirectResponse("/login")

    student_id = session.get("id")
    student = db.query(Student).filter(Student.id == student_id).first()

    sys_prompt = """Ты — AI-репетитор. Твоя задача — помогать ученику разобраться в теме.
КРИТИЧЕСКОЕ ПРАВИЛО: Ты НИКОГДА не даешь готовый ответ. Задавай наводящие вопросы, объясняй правила, приводи похожие примеры. Отвечай кратко (до 3-4 предложений)."""

    ai_response = await ask_ai(sys_prompt, f"Ученик спрашивает: {user_message}")

    chat_history = request.cookies.get("student_chat")
    history = json.loads(chat_history) if chat_history else []
    history.append({"user": user_message, "ai": ai_response})

    results = db.query(Result, Test.title, Test.subject, Test.public_id).join(Test).filter(
        Result.student_id == student.id).all()
    grades_str = ", ".join([f"{r[1]}: {r[0].grade}" for r in results[:10]]) if results else "Нет оценок"
    ai_advice = await ask_ai("Ты — психолог.", f"Оценки ученика: {grades_str}. Дай совет.")

    response = templates.TemplateResponse(request=request, name="student/dashboard.html", context={
        "student": student, "results": results, "ai_advice": ai_advice,
        "chat_history": history
    })
    response.set_cookie(key="student_chat", value=json.dumps(history[-10:]), max_age=3600, httponly=True)
    return response


@router.get("/student/enter_test", response_class=HTMLResponse)
async def enter_test_page(request: Request):
    session = get_session_data(request)
    if not session or session.get("role") != "student": return RedirectResponse("/login")
    return templates.TemplateResponse(request=request, name="student/enter_test.html", context={"error": None})


@router.post("/student/enter_test", response_class=HTMLResponse)
async def find_test(request: Request, public_id: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "student": return RedirectResponse("/login")

    student_id = session.get("id")
    student = db.query(Student).filter(Student.id == student_id).first()
    test = db.query(Test).filter(Test.public_id == public_id.strip().upper()).first()

    if not test:
        return templates.TemplateResponse(request=request, name="student/enter_test.html",
                                          context={"error": "Тест с таким ID не найден."})

    assignment = db.query(TeacherAssignment).filter(
        TeacherAssignment.teacher_id == test.teacher_id,
        TeacherAssignment.class_name == student.class_name
    ).first()

    if not assignment:
        return templates.TemplateResponse(request=request, name="student/enter_test.html", context={
            "error": "У вас нет доступа к этому тесту. Его создал учитель, который не ведет у вас уроки."})

    return RedirectResponse(f"/student/take/{test.id}", status_code=303)


@router.get("/student/take/{test_id}", response_class=HTMLResponse)
async def take_test(request: Request, test_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "student": return RedirectResponse("/login")

    test = db.query(Test).filter(Test.id == test_id).first()
    if not test: return HTMLResponse("Тест не найден", status_code=404)
    return templates.TemplateResponse(request=request, name="student/take_test.html", context={"test": test})


@router.post("/student/submit/{test_id}", response_class=HTMLResponse)
async def submit_test(request: Request, test_id: int, answers: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "student": return RedirectResponse("/login")

    student_id = session.get("id")
    test = db.query(Test).filter(Test.id == test_id).first()
    student = db.query(Student).filter(Student.id == student_id).first()

    clean_answers = answers.replace(" ", "").upper()
    correct = test.correct_answers.upper()

    if len(clean_answers) != len(correct):
        return HTMLResponse(f"Ошибка: введите {len(correct)} ответов.", status_code=400)

    score = sum(1 for i in range(len(correct)) if clean_answers[i] == correct[i])

    # Строгая логика оценок
    if score == 5:
        grade = 5
    elif score == 4:
        grade = 4
    elif score == 3:
        grade = 3
    else:
        grade = 2

    existing = db.query(Result).filter(Result.test_id == test.id, Result.student_id == student.id).first()
    if existing:
        existing.score = score
        existing.grade = grade
    else:
        db.add(Result(test_id=test.id, student_id=student.id, score=score, grade=grade))
    db.commit()

    ai_prompt = f"Ученик {student.login} прошел тест '{test.title}'.\nПравильные ответы: {correct}\nОтветы ученика: {clean_answers}\nОценка: {grade}.\nДай краткий разбор ошибок (до 3 предложений)."
    ai_advice = await ask_ai("Ты — эксперт по обучению.", ai_prompt)

    return templates.TemplateResponse(request=request, name="student/result.html", context={
        "test": test, "grade": grade, "score": score, "total": len(correct), "ai_advice": ai_advice
    })
