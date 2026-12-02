from fastapi import FastAPI
from fastapi.templating import Jinja2Templates
import uvicorn
import os
from app.database import init_db
from app.routers import auth, teacher, student, admin, guest

app = FastAPI(title="Лицей 37: AI-Экосистема")
templates = Jinja2Templates(directory="templates")

# Инициализация БД при старте
@app.on_event("startup")
def startup():
    init_db()

# Подключение контроллеров (роутеров)
app.include_router(auth.router)
app.include_router(teacher.router)
app.include_router(student.router)
app.include_router(admin.router)
app.include_router(guest.router)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))