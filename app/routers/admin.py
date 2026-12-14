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

# === ГЛАВНАЯ СТРАНИЦА АДМИНА ===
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

# === ОЧИСТКА ЧАТА ===
@router.get("/admin/clear_chat")
async def clear_chat():
    response = RedirectResponse("/admin", status_code=303)
    response.delete_cookie("chat_history", path="/")
    response.delete_cookie("chat_history", path="/admin")
    response.set_cookie(key="chat_history", value="[]", max_age=0, path="/", httponly=True)
    return response

# === ПРОСМОТР ПРОФИЛЯ УЧИТЕЛЯ (Именно этого не хватало!) ===
@router.get("/admin/teacher/{teacher_id}", response_class=HTMLResponse)
async def admin_teacher_profile(request: Request, teacher_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if not teacher: return HTMLResponse("Учитель не найден", status_code=404)
    
    tests = db.query(Test).filter(Test.teacher_id == teacher_id).all()
    test_ids = [t.id for t in tests]
    results_count = db.query(Result).filter(Result.test_id.in_(test_ids)).count()
    
    return templates.TemplateResponse(request=request, name="admin/teacher_profile.html", context={
        "teacher": teacher, "tests": tests, "results_count": results_count
    })

# === ПРОСМОТР ПРОФИЛЯ УЧЕНИКА ===
@router.get("/admin/student/{student_id}", response_class=HTMLResponse)
async def admin_student_profile(request: Request, student_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student: return HTMLResponse("Ученик не найден", status_code=404)
    
    results = db.query(Result, Test.title, Test.subject).join(Test).filter(Result.student_id == student_id).all()
    
    if results:
        grades_str = ", ".join([f"{r[1]} ({r[2]}): {r[0].grade}" for r in results])
        ai_advice = await ask_ai("Ты — аналитик.", f"Ученик {student.login} имеет оценки: {grades_str}. Оцени его эффективность и дай совет (до 3 предложений).")
    else:
        ai_advice = "Нет данных для анализа."

    return templates.TemplateResponse(request=request, name="admin/student_profile.html", context={
        "student": student, "results": results, "ai_advice": ai_advice
    })

# === УДАЛЕНИЕ УЧИТЕЛЯ ===
@router.post("/admin/teacher/{teacher_id}/delete")
async def delete_teacher(request: Request, teacher_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if teacher:
        db.query(TeacherAssignment).filter(TeacherAssignment.teacher_id == teacher_id).delete()
        tests = db.query(Test).filter(Test.teacher_id == teacher_id).all()
        for test in tests:
            db.query(Result).filter(Result.test_id == test.id).delete()
            db.delete(test)
        db.delete(teacher)
        db.commit()
    
    return RedirectResponse("/admin", status_code=303)

# === ОТКРЫТИЕ И УДАЛЕНИЕ ЗАЯВОК ===
@router.get("/admin/ticket/{ticket_id}", response_class=HTMLResponse)
async def admin_view_ticket(request: Request, ticket_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket: return HTMLResponse("Заявка не найдена", status_code=404)

    if not ticket.ai_recommendation:
        prompt = f"Проблема: {ticket.description}. Предложи краткий план решения (до 3 предложений) для администратора школы."
        ai_advice = await ask_ai("Ты — опытный администратор.", prompt)
        ticket.ai_recommendation = ai_advice
        db.commit()

    return templates.TemplateResponse(request=request, name="admin/ticket_view.html", context={"ticket": ticket})

@router.post("/admin/ticket/{ticket_id}/status")
async def update_ticket_status(request: Request, ticket_id: int, status: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket:
        ticket.status = status
        db.commit()
    return RedirectResponse("/admin", status_code=303)

@router.post("/admin/ticket/{ticket_id}/delete")
async def delete_ticket(request: Request, ticket_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket:
        db.delete(ticket)
        db.commit()
    return RedirectResponse("/admin", status_code=303)

# === УПРАВЛЕНИЕ НАЗНАЧЕНИЯМИ ===
@router.post("/admin/assignment/delete")
async def delete_assignment(request: Request, assignment_id: int = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    assignment = db.query(TeacherAssignment).filter(TeacherAssignment.id == assignment_id).first()
    if assignment:
        db.delete(assignment)
        db.commit()
    return RedirectResponse("/admin", status_code=303)

@router.post("/admin/assignment/add")
async def add_assignment(request: Request, teacher_id: int = Form(...), class_name: str = Form(...), subject: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")
    existing = db.query(TeacherAssignment).filter(TeacherAssignment.class_name == class_name, TeacherAssignment.subject == subject).first()
    if not existing:
        db.add(TeacherAssignment(teacher_id=teacher_id, class_name=class_name, subject=subject))
        db.commit()
    return RedirectResponse("/admin", status_code=303)

# === ИИ-ЧАТ (СОЗДАНИЕ УЧИТЕЛЕЙ, УЧЕНИКОВ, УДАЛЕНИЕ) ===
@router.post("/admin/chat", response_class=HTMLResponse)
async def admin_chat(request: Request, user_message: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin": return RedirectResponse("/login")

    chat_history = request.cookies.get("chat_history")
    history = json.loads(chat_history) if chat_history else []
    history.append({"role": "user", "content": user_message})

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
