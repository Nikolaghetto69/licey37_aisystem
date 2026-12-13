from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from app.database import SessionLocal
from app.models import Teacher, Student

router = APIRouter()
templates = Jinja2Templates(directory="templates")

# Секретный ключ для подписи куки (в реальном проекте хранить в .env)
SECRET_KEY = "licey37_secret_key_2024_protected"
serializer = URLSafeTimedSerializer(SECRET_KEY)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Функция проверки подписанной сессии (Именно её не хватало!)
def get_session_data(request: Request):
    session_cookie = request.cookies.get("session_data")
    if not session_cookie:
        return None
    try:
        # Подпись действительна 1 час (3600 секунд)
        data = serializer.loads(session_cookie, max_age=3600)
        return data
    except (BadSignature, SignatureExpired):
        return None

@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html")

@router.post("/login")
async def login_user(request: Request, login: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    input_login = login.strip().lower()
    input_pass = password.strip()

    # 1. Админ
    if input_login == "admin37li" and input_pass == "37liceytop":
        token = serializer.dumps({"role": "admin"})
        response = RedirectResponse(url="/admin", status_code=303)
        response.set_cookie(key="session_data", value=token, httponly=True)
        return response

    # 2. Учитель
    teacher = db.query(Teacher).filter(func.lower(Teacher.login) == input_login, Teacher.password == input_pass).first()
    if teacher:
        token = serializer.dumps({"role": "teacher", "id": teacher.id})
        response = RedirectResponse(url="/teacher", status_code=303)
        response.set_cookie(key="session_data", value=token, httponly=True)
        return response

    # 3. Ученик
    student = db.query(Student).filter(func.lower(Student.login) == input_login, Student.password == input_pass).first()
    if student:
        token = serializer.dumps({"role": "student", "id": student.id})
        response = RedirectResponse(url="/student", status_code=303)
        response.set_cookie(key="session_data", value=token, httponly=True)
        return response

    return templates.TemplateResponse(request=request, name="login.html", context={"error": "Неверный логин или пароль"})

@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie("session_data")
    return response
