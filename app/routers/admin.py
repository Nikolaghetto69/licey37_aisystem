from fastapi import APIRouter, Request, Form, Depends, Cookie
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database import SessionLocal
from app.models import Teacher, Student, TeacherAssignment, Ticket, Result, Test
from app.ai_service import ask_ai
import random
import string
import json

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(request: Request, admin_role: str = Cookie(None), chat_history: str = Cookie(None),
                          db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")

    teachers = db.query(Teacher).all()
    students = db.query(Student).all()
    assignments = db.query(TeacherAssignment, Teacher.name).join(Teacher).all()
    tickets = db.query(Ticket).order_by(Ticket.id.desc()).all()

    # Данные для графиков
    class_avg_data = db.query(Student.class_name, func.avg(Result.grade)).join(Result).group_by(
        Student.class_name).all()
    class_labels = [row[0] for row in class_avg_data]
    class_scores = [round(row[1], 1) for row in class_avg_data]

    ticket_status_counts = db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all()
    ticket_labels = [row[0] for row in ticket_status_counts]
    ticket_counts = [row[1] for row in ticket_status_counts]

    history = json.loads(chat_history) if chat_history else []

    return templates.TemplateResponse(request=request, name="admin/dashboard.html", context={
        "teachers": teachers, "students": students, "assignments": assignments, "tickets": tickets,
        "chat_history": history,
        "class_labels": class_labels, "class_scores": class_scores,
        "ticket_labels": ticket_labels, "ticket_counts": ticket_counts
    })


# === МАРШРУТ ДЛЯ ОТКРЫТИЯ ЗАЯВКИ ===
@router.get("/admin/ticket/{ticket_id}", response_class=HTMLResponse)
async def admin_view_ticket(request: Request, ticket_id: int, admin_role: str = Cookie(None),
                            db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")

    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket: return HTMLResponse("Заявка не найдена", status_code=404)

    # Генерируем рекомендацию от ИИ, если ее еще нет
    if not ticket.ai_recommendation:
        prompt = f"Проблема: {ticket.description}. Предложи краткий план решения (до 3 предложений) для администратора школы."
        ai_advice = await ask_ai("Ты — опытный администратор.", prompt)
        ticket.ai_recommendation = ai_advice
        db.commit()

    return templates.TemplateResponse(request=request, name="admin/ticket_view.html", context={"ticket": ticket})


# === МАРШРУТ ДЛЯ ОБНОВЛЕНИЯ СТАТУСА ЗАЯВКИ ===
@router.post("/admin/ticket/{ticket_id}/status")
async def update_ticket_status(ticket_id: int, status: str = Form(...), admin_role: str = Cookie(None),
                               db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket:
        ticket.status = status
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.get("/admin/teacher/{teacher_id}", response_class=HTMLResponse)
async def admin_teacher_profile(request: Request, teacher_id: int, admin_role: str = Cookie(None),
                                db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    tests = db.query(Test).filter(Test.teacher_id == teacher_id).all()
    test_ids = [t.id for t in tests]
    results_count = db.query(Result).filter(Result.test_id.in_(test_ids)).count()
    return templates.TemplateResponse(request=request, name="admin/teacher_profile.html", context={
        "teacher": teacher, "tests": tests, "results_count": results_count
    })


@router.get("/admin/student/{student_id}", response_class=HTMLResponse)
async def admin_student_profile(request: Request, student_id: int, admin_role: str = Cookie(None),
                                db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")
    student = db.query(Student).filter(Student.id == student_id).first()
    results = db.query(Result, Test.title, Test.subject).join(Test).filter(Result.student_id == student_id).all()

    if results:
        grades_str = ", ".join([f"{r[1]} ({r[2]}): {r[0].grade}" for r in results])
        ai_advice = await ask_ai("Ты — аналитик.",
                                 f"Ученик {student.login} имеет оценки: {grades_str}. Оцени его эффективность и дай совет (до 3 предложений).")
    else:
        ai_advice = "Нет данных для анализа."

    return templates.TemplateResponse(request=request, name="admin/student_profile.html", context={
        "student": student, "results": results, "ai_advice": ai_advice
    })


# Очистка чата
@router.get("/admin/clear_chat")
async def clear_chat():
    response = RedirectResponse("/admin", status_code=303)
    # Удаляем куки, устанавливая им пустое значение и срок жизни в прошлом
    response.delete_cookie("chat_history", path="/")
    response.set_cookie(key="chat_history", value="", max_age=0, path="/")
    return response

# === ЧАТ С ИИ (СОЗДАНИЕ УЧИТЕЛЕЙ И НАЗНАЧЕНИЯ) ===
@router.post("/admin/chat", response_class=HTMLResponse)
async def admin_chat(request: Request, admin_role: str = Cookie(None), chat_history: str = Cookie(None),
                     user_message: str = Form(...), db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")

    history = json.loads(chat_history) if chat_history else []
    history.append({"role": "user", "content": user_message})

    context = "\n".join([f"{m['role']}: {m['content']}" for m in history[-5:]])
    prompt = f"""Ты — умный администратор школы. Проанализируй историю диалога и ответь пользователю.
История:
{context}

Если пользователь просит создать учителя или назначить классы, верни JSON с действием.
Если это просто вопрос, ответь текстом."""

    ai_response = await ask_ai(prompt, user_message)

    # Обработка JSON-команд от ИИ
    if "{" in ai_response and "}" in ai_response:
        try:
            clean_json = ai_response[ai_response.find('{'):ai_response.rfind('}') + 1]
            data = json.loads(clean_json)
            if "action" in data and data["action"] in ["create_teacher", "assign_classes"]:
                classes_list = [c.strip() for c in data.get("classes", "").split(",")]
                if data["action"] == "create_teacher":
                    prefix = "T_ENG_" if data["subject"] == "Английский язык" else "T_MATH_"
                    existing = db.query(Teacher).filter(Teacher.login.like(f"{prefix}%")).all()
                    login = f"{prefix}{len(existing) + 1}"
                    password = ''.join(random.choices(string.ascii_letters + string.digits, k=8))

                    new_teacher = Teacher(login=login, password=password, name=data["name"], subject=data["subject"])
                    db.add(new_teacher)
                    db.commit()
                    for cls in classes_list:
                        db.add(TeacherAssignment(teacher_id=new_teacher.id, class_name=cls, subject=data["subject"]))
                    db.commit()
                    ai_response = f"✅ Создан учитель {data['name']}. Логин: {login}, Пароль: {password}, Классы: {data.get('classes')}"
                elif data["action"] == "assign_classes":
                    teacher = db.query(Teacher).filter(Teacher.name.like(f"%{data['name']}%")).first()
                    if teacher:
                        for cls in classes_list:
                            db.add(TeacherAssignment(teacher_id=teacher.id, class_name=cls, subject=data["subject"]))
                        db.commit()
                        ai_response = f"✅ Учитель {teacher.name} назначен на классы: {data.get('classes')}"
        except:
            pass

    history.append({"role": "assistant", "content": ai_response})
    history_cookie = json.dumps(history[-20:])

    # Перезапрашиваем данные для дашборда
    teachers = db.query(Teacher).all()
    students = db.query(Student).all()
    assignments = db.query(TeacherAssignment, Teacher.name).join(Teacher).all()
    tickets = db.query(Ticket).order_by(Ticket.id.desc()).all()

    class_avg_data = db.query(Student.class_name, func.avg(Result.grade)).join(Result).group_by(
        Student.class_name).all()
    class_labels = [row[0] for row in class_avg_data]
    class_scores = [round(row[1], 1) for row in class_avg_data]

    ticket_status_counts = db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all()
    ticket_labels = [row[0] for row in ticket_status_counts]
    ticket_counts = [row[1] for row in ticket_status_counts]

    response = templates.TemplateResponse(request=request, name="admin/dashboard.html", context={
        "teachers": teachers, "students": students, "assignments": assignments, "tickets": tickets,
        "chat_history": history,
        "class_labels": class_labels, "class_scores": class_scores,
        "ticket_labels": ticket_labels, "ticket_counts": ticket_counts
    })
    response.set_cookie(key="chat_history", value=history_cookie, max_age=3600)
    return response


# === УПРАВЛЕНИЕ НАЗНАЧЕНИЯМИ ===
@router.post("/admin/assignment/delete")
async def delete_assignment(assignment_id: int = Form(...), admin_role: str = Cookie(None),
                            db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")
    assignment = db.query(TeacherAssignment).filter(TeacherAssignment.id == assignment_id).first()
    if assignment:
        db.delete(assignment)
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/assignment/add")
async def add_assignment(teacher_id: int = Form(...), class_name: str = Form(...), subject: str = Form(...),
                         admin_role: str = Cookie(None), db: Session = Depends(get_db)):
    if admin_role != "true": return RedirectResponse("/login")
    existing = db.query(TeacherAssignment).filter(
        TeacherAssignment.class_name == class_name,
        TeacherAssignment.subject == subject
    ).first()

    if not existing:
        db.add(TeacherAssignment(teacher_id=teacher_id, class_name=class_name, subject=subject))
        db.commit()
    return RedirectResponse("/admin", status_code=303)
