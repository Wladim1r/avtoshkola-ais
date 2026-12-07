from uuid import uuid4


def post(client, path, data, status=200):
    response = client.post(f"/api/v1{path}", json=data)
    assert response.status_code == status, response.text

    return response.json()


def upload(client, kind, clock, application_id=None, issued_on=None):
    data = {
        "kind": kind,
        "number": str(uuid4()),
        "issued_on": str(issued_on or clock.now().date()),
        "signed": "true",
    }

    if application_id:
        data["application_id"] = str(application_id)

    response = client.post(
        "/api/v1/evidence",
        data=data,
        files={"file": ("statement.pdf", b"%PDF-1.4\nSigned test statement", "application/pdf")},
    )
    assert response.status_code == 201, response.text

    return response.json()["id"]


def driving(seed, clock, hour=13, student_id=None):
    start = clock.now().replace(hour=hour - 3, minute=0, second=0, microsecond=0)

    return {
        "kind": "driving",
        "starts_at": start.isoformat(),
        "duration": 2,
        "instructor_id": str(seed.instructor.id),
        "car_id": str(seed.car.id),
        "student_id": str(student_id or seed.student.id),
    }


def theory(seed, clock, hour=11):
    return {
        "kind": "theory",
        "starts_at": clock.now().replace(hour=hour - 3).isoformat(),
        "duration": 2,
        "instructor_id": str(seed.instructor.id),
        "group_id": str(seed.group.id),
        "classroom_id": str(seed.classroom.id),
    }


def complete_training(client, seed, clock, instructor_client):
    theory_lesson = post(client, "/lessons", theory(seed, clock), 201)
    driving_lesson = post(client, "/lessons", driving(seed, clock), 201)
    clock.value = clock.value.replace(hour=13)
    evidence = upload(instructor_client, "theory_statement", clock)
    marks = [{"student_id": str(seed.student.id), "present": True}]
    post(
        instructor_client,
        f"/lessons/{theory_lesson['id']}/complete",
        {
            "attendance": marks,
            "evidence_id": evidence,
        },
    )
    post(client, f"/lessons/{driving_lesson['id']}/complete", {"attendance": marks})


def pass_exams(client, seed, clock):
    for kind in ("theory", "driving"):
        evidence = upload(client, "exam_statement", clock, seed.application.id)
        post(
            client,
            f"/students/{seed.student.id}/exams",
            {
                "kind": kind,
                "passed": True,
                "examined_on": str(clock.now().date()),
                "evidence_id": evidence,
            },
            201,
        )
