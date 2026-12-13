import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Base
from dotenv import load_dotenv

# Загружаем переменные из .env
load_dotenv()

# Получаем URL из настроек Render
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./licey37_v2.db")

# Настраиваем движок в зависимости от типа базы
if DATABASE_URL.startswith("postgresql://"):
    # Если это PostgreSQL, SQLAlchemy 2.1 автоматически использует psycopg (v3),
    # который мы установили через psycopg[binary]
    engine = create_engine(DATABASE_URL)
elif DATABASE_URL.startswith("postgresql+psycopg2://"):
    # На случай, если где-то остался старый URL с psycopg2
    engine = create_engine(DATABASE_URL)
else:
    # Для SQLite (локальная разработка)
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)
