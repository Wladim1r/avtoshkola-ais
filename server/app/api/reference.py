from uuid import UUID

from fastapi import APIRouter, Request

from app.api.dependencies import Actor, Uow, service
from app.application.dto import (
    AbsenceInput,
    ActiveInput,
    CarInput,
    ClassroomInput,
    CurriculumInput,
    GroupInput,
    InstructorInput,
    InstructorStatusInput,
    MaintenanceInput,
    PolicyInput,
    ReferenceData,
    TariffInput,
)
from app.application.reference import ReferenceService
from app.domain.entities import (
    Attendance,
    Car,
    Category,
    Classroom,
    Curriculum,
    Instructor,
    InstructorAbsence,
    Lesson,
    Maintenance,
    Policy,
    Role,
    Student,
    StudyGroup,
    Tariff,
)
from app.domain.rules import require

router = APIRouter(tags=["Справочники и группы"])


@router.get("/reference", response_model=ReferenceData)
def reference(request: Request, uow: Uow, actor: Actor):
    return ReferenceData(
        policy=service(ReferenceService, request, uow, actor).policy(),
        categories=[category.value for category in Category],
    )


@router.put("/reference/policy", response_model=Policy)
def policy(data: PolicyInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).update_policy(data)


@router.get("/curricula", response_model=list[Curriculum])
def curricula(uow: Uow, actor: Actor):
    return uow.repository.find(Curriculum)


@router.post("/curricula", response_model=Curriculum, status_code=201)
def curriculum(data: CurriculumInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).create(Curriculum, data)


@router.put("/curricula/{entity_id}", response_model=Curriculum)
def update_curriculum(
    entity_id: UUID, data: CurriculumInput, request: Request, uow: Uow, actor: Actor
):
    return service(ReferenceService, request, uow, actor).update(Curriculum, entity_id, data)


@router.patch("/curricula/{entity_id}", response_model=Curriculum)
def curriculum_active(entity_id: UUID, data: ActiveInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).set_active(
        Curriculum, entity_id, data.active
    )


@router.get("/tariffs", response_model=list[Tariff])
def tariffs(uow: Uow, actor: Actor):
    return uow.repository.find(Tariff)


@router.post("/tariffs", response_model=Tariff, status_code=201)
def tariff(data: TariffInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).create(Tariff, data)


@router.put("/tariffs/{entity_id}", response_model=Tariff)
def update_tariff(entity_id: UUID, data: TariffInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).update(Tariff, entity_id, data)


@router.patch("/tariffs/{entity_id}", response_model=Tariff)
def tariff_active(entity_id: UUID, data: ActiveInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).set_active(Tariff, entity_id, data.active)


@router.get("/instructors", response_model=list[Instructor])
def instructors(uow: Uow, actor: Actor):
    return uow.repository.find(Instructor)


@router.post("/instructors", response_model=Instructor, status_code=201)
def instructor(data: InstructorInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).create(Instructor, data)


@router.put("/instructors/{entity_id}", response_model=Instructor)
def update_instructor(
    entity_id: UUID, data: InstructorInput, request: Request, uow: Uow, actor: Actor
):
    return service(ReferenceService, request, uow, actor).update(Instructor, entity_id, data)


@router.patch("/instructors/{instructor_id}/status", response_model=Instructor)
def instructor_status(
    instructor_id: UUID, data: InstructorStatusInput, request: Request, uow: Uow, actor: Actor
):
    return service(ReferenceService, request, uow, actor).instructor_status(
        instructor_id, data.status
    )


@router.post(
    "/instructors/{instructor_id}/absences", response_model=InstructorAbsence, status_code=201
)
def absence(instructor_id: UUID, data: AbsenceInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).absence(instructor_id, data)


@router.get("/instructors/{instructor_id}/absences", response_model=list[InstructorAbsence])
def absences(instructor_id: UUID, uow: Uow, actor: Actor):
    require(
        actor.role == Role.ADMIN or actor.instructor_id == instructor_id, "Недостаточно прав", 403
    )

    return uow.repository.find(InstructorAbsence, instructor_id=instructor_id)


