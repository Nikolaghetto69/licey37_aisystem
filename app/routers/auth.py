from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database import SessionLocal
from app.models import Teacher, Student

router = APIRouter()
templates = Jinja2Templates(directory="templates")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html")

@router.post("/login")
async def login_user(request: Request, login: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    # Приводим ввод к нижнему регистру для надежности
    input_login = login.strip().lower()
    input_pass = password.strip()

    # 1. Админ
    if input_login == "admin37li" and input_pass == "37liceytop":
        response = RedirectResponse(url="/admin", status_code=303)
        response.set_cookie(key="admin_role", value="true")
        return response

    # 2. Учитель (поиск без учета регистра)
    teacher = db.query(Teacher).filter(func.lower(Teacher.login) == input_login, Teacher.password == input_pass).first()
    if teacher:
        response = RedirectResponse(url="/teacher", status_code=303)
        response.set_cookie(key="teacher_id", value=str(teacher.id))
        return response

    # 3. Ученик (поиск без учета регистра)
    student = db.query(Student).filter(func.lower(Student.login) == input_login, Student.password == input_pass).first()
    if student:
        response = RedirectResponse(url="/student", status_code=303)
        response.set_cookie(key="student_id", value=str(student.id))
        return response

    # Если никого не нашли — показываем ошибку
    return templates.TemplateResponse(request=request, name="login.html", context={"error": "Неверный логин или пароль. Проверьте раскладку."})

@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("teacher_id")
    response.delete_cookie("student_id")
    response.delete_cookie("admin_role")
    return response