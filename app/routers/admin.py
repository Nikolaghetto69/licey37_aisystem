from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timedelta
from app.database import SessionLocal
from app.models import Teacher, Student, TeacherAssignment, Ticket, Result, Test
from app.ai_service import ask_ai
from app.routers.auth import get_session_data, serializer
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


def load_signed_history(request: Request, cookie_name: str):
    raw = request.cookies.get(cookie_name)
    if not raw:
        return []
    try:
        return serializer.loads(raw, max_age=3600)
    except Exception:
        return []


@router.get("/admin", response_class=HTMLResponse)
async def admin_dashboard(request: Request, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")

    teachers = db.query(Teacher).all()
    students = db.query(Student).all()
    assignments = db.query(TeacherAssignment, Teacher.name).join(Teacher).all()
    tickets = db.query(Ticket).order_by(Ticket.id.desc()).all()

    now = datetime.utcnow()
    avg_day = db.query(func.avg(Result.grade)).filter(Result.created_at >= now - timedelta(days=1)).scalar() or 0
    avg_week = db.query(func.avg(Result.grade)).filter(Result.created_at >= now - timedelta(weeks=1)).scalar() or 0
    avg_month = db.query(func.avg(Result.grade)).filter(Result.created_at >= now - timedelta(days=30)).scalar() or 0
    avg_all = db.query(func.avg(Result.grade)).scalar() or 0

    subject_stats = db.query(Test.subject, func.avg(Result.grade)).join(Result).group_by(Test.subject).all()
    subject_labels = [r[0] for r in subject_stats]
    subject_scores = [round(r[1], 1) if r[1] else 0 for r in subject_stats]

    class_avg_data = db.query(Student.class_name, func.avg(Result.grade)).join(Result).group_by(Student.class_name).all()
    class_labels = [r[0] for r in class_avg_data]
    class_scores = [round(r[1], 1) if r[1] else 0 for r in class_avg_data]

    ticket_status_counts = db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all()
    ticket_labels = [r[0] for r in ticket_status_counts]
    ticket_counts = [r[1] for r in ticket_status_counts]

    history = load_signed_history(request, "chat_history")

    return templates.TemplateResponse(request=request, name="admin/dashboard.html", context={
        "teachers": teachers, "students": students, "assignments": assignments, "tickets": tickets,
        "chat_history": history,
        "class_labels": class_labels, "class_scores": class_scores,
        "subject_labels": subject_labels, "subject_scores": subject_scores,
        "ticket_labels": ticket_labels, "ticket_counts": ticket_counts,
        "avg_day": round(avg_day, 1), "avg_week": round(avg_week, 1),
        "avg_month": round(avg_month, 1), "avg_all": round(avg_all, 1),
    })


@router.get("/admin/clear_chat")
async def clear_chat():
    response = RedirectResponse("/admin", status_code=303)
    response.delete_cookie("chat_history", path="/")
    response.set_cookie(key="chat_history", value="", max_age=0, path="/", httponly=True)
    return response


@router.get("/admin/teacher/{teacher_id}", response_class=HTMLResponse)
async def admin_teacher_profile(request: Request, teacher_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    tests = db.query(Test).filter(Test.teacher_id == teacher_id).all()
    test_ids = [t.id for t in tests]
    results_count = db.query(Result).filter(Result.test_id.in_(test_ids)).count()
    return templates.TemplateResponse(request=request, name="admin/teacher_profile.html", context={
        "teacher": teacher, "tests": tests, "results_count": results_count
    })


@router.get("/admin/student/{student_id}", response_class=HTMLResponse)
async def admin_student_profile(request: Request, student_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    student = db.query(Student).filter(Student.id == student_id).first()
    results = db.query(Result, Test.title, Test.subject).join(Test).filter(Result.student_id == student_id).all()
    if results:
        grades_str = ", ".join([f"{r[1]} ({r[2]}): {r[0].grade}" for r in results])
        ai_advice = await ask_ai("Ты — аналитик.", f"Ученик {student.login} имеет оценки: {grades_str}. Оцени эффективность и дай совет.")
    else:
        ai_advice = "Нет данных."
    return templates.TemplateResponse(request=request, name="admin/student_profile.html", context={
        "student": student, "results": results, "ai_advice": ai_advice
    })


@router.post("/admin/teacher/{teacher_id}/delete")
async def delete_teacher(request: Request, teacher_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    teacher = db.query(Teacher).filter(Teacher.id == teacher_id).first()
    if teacher:
        db.query(TeacherAssignment).filter(TeacherAssignment.teacher_id == teacher_id).delete()
        for test in db.query(Test).filter(Test.teacher_id == teacher_id).all():
            db.query(Result).filter(Result.test_id == test.id).delete()
            db.delete(test)
        db.delete(teacher)
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.get("/admin/ticket/{ticket_id}", response_class=HTMLResponse)
async def admin_view_ticket(request: Request, ticket_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        return HTMLResponse("Заявка не найдена", status_code=404)
    if not ticket.ai_recommendation:
        ticket.ai_recommendation = await ask_ai("Ты — администратор.", f"Проблема: {ticket.description}. Предложи решение (до 3 предложений).")
        db.commit()
    return templates.TemplateResponse(request=request, name="admin/ticket_view.html", context={"ticket": ticket})


@router.post("/admin/ticket/{ticket_id}/status")
async def update_ticket_status(request: Request, ticket_id: int, status: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket:
        ticket.status = status
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/ticket/{ticket_id}/delete")
async def delete_ticket(request: Request, ticket_id: int, db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if ticket:
        db.delete(ticket)
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/assignment/delete")
async def delete_assignment(request: Request, assignment_id: int = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    assignment = db.query(TeacherAssignment).filter(TeacherAssignment.id == assignment_id).first()
    if assignment:
        db.delete(assignment)
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/assignment/add")
async def add_assignment(request: Request, teacher_id: int = Form(...), class_name: str = Form(...), subject: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")
    existing = db.query(TeacherAssignment).filter(TeacherAssignment.class_name == class_name, TeacherAssignment.subject == subject).first()
    if not existing:
        db.add(TeacherAssignment(teacher_id=teacher_id, class_name=class_name, subject=subject))
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/chat", response_class=HTMLResponse)
async def admin_chat(request: Request, user_message: str = Form(...), db: Session = Depends(get_db)):
    session = get_session_data(request)
    if not session or session.get("role") != "admin":
        return RedirectResponse("/login")

    history = load_signed_history(request, "chat_history")
    history.append({"role": "user", "content": user_message})

    prompt = """Ты — администратор школы. Управляй учителями и учениками.
Если просят создать учителей: {"action": "create_teachers", "teachers": [{"name": "...", "subject": "...", "classes": ["8а"]}]}
Если просят создать одного ученика: {"action": "create_student", "class": "8а"}
Если просят создать несколько учеников: {"action": "create_students_batch", "class": "8а", "count": 30}
Если просят удалить учителя: {"action": "delete_teacher", "name": "..."}
Отвечай только JSON или текстом."""

    ai_response = await ask_ai(prompt, user_message)
    clean_text = ai_response.replace("```json", "").replace("```", "").strip()

    if "{" in clean_text and "}" in clean_text:
        try:
            data = json.loads(clean_text[clean_text.find('{'):clean_text.rfind('}') + 1])
            translit = {'а': 'A', 'б': 'B', 'в': 'V', 'г': 'G', 'с': 'S'}

            if data.get("action") == "create_teachers":
                created = []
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
                    created.append(f"{t_data['name']} ({login}/{password})")
                ai_response = "✅ Созданы: " + ", ".join(created)

            elif data.get("action") == "create_student":
                cls_name = data.get("class", "")
                count = db.query(Student).filter(Student.class_name == cls_name).count()
                login = f"37{cls_name[0]}{translit.get(cls_name[1], cls_name[1].upper())}{count + 1}"
                db.add(Student(login=login, password="123", class_name=cls_name, subgroup=1))
                db.commit()
                ai_response = f"✅ Создан ученик {login}"

            elif data.get("action") == "create_students_batch":
                cls_name = data.get("class", "")
                batch = int(data.get("count", 0))
                existing = db.query(Student).filter(Student.class_name == cls_name).count()
                logins = []
                for i in range(1, batch + 1):
                    login = f"37{cls_name[0]}{translit.get(cls_name[1], cls_name[1].upper())}{existing + i}"
                    db.add(Student(login=login, password="123", class_name=cls_name, subgroup=1 if (existing + i) % 2 != 0 else 2))
                    logins.append(login)
                db.commit()
                ai_response = f"✅ Создано {batch} учеников в {cls_name}. {logins[0]} ... {logins[-1]}"

            elif data.get("action") == "delete_teacher":
                teacher = db.query(Teacher).filter(Teacher.name.like(f"%{data['name']}%")).first()
                if teacher:
                    db.query(TeacherAssignment).filter(TeacherAssignment.teacher_id == teacher.id).delete()
                    for test in db.query(Test).filter(Test.teacher_id == teacher.id).all():
                        db.query(Result).filter(Result.test_id == test.id).delete()
                        db.delete(test)
                    db.delete(teacher)
                    db.commit()
                    ai_response = f"✅ Учитель {teacher.name} удален"
                else:
                    ai_response = "❌ Учитель не найден"
        except Exception:
            pass

    history.append({"role": "assistant", "content": ai_response})

    teachers = db.query(Teacher).all()
    students = db.query(Student).all()
    assignments = db.query(TeacherAssignment, Teacher.name).join(Teacher).all()
    tickets = db.query(Ticket).order_by(Ticket.id.desc()).all()

    now = datetime.utcnow()
    avg_day = db.query(func.avg(Result.grade)).filter(Result.created_at >= now - timedelta(days=1)).scalar() or 0
    avg_week = db.query(func.avg(Result.grade)).filter(Result.created_at >= now - timedelta(weeks=1)).scalar() or 0
    avg_month = db.query(func.avg(Result.grade)).filter(Result.created_at >= now - timedelta(days=30)).scalar() or 0
    avg_all = db.query(func.avg(Result.grade)).scalar() or 0

    subject_stats = db.query(Test.subject, func.avg(Result.grade)).join(Result).group_by(Test.subject).all()
    subject_labels = [r[0] for r in subject_stats]
    subject_scores = [round(r[1], 1) if r[1] else 0 for r in subject_stats]

    class_avg_data = db.query(Student.class_name, func.avg(Result.grade)).join(Result).group_by(Student.class_name).all()
    class_labels = [r[0] for r in class_avg_data]
    class_scores = [round(r[1], 1) if r[1] else 0 for r in class_avg_data]

    ticket_status_counts = db.query(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all()
    ticket_labels = [r[0] for r in ticket_status_counts]
    ticket_counts = [r[1] for r in ticket_status_counts]

    response = templates.TemplateResponse(request=request, name="admin/dashboard.html", context={
        "teachers": teachers, "students": students, "assignments": assignments, "tickets": tickets,
        "chat_history": history,
        "class_labels": class_labels, "class_scores": class_scores,
        "subject_labels": subject_labels, "subject_scores": subject_scores,
        "ticket_labels": ticket_labels, "ticket_counts": ticket_counts,
        "avg_day": round(avg_day, 1), "avg_week": round(avg_week, 1),
        "avg_month": round(avg_month, 1), "avg_all": round(avg_all, 1),
    })
    response.set_cookie(
        key="chat_history",
        value=serializer.dumps(history[-20:]),
        max_age=3600,
        httponly=True,
    )
    return response