@router.delete("/absences/{absence_id}", status_code=204)
def delete_absence(absence_id: UUID, request: Request, uow: Uow, actor: Actor):
    service(ReferenceService, request, uow, actor).remove_absence(absence_id)


@router.get("/cars", response_model=list[Car])
def cars(uow: Uow, actor: Actor):
    return uow.repository.find(Car)


@router.post("/cars", response_model=Car, status_code=201)
def car(data: CarInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).create(Car, data)


@router.put("/cars/{entity_id}", response_model=Car)
def update_car(entity_id: UUID, data: CarInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).update(Car, entity_id, data)


@router.patch("/cars/{entity_id}", response_model=Car)
def car_active(entity_id: UUID, data: ActiveInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).set_active(Car, entity_id, data.active)


@router.post("/cars/{car_id}/maintenance", response_model=Maintenance, status_code=201)
def maintenance(car_id: UUID, data: MaintenanceInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).maintenance(car_id, data.service_date)


@router.get("/cars/{car_id}/maintenance", response_model=list[Maintenance])
def maintenance_dates(car_id: UUID, uow: Uow, actor: Actor):
    return uow.repository.find(Maintenance, car_id=car_id)


@router.delete("/maintenance/{maintenance_id}", status_code=204)
def delete_maintenance(maintenance_id: UUID, request: Request, uow: Uow, actor: Actor):
    service(ReferenceService, request, uow, actor).remove_maintenance(maintenance_id)


@router.get("/classrooms", response_model=list[Classroom])
def classrooms(uow: Uow, actor: Actor):
    require(actor.role in (Role.ADMIN, Role.INSTRUCTOR, Role.STUDENT), "Недостаточно прав", 403)

    rooms = uow.repository.find(Classroom)

    if actor.role == Role.ADMIN:
        return rooms

    if actor.role == Role.INSTRUCTOR:
        lessons = uow.repository.find(Lesson, instructor_id=actor.instructor_id)
    else:
        attendance = uow.repository.find(Attendance, student_id=actor.student_id)
        lesson_ids = {record.lesson_id for record in attendance}
        lessons = [lesson for lesson in uow.repository.find(Lesson) if lesson.id in lesson_ids]

    room_ids = {lesson.classroom_id for lesson in lessons}

    return [room for room in rooms if room.id in room_ids]


@router.post("/classrooms", response_model=Classroom, status_code=201)
def classroom(data: ClassroomInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).create(Classroom, data)


@router.put("/classrooms/{entity_id}", response_model=Classroom)
def update_classroom(
    entity_id: UUID, data: ClassroomInput, request: Request, uow: Uow, actor: Actor
):
    return service(ReferenceService, request, uow, actor).update(Classroom, entity_id, data)


@router.patch("/classrooms/{entity_id}", response_model=Classroom)
def classroom_active(entity_id: UUID, data: ActiveInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).set_active(
        Classroom, entity_id, data.active
    )


@router.post("/groups", response_model=StudyGroup, status_code=201)
def create_group(data: GroupInput, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).group(data)


@router.get("/groups", response_model=list[StudyGroup])
def groups(uow: Uow, actor: Actor):
    require(actor.role in (Role.ADMIN, Role.INSTRUCTOR, Role.STUDENT), "Недостаточно прав", 403)

    if actor.role == Role.STUDENT:
        student = uow.repository.get(Student, actor.student_id)

        return [uow.repository.get(StudyGroup, student.group_id)]

    if actor.role == Role.INSTRUCTOR:
        return uow.repository.find(StudyGroup, instructor_id=actor.instructor_id)

    return uow.repository.find(StudyGroup)


@router.post("/groups/{group_id}/close", response_model=StudyGroup)
def close_group(group_id: UUID, request: Request, uow: Uow, actor: Actor):
    return service(ReferenceService, request, uow, actor).close_group(group_id)
