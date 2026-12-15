from sqlalchemy import Column, Integer, String, ForeignKey, DateTime
from sqlalchemy.orm import declarative_base
from datetime import datetime

Base = declarative_base()


class Teacher(Base):
    __tablename__ = "teachers"
    id = Column(Integer, primary_key=True, index=True)
    login = Column(String, unique=True, index=True)
    password = Column(String)
    name = Column(String)
    subject = Column(String)


class TeacherAssignment(Base):
    __tablename__ = "teacher_assignments"
    id = Column(Integer, primary_key=True, index=True)
    teacher_id = Column(Integer, ForeignKey("teachers.id"))
    class_name = Column(String, index=True)
    subject = Column(String)


class Student(Base):
    __tablename__ = "students"
    id = Column(Integer, primary_key=True, index=True)
    login = Column(String, unique=True, index=True)
    password = Column(String)
    class_name = Column(String, index=True)
    subgroup = Column(Integer)


class Test(Base):
    __tablename__ = "tests"
    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(10), unique=True, index=True)
    teacher_id = Column(Integer, ForeignKey("teachers.id"))
    title = Column(String)
    subject = Column(String)
    content = Column(String)
    correct_answers = Column(String)


class Result(Base):
    __tablename__ = "results"
    id = Column(Integer, primary_key=True, index=True)
    test_id = Column(Integer, ForeignKey("tests.id"))
    student_id = Column(Integer, ForeignKey("students.id"))
    score = Column(Integer)
    grade = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)  # <-- ВАЖНОЕ ПОЛЕ


class Ticket(Base):
    __tablename__ = "tickets"
    id = Column(Integer, primary_key=True, index=True)
    author_role = Column(String)
    author_name = Column(String)
    description = Column(String)
    status = Column(String, default="Новая")
    ai_recommendation = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
