// Описание данных, которыми обмениваются клиент и сервер.
// Названия полей совпадают с контрактом бэкенда docs/openapi.yml.
// Даты приходят строками в формате ISO: "2026-12-05" или "2026-12-05T10:00:00+03:00".

export type Role = 'admin' | 'instructor' | 'student' | 'director';

/** Учётная запись — то, что возвращают /auth/login и /auth/me. */
export interface Account {
  id: string;
  login: string;
  full_name: string;
  role: Role;
  email: string | null;
  status: string;
  must_change_password: boolean; // true — при первом входе нужно сменить пароль
  student_id: string | null; // заполнено у ученика
  instructor_id: string | null; // заполнено у инструктора
}

export interface Application {
  id: string;
  number: string;
  full_name: string;
  birth_date: string | null;
  phone: string;
  category: string;
  expected_end: string;
  email: string | null;
  identity_type: string | null;
  identity_series: string | null;
  identity_number: string | null;
  identity_date: string | null;
  medical_number: string | null;
  medical_issued: string | null;
  status: string;
  rejection_reason: string | null;
  created_at: string;
  anonymized: boolean; // true — персональные данные удалены, дело обезличено
}

export interface Contract {
  id: string;
  number: string;
  application_id: string;
  group_id: string;
  amount: string; // денежные суммы сервер передаёт строкой: "5000.00"
  signed_on: string | null;
  status: string;
  ended_on: string | null;
  refund: string;
}

export interface Payment {
  id: string;
  contract_id: string;
  amount: string;
  paid_on: string;
  reference: string;
}

export interface Student {
  id: string;
  archive_year: number;
  application_id: string;
  contract_id: string;
  group_id: string;
  status: string;
  completed_on: string | null;
}

/** Личное дело ученика: /students/{id} отдаёт ученика вместе с заявкой и договором. */
export interface StudentFile {
  student: Student;
  application: Application;
  contract: Contract;
}

export interface Progress {
  student_id: string;
  theory_hours: number;
  driving_hours: number;
  theory_required: number;
  driving_required: number;
  eligible: boolean; // true — часы набраны, к экзамену допущен
}

export interface ExamAttempt {
  id: string;
  student_id: string;
  kind: string;
  attempt_number: number;
  examined_on: string;
  passed: boolean;
  annulled_reason: string | null;
}

export interface Curriculum {
  id: string;
  name: string;
  category: string;
  theory_hours: number;
  driving_hours: number;
  active: boolean;
}

export interface Tariff {
  id: string;
  name: string;
  category: string;
  amount: string;
  active: boolean;
}

export interface Instructor {
  id: string;
  full_name: string;
  email: string | null;
  categories: string[];
  status: string;
}

export interface Absence {
  id: string;
  instructor_id: string;
  starts_at: string;
  ends_at: string;
}

export interface Car {
  id: string;
  plate: string;
  model: string;
  category: string;
  active: boolean;
}

export interface Maintenance {
  id: string;
  car_id: string;
  service_date: string;
}

export interface Classroom {
  id: string;
  name: string;
  capacity: number;
  active: boolean;
}

export interface StudyGroup {
  id: string;
  name: string;
  category: string;
  starts_on: string;
  ends_on: string;
  theory_hours: number;
  driving_hours: number;
  instructor_id: string;
  closed: boolean;
}

export interface Lesson {
  id: string;
  kind: string; // theory или driving
  starts_at: string;
  ends_at: string;
  duration: number;
  instructor_id: string;
  group_id: string | null; // у теории — группа и кабинет
  classroom_id: string | null;
  car_id: string | null; // у вождения — автомобиль
  status: string;
  reason: string | null;
}

/** Кто записан на занятие и был ли на нём. */
export interface AttendanceView {
  student_id: string;
  full_name: string;
  present: boolean | null;
}

/** Свободное время, которое сервер предлагает при конфликте занятий. */
export interface Slot {
  starts_at: string;
  ends_at: string;
  instructor_id: string;
  car_id: string;
}

export interface SchoolDocument {
  id: string;
  kind: string;
  number: string;
  issued_on: string;
  contract_id: string | null;
  group_id: string | null;
  status: string;
  void_reason: string | null;
}

/** Скан бумажного документа — загружается на сервер отдельным запросом. */
export interface Evidence {
  id: string;
  kind: string;
  number: string;
  issued_on: string;
  application_id: string | null;
}

export interface Policy {
  medical_valid_months: number;
  reschedule_hours: number;
  retake_workdays: number;
  exam_attempts: number;
}

export interface LoadRow {
  resource_type: string; // instructor или car
  name: string;
  hour: number;
  planned_minutes: number;
  completed_minutes: number;
}

export interface RevenueRow {
  month: string;
  payments: string;
  refunds: string;
  net: string;
}

export interface FunnelRow {
  status: string;
  count: number;
}

export interface ProgressRow {
  student_id: string;
  full_name: string;
  progress: Progress;
}

export interface Signal {
  kind: string; // behind_plan — ученик отстаёт от плана, unsigned_document — документ не подписан в срок
  entity_id: string; // id ученика или документа
  message: string;
}

export interface AuditEntry {
  actor_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  created_at: string;
}

export interface PrivacyRequest {
  id: string;
  application_id: string;
  kind: string;
  received_on: string;
  due_on: string;
  status: string;
  extended: boolean;
  resolution: string | null;
}

/** Ошибка проверки поля: сервер вернул её с английским текстом и адресом поля. */
export interface ValidationIssue {
  loc: (string | number)[];
  msg: string;
  type: string;
}
