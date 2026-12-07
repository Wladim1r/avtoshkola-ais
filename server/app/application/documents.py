import hashlib
from dataclasses import asdict
from datetime import date
from functools import partial
from uuid import UUID, uuid4

from app.application.base import UseCase
from app.application.dto import RenderDocumentInput
from app.application.learning import LearningService
from app.application.ports import DocumentRenderer, ObjectStorage
from app.domain.entities import (
    Application,
    Attendance,
    Contract,
    Document,
    DocumentKind,
    Evidence,
    Lesson,
    Role,
    StorageDeletion,
    Student,
    StudentStatus,
    StudyGroup,
)
from app.domain.rules import require, validate_age

EVIDENCE_KINDS = {
    "contract",
    "payment",
    "theory_statement",
    "exam_statement",
    "guardian_consent",
    "order",
    "reference",
    "group_journal",
    "certificate",
    "supplement",
    "termination",
}


class DocumentService(UseCase):
    def __init__(self, *args, storage: ObjectStorage, renderer: DocumentRenderer, **kwargs):
        super().__init__(*args, **kwargs)

        self.storage = storage
        self.renderer = renderer

    def put(self, key: str, data: bytes, content_type: str):
        self.storage.put(key, data, content_type)
        self.uow.on_rollback(partial(self.storage.delete, key))

    def upload_evidence(
        self,
        kind: str,
        number: str,
        issued_on: date,
        application_id: UUID | None,
        data: bytes,
        content_type: str,
        signed: bool,
    ) -> Evidence:
        if kind == "theory_statement":
            self.roles(Role.INSTRUCTOR)
        else:
            self.admin()

        require(kind in EVIDENCE_KINDS, "Недопустимый вид основания")
        require(signed, "Нужен скан подписанного бумажного оригинала")
        require(issued_on <= self.today(), "Дата основания находится в будущем")
        require(bool(number.strip()) and len(number) <= 255, "Нужен номер основания")

        group_evidence = kind in ("theory_statement", "group_journal")
        require(group_evidence == (application_id is None), "Неверная привязка основания к делу")

        if application_id is not None:
            if kind == "reference":
                application = self.repo.get(Application, application_id, lock=True)
                require(
                    not application.blocked and not application.anonymized,
                    "Обработка данных недоступна",
                )
            else:
                self.writable(application_id)

        signatures = {
            "application/pdf": b"%PDF-",
            "image/png": b"\x89PNG\r\n\x1a\n",
            "image/jpeg": b"\xff\xd8\xff",
        }
        require(content_type in signatures, "Разрешены PDF, PNG, JPEG")
        require(
            data.startswith(signatures[content_type]), "Содержимое файла не соответствует формату"
        )

        evidence = Evidence(
            kind=kind,
            number=number.strip(),
            issued_on=issued_on,
            key="",
            sha256=hashlib.sha256(data).hexdigest(),
            content_type=content_type,
            created_by=self.actor.id,
            application_id=application_id,
            created_at=self.clock.now(),
        )
        evidence.key = f"evidence/{evidence.id}"
        self.put(evidence.key, data, content_type)
        self.repo.add(evidence)
        self.audit("evidence_uploaded", evidence, {"sha256": evidence.sha256})

        return evidence

    def render(self, kind: DocumentKind, data: RenderDocumentInput) -> Document:
        self.admin()

        context = {}
        year = 0
        contract = None

        if kind == DocumentKind.GROUP_JOURNAL:
            require(data.group_id is not None and data.contract_id is None, "Нужна группа")

            group = self.repo.get(StudyGroup, data.group_id)
            students = self.repo.find(Student, group_id=group.id)
            rows = []
            names = {}

            for student in students:
                application = self.repo.get(Application, student.application_id)
                require(not application.blocked, "Обработка данных участника группы приостановлена")

                if not application.anonymized:
                    rows.append({"full_name": application.full_name, "id": str(student.id)})
                    names[student.id] = application.full_name

            entries = []
            lessons = {lesson.id: lesson for lesson in self.repo.find(Lesson, group_id=group.id)}

            for attendance in self.repo.find(Attendance):
                if attendance.lesson_id not in lessons or attendance.student_id not in names:
                    continue

                lesson = lessons[attendance.lesson_id]
                presence = "не отмечено"

                if attendance.present is not None:
                    presence = "да" if attendance.present else "нет"

                entries.append(
                    {
                        "starts_at": lesson.starts_at.astimezone(self.timezone).strftime(
                            "%d.%m.%Y %H:%M"
                        ),
                        "kind": "Теория" if lesson.kind == "theory" else "Вождение",
                        "duration": lesson.duration,
                        "full_name": names[attendance.student_id],
                        "present": presence,
                        "status": lesson.status,
                    }
                )

            context = {"group": asdict(group), "students": rows, "entries": entries}
        else:
            require(data.contract_id is not None and data.group_id is None, "Нужен договор")

            contract = self.repo.get(Contract, data.contract_id, lock=True)
            application = self.repo.get(Application, contract.application_id)
            group = self.repo.get(StudyGroup, contract.group_id)

            require(
                not application.blocked and not application.anonymized,
                "Обработка данных недоступна",
            )
            require(
                application.archive_year == 0 or kind == DocumentKind.REFERENCE,
                "В архиве можно выдать справку",
            )
            year = contract.archive_year

            if kind == DocumentKind.CERTIFICATE:
                students = self.repo.find(Student, contract_id=contract.id)
                require(bool(students), "Нет личного дела ученика")

                student = students[0]
                learning = LearningService(self.uow, self.clock, self.timezone, self.actor)
                require(student.status == StudentStatus.ATTESTED, "Ученик не аттестован")
                require(learning.both_passed(student.id), "Не сданы обе части экзамена")
                validate_age(application.birth_date, application.category, self.today())
                existing = self.repo.find(Document, contract_id=contract.id, kind=kind)
                require(
                    not any(d.status == "signed" for d in existing),
                    "Свидетельство уже сформировано",
                    409,
                )

            context = {
                "application": asdict(application),
                "contract": asdict(contract),
                "group": asdict(group),
            }

        previous = self.repo.find(
            Document,
            kind=kind,
            contract_id=data.contract_id,
            group_id=data.group_id,
            status="draft",
        )

        if previous:
            document = self.repo.get(Document, previous[0].id, lock=True)
        else:
            number = self.repo.next_number(f"document_{kind}", self.today().year)

            if kind == DocumentKind.CONTRACT and contract is not None:
                number = contract.number

            document = Document(
                kind=kind,
                number=number,
                issued_on=self.today(),
                contract_id=contract.id if contract else None,
                group_id=data.group_id,
                archive_year=year,
            )

        context["document"] = asdict(document)
        docx, pdf = self.renderer.render(kind, context)

        for key in (document.docx_key, document.pdf_key):
            if key:
                self.repo.add(StorageDeletion(key=key))

        version = uuid4()
        document.docx_key = f"documents/{document.id}/{version}.docx"
        document.pdf_key = f"documents/{document.id}/{version}.pdf"
        self.put(
            document.docx_key,
            docx,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.put(document.pdf_key, pdf, "application/pdf")
        self.repo.add(document)
        self.audit("document_rendered", document)

        return document

    def sign(self, document_id: UUID, evidence_id: UUID) -> Document:
        self.admin()

        document = self.repo.get(Document, document_id, lock=True)
        require(document.status == "draft", "Подписывается только черновик")
        application_id = None

        if document.contract_id:
            contract = self.repo.get(Contract, document.contract_id)
            application = self.repo.get(Application, contract.application_id)
            require(
                not application.blocked and not application.anonymized,
                "Обработка данных недоступна",
            )
            require(
                document.archive_year == 0 or document.kind == DocumentKind.REFERENCE,
                "Архив доступен для чтения",
            )
            application_id = application.id

        evidence = self.evidence(evidence_id, document.kind, application_id)
        require(evidence.issued_on >= document.issued_on, "Основание датировано раньше документа")

        document.evidence_id = evidence.id
        document.status = "signed"
        self.audit("document_signed", document, {"sha256": evidence.sha256})

        return document

    def void(self, document_id: UUID, reason: str) -> Document:
        self.admin()

        document = self.repo.get(Document, document_id, lock=True)

        require(document.archive_year == 0, "Архив доступен только для чтения")
        require(document.status != "void", "Документ уже погашен")

        document.status = "void"
        document.void_reason = reason
        self.audit("document_voided", document, {"reason": reason})

        return document

    def download(self, document_id: UUID, format: str) -> tuple[bytes, str]:
        self.roles(Role.ADMIN, Role.STUDENT)

        document = self.repo.get(Document, document_id)

        if self.actor.role == Role.STUDENT:
            student = self.repo.get(Student, self.actor.student_id)
            require(document.contract_id == student.contract_id, "Нет доступа к документу", 403)

        require(format in ("pdf", "docx"), "Неизвестный формат")
        key = document.pdf_key if format == "pdf" else document.docx_key

        require(bool(key), "Файл удалён по сроку хранения", 410)

        return self.storage.get(key), format

    def download_evidence(self, evidence_id: UUID) -> tuple[bytes, str]:
        self.roles(Role.ADMIN)

        evidence = self.repo.get(Evidence, evidence_id)
        require(bool(evidence.key), "Файл удалён по сроку хранения", 410)
        data = self.storage.get(evidence.key)
        require(
            hashlib.sha256(data).hexdigest() == evidence.sha256,
            "Контрольная сумма не совпадает",
            409,
        )

        return data, evidence.content_type
