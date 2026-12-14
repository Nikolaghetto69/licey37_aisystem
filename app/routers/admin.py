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
import re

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
    
    class_avg_data = db.query(Student.class_name, func.avg(Result.grade)).join(Result).group_by(Student.class_name).all()
    class_labels = [row[0] for row in class_avg_data]
    class_scores = [round(row[1], 1) for row in class_avg_data]

    ticket_status_counts = db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all()
    ticket_labels = [row[0] for row in ticket_status_counts]
    ticket_counts = [row[1] for row in ticket_status_counts]

    chat_history = request.cookies.get("chat_history")
    history = json.loads(chat_history) if chat_history else []

    return templates.TemplateResponse(request=request, name="admin/dashboard.html", context={
        "teachers": teachers, "students": students, "assignments": assignments, "tickets": tickets,
        "chat_history": history,
        "class_labels": class_labels, "class_scores": class_scores,
        "ticket_labels": ticket_labels, "ticket_counts": ticket_counts
    })

@router.get("/admin/clear_chat")
async def clear_chat():
    response = RedirectResponse("/admin", status_code=303)
    response.delete_cookie("chat_history", path="/")
    response.delete_cookie("chat_history", path="/admin")
    response.set_cookie(key="chat_history", value="[]", max_age=0, path="/", httponly=True)
    return response

@router.post("/admin/chat", response_class=HTMLResponse)
async def admin_chat(request: Request, user_message: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")

    chat_history = request.cookies.get("chat_history")
    history = json.loads(chat_history) if chat_history else []
    history.append({"role": "user", "content": user_message})

    # Обновленный промпт с поддержкой создания целого класса
    prompt = f"""Ты — администратор школы. Твоя задача — управлять учителями и учениками.
Если пользователь просит создать учителей, верни JSON:
{{"action": "create_teachers", "teachers": [{{"name": "Иванов И.И.", "subject": "Математика", "classes": ["8а"]}}]}}
Если пользователь просит создать одного ученика, верни JSON:
{{"action": "create_student", "class": "8а"}}
Если пользователь просит создать сразу несколько учеников (например, целый класс), верни JSON:
{{"action": "create_students_batch", "class": "8а", "count": 30}}
Если пользователь просит удалить учителя, верни JSON:
{{"action": "delete_teacher", "name": "Иванов И.И."}}
Если это просто вопрос, ответь текстом."""

    ai_response = await ask_ai(prompt, user_message)
    
    # Очистка ответа от Markdown-тегов
    clean_text = ai_response.replace("```json", "").replace("```", "").strip()
    
    if "{" in clean_text and "}" in clean_text:
        try:
            start = clean_text.find('{')
            end = clean_text.rfind('}') + 1
            data = json.loads(clean_text[start:end])
            
            if data.get("action") == "create_teachers":
                created_names = []
                for t_data in data.get("teachers", []):
                    prefix = "T_ENG_" if t_data["subject"] == "Английский язык" else "T_MATH_"
                    existing = db.query(Teacher).filter(Teacher.login.like(f"{prefix}%")).all()
                    login = f"{prefix}{len(existing) + 1}"
                    password = ''.join(random.choices(string.ascii_letters + string.digits, k=8))
                    
                    new_teacher = Teacher(login=login, password=password, name=t_data["name"], subject=t_data["subject"])
                    db.add(new_teacher)
                    db.commit()
                    
                    for cls in t_data.get("classes", []):
                        db.add(TeacherAssignment(teacher_id=new_teacher.id, class_name=cls, subject=t_data["subject"]))
                    db.commit()
                    created_names.append(f"{t_data['name']} (Логин: {login}, Пароль: {password})")
                
                ai_response = f"✅ Успешно созданы учителя:\n" + "\n".join(created_names)

            elif data.get("action") == "create_student":
                cls_name = data.get("class", "")
                count = db.query(Student).filter(Student.class_name == cls_name).count()
                new_number = count + 1
                
                translit = {'а': 'A', 'б': 'B', 'в': 'V', 'г': 'G', 'с': 'S'}
                number_part = cls_name[0]
                letter_part = translit.get(cls_name[1], cls_name[1].upper())
                login = f"37{number_part}{letter_part}{new_number}"
                
                new_student = Student(login=login, password="123", class_name=cls_name, subgroup=1 if new_number % 2 != 0 else 2)
                db.add(new_student)
                db.commit()
                ai_response = f"✅ Успешно создан ученик {login} в классе {cls_name}. Пароль: 123"

            elif data.get("action") == "create_students_batch":
                cls_name = data.get("class", "")
                batch_count = int(data.get("count", 0))
                
                if batch_count <= 0:
                    ai_response = "❌ Некорректное количество учеников."
                else:
                    # Находим текущее максимальное количество, чтобы продолжить нумерацию
                    existing_count = db.query(Student).filter(Student.class_name == cls_name).count()
                    
                    translit = {'а': 'A', 'б': 'B', 'в': 'V', 'г': 'G', 'с': 'S'}
                    number_part = cls_name[0]
                    letter_part = translit.get(cls_name[1], cls_name[1].upper())
                    
                    created_logins = []
                    for i in range(1, batch_count + 1):
                        new_number = existing_count + i
                        login = f"37{number_part}{letter_part}{new_number}"
                        
                        new_student = Student(login=login, password="123", class_name=cls_name, subgroup=1 if new_number % 2 != 0 else 2)
                        db.add(new_student)
                        created_logins.append(login)
                    
                    db.commit()
                    ai_response = f"✅ Успешно создано {batch_count} учеников в классе {cls_name}.\nЛогины: {created_logins[0]} ... {created_logins[-1]}. Пароль: 123"

            elif data.get("action") == "delete_teacher":
                teacher = db.query(Teacher).filter(Teacher.name.like(f"%{data['name']}%")).first()
                if teacher:
                    db.query(TeacherAssignment).filter(TeacherAssignment.teacher_id == teacher.id).delete()
                    tests = db.query(Test).filter(Test.teacher_id == teacher.id).all()
                    for test in tests:
                        db.query(Result).filter(Result.test_id == test.id).delete()
                        db.delete(test)
                    db.delete(teacher)
                    db.commit()
                    ai_response = f"✅ Учитель {teacher.name} и все его тесты удалены."
                else:
                    ai_response = f"❌ Учитель {data['name']} не найден."
                
        except Exception as e:
            pass

    history.append({"role": "assistant", "content": ai_response})
    history_cookie = json.dumps(history[-20:])
    
    teachers = db.query(Teacher).all()
    students = db.query(Student).all()
    assignments = db.query(TeacherAssignment, Teacher.name).join(Teacher).all()
    tickets = db.query(Ticket).order_by(Ticket.id.desc()).all()
    class_avg_data = db.query(Student.class_name, func.avg(Result.grade)).join(Result).group_by(Student.class_name).all()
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

# ... (Остальные маршруты удаления, назначения и т.д. остаются без изменений)
