from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.models import Ticket
from app.ai_service import ask_ai
import json

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/guest", response_class=HTMLResponse)
async def guest_page(request: Request):
    return templates.TemplateResponse(request=request, name="guest/chat.html", context={"chat_history": []})


@router.post("/guest/chat", response_class=HTMLResponse)
async def guest_chat(request: Request, user_message: str = Form(...), db: Session = Depends(get_db)):
    # Просим ИИ проанализировать, является ли это жалобой
    analysis_prompt = """Проанализируй сообщение. Если пользователь жалуется на проблему или просит помочь с бытовым/техническим вопросом (например, сломалась мебель, не работает сайт), верни JSON: {"is_ticket": true, "summary": "Краткое описание проблемы"}.
    Если это просто вопрос (например, "как записаться в школу?"), верни {"is_ticket": false}.
    Верни ТОЛЬКО JSON."""

    analysis = await ask_ai(analysis_prompt, user_message)

    is_ticket = False
    ticket_summary = ""

    try:
        clean_json = analysis.replace("```json", "").replace("```", "").strip()
        if "{" in clean_json:
            start = clean_json.find('{')
            end = clean_json.rfind('}') + 1
            data = json.loads(clean_json[start:end])
            is_ticket = data.get("is_ticket", False)
            ticket_summary = data.get("summary", user_message)
    except:
        pass  # Если ИИ не выдал JSON, обрабатываем как обычный вопрос

    if is_ticket:
        # Создаем заявку
        new_ticket = Ticket(author_role="guest", author_name="Родитель (гость)", description=ticket_summary,
                            status="Новая")
        db.add(new_ticket)
        db.commit()
        ai_response = f"✅ Я зафиксировал вашу проблему и передал её администрации. Описание заявки: {ticket_summary}. Специалист свяжется с вами в ближайшее время."
    else:
        # Обычный диалог
        sys_prompt = "Ты — вежливый AI-помощник лицея. Отвечай на вопросы родителей кратко и по делу."
        ai_response = await ask_ai(sys_prompt, user_message)

    return templates.TemplateResponse(request=request, name="guest/chat.html", context={
        "chat_history": [{"user": user_message, "ai": ai_response}]
    })