from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database import SessionLocal
from app.models import Teacher, Student, TeacherAssignment, Ticket, Result, Test
from app.ai_service import ask_ai
from app.routers.auth import get_session_data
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
async def admin_dashboard(request: Request, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")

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

    # Безопасная история чата (в куки храним ID, а не весь текст, но для простоты пока оставим в куки)
    chat_history = request.cookies.get("chat_history")
    history = json.loads(chat_history) if chat_history else []

    return templates.TemplateResponse(request=request, name="admin/dashboard.html", context={
        "teachers": teachers, "students": students, "assignments": assignments, "tickets": tickets,
        "chat_history": history,
        "class_labels": class_labels, "class_scores": class_scores,
        "ticket_labels": ticket_labels, "ticket_counts": ticket_counts
    })


@router.post("/admin/chat", response_class=HTMLResponse)
async def admin_chat(request: Request, user_message: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")

    chat_history = request.cookies.get("chat_history")
    history = json.loads(chat_history) if chat_history else []
    history.append({"role": "user", "content": user_message})

    context = "\n".join([f"{m['role']}: {m['content']}" for m in history[-5:]])
    prompt = f"""Ты — умный администратор школы. Проанализируй историю диалога и ответь пользователю.
История:
{context}

Если пользователь просит создать учителя или назначить классы, верни JSON с действием.
Если это просто вопрос, ответь текстом."""

    ai_response = await ask_ai(prompt, user_message)

    # (Здесь логика обработки JSON от ИИ для создания учителя - оставлена как была)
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
        except:
            pass

    history.append({"role": "assistant", "content": ai_response})
    history_cookie = json.dumps(history[-20:])

    # Перезапрашиваем данные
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
    response.set_cookie(key="chat_history", value=history_cookie, max_age=3600, httponly=True)
    return response
