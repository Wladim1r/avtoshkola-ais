from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.dependencies import Actor, Uow, service
from app.application.dto import (
    AttendanceView,
    CompleteLessonInput,
    ExamInput,
    LessonInput,
    ReasonInput,
    RescheduleInput,
    Slot,
)
from app.application.learning import LearningService
from app.application.scheduling import ScheduleService
from app.domain.entities import Application, Attendance, ExamAttempt, Lesson, Role, Student

router = APIRouter(tags=["Расписание и экзамены"])


@router.get("/lessons", response_model=list[Lesson])
def lessons(starts_at: datetime, ends_at: datetime, request: Request, uow: Uow, actor: Actor):
    return service(ScheduleService, request, uow, actor).visible_lessons(starts_at, ends_at)


@router.post("/lessons", response_model=Lesson, status_code=201)
def book(data: LessonInput, request: Request, uow: Uow, actor: Actor):
    return service(ScheduleService, request, uow, actor).book(data)


@router.post("/lessons/slots", response_model=list[Slot])
def slots(
    data: LessonInput, request: Request, uow: Uow, actor: Actor, limit: int = Query(5, ge=1, le=20)
):
    return service(ScheduleService, request, uow, actor).slots(data, limit)


@router.get("/lessons/{lesson_id}/reschedule-slots", response_model=list[Slot])
def reschedule_slots(
    lesson_id: UUID, request: Request, uow: Uow, actor: Actor, limit: int = Query(5, ge=1, le=20)
):
    return service(ScheduleService, request, uow, actor).reschedule_slots(lesson_id, limit)


@router.post("/lessons/{lesson_id}/reschedule", response_model=Lesson)
def reschedule(lesson_id: UUID, data: RescheduleInput, request: Request, uow: Uow, actor: Actor):
    return service(ScheduleService, request, uow, actor).reschedule(lesson_id, data)


@router.post("/lessons/{lesson_id}/cancel", response_model=Lesson)
def cancel(lesson_id: UUID, data: ReasonInput, request: Request, uow: Uow, actor: Actor):
    return service(ScheduleService, request, uow, actor).cancel(lesson_id, data.reason)


@router.get("/lessons/{lesson_id}/attendance", response_model=list[AttendanceView])
def attendance(lesson_id: UUID, request: Request, uow: Uow, actor: Actor):
    schedule = service(ScheduleService, request, uow, actor)
    lesson = uow.repository.get(Lesson, lesson_id)
    schedule.access(lesson, instructor_allowed=True)
    records = uow.repository.find(Attendance, lesson_id=lesson.id)

    if actor.role == Role.STUDENT:
        records = [a for a in records if a.student_id == actor.student_id]

    result = []

    for record in records:
        student = uow.repository.get(Student, record.student_id)
        application = uow.repository.get(Application, student.application_id)
        result.append(
            AttendanceView(
                student_id=student.id,
                full_name=application.full_name,
                present=record.present,
            )
        )

    return result


@router.post("/lessons/{lesson_id}/complete", response_model=Lesson)
def complete(lesson_id: UUID, data: CompleteLessonInput, request: Request, uow: Uow, actor: Actor):
    return service(ScheduleService, request, uow, actor).complete(lesson_id, data)


@router.post("/students/{student_id}/exams", response_model=ExamAttempt, status_code=201)
def exam(student_id: UUID, data: ExamInput, request: Request, uow: Uow, actor: Actor):
    return service(LearningService, request, uow, actor).exam(student_id, data)


@router.post("/exams/{attempt_id}/annul", response_model=ExamAttempt)
def annul(attempt_id: UUID, data: ReasonInput, request: Request, uow: Uow, actor: Actor):
    return service(LearningService, request, uow, actor).annul(attempt_id, data.reason)
