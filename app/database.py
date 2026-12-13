import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Base
from dotenv import load_dotenv

# Загружаем переменные из .env
load_dotenv()

# Получаем URL из настроек Render
_raw_url = os.getenv("DATABASE_URL", "sqlite:///./licey37_v2.db")

# ХИТРОСТЬ: Если это PostgreSQL, принудительно добавляем +psycopg2
# Это заставит SQLAlchemy использовать установленный psycopg2-binary, а не искать psycopg3
if _raw_url.startswith("postgresql://"):
    _raw_url = _raw_url.replace("postgresql://", "postgresql+psycopg2://", 1)

# Настраиваем движок
if _raw_url.startswith("postgresql"):
    engine = create_engine(_raw_url)
else:
    engine = create_engine(_raw_url, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)
