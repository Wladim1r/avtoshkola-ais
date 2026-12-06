// Страница «Расписание занятий». Доступна администратору, инструктору и ученику.
//
// Что можно делать в зависимости от роли:
//   администратор — записывает на теорию и вождение, переносит, отменяет и проводит любые занятия;
//   инструктор     — видит свои занятия и отмечает посещаемость после их окончания;
//   ученик         — видит своё расписание, сам записывается на вождение, переносит его и отменяет.

import { ApiError, api, query, uploadEvidence } from '../api';
import { action, badge, button, chosen, clearMessage, click, element, file, on, options, radioList, resetForm, setValue, show, showFields, showKind, submit, table, text, value } from '../dom';
import { LESSON_KIND, LESSON_STATUS, label, localInput, moscowDateTime, moscowDateTimeInput, moscowToday, ruDateTime, ruTime, schoolNow, weekOf } from '../format';
import { me } from '../session';
import type { Absence, Account, AttendanceView, Car, Classroom, Instructor, Lesson, ProgressRow, Slot, Student, StudyGroup } from '../types';

const MESSAGE = 'sched-message';

const LEAD: Record<string, string> = {
  admin: 'Запись на теорию и вождение, переносы, отмена и посещаемость. Сервер сам следит, чтобы инструктор, автомобиль и кабинет не были заняты дважды.',
  instructor: 'Ваши занятия. После окончания занятия отметьте, кто на нём был.',
  student: 'Ваше расписание. На вождение можно записаться самому; перенести или отменить его можно не позднее чем за 4 часа до начала.',
};

let instructors: Instructor[] = [];
let cars: Car[] = [];
let groups: StudyGroup[] = [];
let classrooms: Classroom[] = []; // кабинеты видит только администратор
let students: Student[] = [];
let names = new Map<string, string>(); // id ученика → ФИО
let lessons: Lesson[] = []; // занятия за выбранный период
let drivers = new Map<string, string>(); // id занятия вождения → ФИО ученика
let opened: Lesson | null = null; // занятие, открытое в карточке
let bookingSlots: Slot[] = []; // свободное время, подобранное для записи
let moveSlots: Slot[] = []; // свободное время, подобранное для переноса

function isAdmin(): boolean {
  return me()?.role === 'admin';
}

function carName(id: string | null): string {
  const car = cars.find((item) => item.id === id);
  return car ? `${car.plate} (${car.model})` : '';
}

function instructorName(id: string): string {
  return instructors.find((item) => item.id === id)?.full_name ?? '';
}

/** Описание занятия одной строкой: с кем, где и с каким инструктором. */
function describe(lesson: Lesson): string {
  if (lesson.kind === 'theory') {
    const group = groups.find((item) => item.id === lesson.group_id)?.name ?? '';
    const room = classrooms.find((item) => item.id === lesson.classroom_id)?.name ?? '';
    return `Группа «${group}», кабинет ${room}, инструктор ${instructorName(lesson.instructor_id)}`;
  }

  return `Ученик: ${drivers.get(lesson.id) ?? '—'}, автомобиль ${carName(lesson.car_id)}, инструктор ${instructorName(lesson.instructor_id)}`;
}

// ---- Форма записи ----

/** Показывает поля нужного вида занятия и подбирает списки под выбранную группу или ученика. */
function drawBooking(): void {
  const admin = isAdmin();
  const kind = value('sched-kind');
  showKind('sched-book-form', kind);
  show('sched-find-slots', kind === 'driving');

  // Поле «Ученик» относится к вождению, поэтому показывается и прячется вместе с ним (showKind).
  // Ученику выбирать себя не нужно: его id в запрос подставит приложение.
  if (!admin) showFields('sched-student-field', false);

  // Списки сейчас будут пересозданы, поэтому выбранные в них значения запоминаем заранее.
  const chosenGroup = value('sched-group_id');
  const chosenStudent = admin ? value('sched-student_id') : (me()?.student_id ?? '');
  const chosenCar = value('sched-car_id');

  // Категория обучения зависит от того, кого записываем: у теории это группа, у вождения — ученик.
  // От категории зависят доступные автомобиль и инструкторы.
  let category = '';
  let groupInstructor = '';

  if (kind === 'theory') {
    const open = groups.filter((group) => !group.closed);
    const group = open.find((item) => item.id === chosenGroup);

    options('sched-group_id', open, 'Выберите группу', (group) => group.id, (group) => `${group.name} (${group.category})`);
    options('sched-classroom_id', classrooms.filter((room) => room.active), 'Выберите кабинет', (room) => room.id, (room) => `${room.name}, до ${room.capacity} мест`);
    if (group) setValue('sched-group_id', group.id);

    category = group?.category ?? '';
    groupInstructor = group?.instructor_id ?? '';
  } else {
    const active = students.filter((student) => student.status === 'enrolled' || student.status === 'learning');
    const student = active.find((item) => item.id === chosenStudent);
    // Администратору сервер отдаёт все группы, а ученику — только его собственную.
    const group = admin ? groups.find((item) => item.id === student?.group_id) : groups[0];

    options('sched-student_id', active, 'Выберите ученика', (student) => student.id, (student) => names.get(student.id) ?? '');
    // Автомобиль нужен той же категории, что и группа ученика.
    const suitable = cars.filter((car) => car.active && car.category === (group?.category ?? ''));
    options('sched-car_id', suitable, 'Выберите автомобиль', (car) => car.id, (car) => carName(car.id));
    // Оставляем выбранным прежний автомобиль, если он подходит. Иначе берём первый подходящий:
    // иначе форма останется без автомобиля и сервер не сможет подобрать свободное время.
    const kept = suitable.find((car) => car.id === chosenCar) ?? suitable[0];
    setValue('sched-car_id', kept?.id ?? '');
    if (student) setValue('sched-student_id', student.id);

    category = group?.category ?? '';
    groupInstructor = group?.instructor_id ?? '';
  }

  const free = instructors.filter((item) => item.status === 'working' && item.categories.includes(category));
  options('sched-instructor_id', free, 'Выберите инструктора', (item) => item.id, (item) => item.full_name);

  // Инструктора группы выбираем заранее: обычно занятия ведёт он.
  if (groupInstructor) setValue('sched-instructor_id', groupInstructor);
}

/** Собирает из формы данные занятия — то, что уходит на сервер в POST /lessons. */
function lessonBody(): Record<string, string | number | null> {
  const common = {
    kind: value('sched-kind'),
    starts_at: moscowDateTime(value('sched-date'), value('sched-time')),
    duration: Number(value('sched-duration')),
    instructor_id: value('sched-instructor_id'),
  };

  if (common.kind === 'theory') {
    return { ...common, group_id: value('sched-group_id'), classroom_id: value('sched-classroom_id'), student_id: null, car_id: null };
  }

  return { ...common, student_id: isAdmin() ? value('sched-student_id') : (me()?.student_id ?? null), car_id: value('sched-car_id'), group_id: null, classroom_id: null };
}

/** Показывает свободное время, которое предложил сервер: список, из которого выбирают один пункт. */
function showSlots(list: Slot[], box: string, listId: string, name: string, title: string): void {
  radioList(
    listId,
    name,
    list.map((slot, index) => ({ value: String(index), label: `${ruDateTime(slot.starts_at)} — ${ruTime(slot.ends_at)}, ${carName(slot.car_id)}` })),
  );
  show(box, list.length > 0);
  if (title) text('sched-slots-title', title);
}

/** Копирует выбранное свободное время в форму записи. */
function takeSlot(list: Slot[], name: string): Slot | undefined {
  const slot = list[Number(chosen(name))];
  if (!slot) return undefined;
  const local = localInput(slot.starts_at);
  setValue('sched-date', local.slice(0, 10));
  setValue('sched-time', local.slice(11));
  setValue('sched-car_id', slot.car_id);
  setValue('sched-instructor_id', slot.instructor_id);
  return slot;
}

/** Отправляет запись. Если время недоступно, сервер возвращает свободное — показываем его. */
async function book(): Promise<string> {
  show('sched-slots-box', false);

  try {
    const lesson = await api<Lesson>('POST', '/lessons', lessonBody());
    await showLessons();
    return `Занятие записано на ${ruDateTime(lesson.starts_at)}.`;
  } catch (error) {
    if (error instanceof ApiError && error.details.slots?.length) {
      // Запоминаем предложенное время: по этому списку работает кнопка «Записаться на выбранное время».
      bookingSlots = error.details.slots;
      showSlots(bookingSlots, 'sched-slots-box', 'sched-slots', 'sched-slot', 'Это время недоступно. Выберите свободное:');
    }
    throw error; // текст ошибки сервер покажет в сообщении
  }
}

// ---- Расписание за период ----

/** Загружает занятия за период и рисует таблицу. */
async function showLessons(): Promise<void> {
  const from = value('sched-from');
  const to = value('sched-to');
  lessons = await api<Lesson[]>('GET', '/lessons' + query({ starts_at: moscowDateTime(from, '00:00'), ends_at: moscowDateTime(to, '23:59') }));

  // У занятия вождения нет поля «ученик» — узнаём его через посещаемость занятия.
  // Исключение — сам ученик: на странице ученика все занятия вождения его.
  const driving = lessons.filter((lesson) => lesson.kind === 'driving');
  if (me()?.role === 'student') {
    drivers = new Map(driving.map((lesson) => [lesson.id, me()?.full_name ?? '']));
  } else {
    const lists = await Promise.all(driving.map((lesson) => api<AttendanceView[]>('GET', `/lessons/${lesson.id}/attendance`)));
    drivers = new Map(driving.map((lesson, index) => [lesson.id, lists[index][0]?.full_name ?? '']));
  }

  table(
    'sched-table',
    [
      { title: 'Дата и время', cell: (lesson) => `${ruDateTime(lesson.starts_at)} — ${ruTime(lesson.ends_at)}` },
      { title: 'Вид', cell: (lesson) => label(LESSON_KIND, lesson.kind) },
      { title: 'Занятие', cell: describe },
      { title: 'Статус', cell: (lesson) => badge(LESSON_STATUS, lesson.status) },
      { title: '', cell: (lesson) => button('Открыть', () => openLesson(lesson.id)) },
    ],
    lessons,
    'За этот период занятий нет',
  );
}

// ---- Карточка занятия: перенос, отмена, проведение ----

/** Показывает в карточке занятия только одну из трёх форм — ту, что выбрали кнопкой. */
function openForm(id: string): void {
  for (const form of ['sched-cancel-form', 'sched-move-form', 'sched-complete-form']) show(form, form === id);
}

/** Рисует кнопки действий, которые доступны для занятия этой роли. */
function drawActions(): void {
  const box = element('sched-lesson-actions');
  box.replaceChildren();
  if (!opened) return;

  const lesson = opened;
  const role = me()?.role;
  const planned = lesson.status === 'planned';
  const driving = lesson.kind === 'driving';
  const ended = new Date(lesson.ends_at) <= schoolNow();

  // Теорию переносит и отменяет только администратор, вождение — ещё и сам ученик.
  if (planned && (role === 'admin' || (driving && role === 'student'))) {
    box.append(button('Перенести', prepareMove), button('Отменить', () => openForm('sched-cancel-form'), 'button button--danger'));
  }

  // Занятие закрывают администратор и инструктор, но только после его окончания.
  if (planned && ended && (role === 'admin' || (role === 'instructor' && driving))) {
    box.append(action('Провести занятие', MESSAGE, prepareCompletion, 'button button--primary'));
  } else if (planned && role === 'instructor' && !driving) {
    box.append('Теорию закрывает администратор: нужна подписанная ведомость.');
  } else if (planned && ended) {
    box.append('Отметить посещаемость может администратор или инструктор.');
  }

  if (planned && !ended) box.append('Отметить посещаемость можно после окончания занятия.');
}

async function openLesson(id: string): Promise<void> {
  const lesson = lessons.find((item) => item.id === id);
  if (!lesson) return;

  opened = lesson;
  show('sched-lesson-card', true);
  text('sched-lesson-title', `${label(LESSON_KIND, lesson.kind)}: ${ruDateTime(lesson.starts_at)} — ${ruTime(lesson.ends_at)}`);
  text('sched-lesson-info', `${describe(lesson)}. Статус: ${label(LESSON_STATUS, lesson.status)}.${lesson.reason ? ` Причина: ${lesson.reason}.` : ''}`);
  drawActions();
  openForm('');
  element('sched-lesson-card').scrollIntoView({ block: 'start' });
}

/** Готовит форму переноса: для теории вводится новое время, для вождения сервер подбирает свободное. */
function prepareMove(): void {
  if (!opened) return;
  openForm('sched-move-form');

  const driving = opened.kind === 'driving';
  showFields('sched-move-time-field', !driving);
  show('sched-move-slots-box', false);
  if (!driving) setValue('sched-move-starts_at', localInput(opened.starts_at));
}

/** Готовит форму проведения: список учеников с флажками и, для теории, поля ведомости. */
async function prepareCompletion(): Promise<null> {
  if (!opened) return null;
  openForm('sched-complete-form');

  const list = await api<AttendanceView[]>('GET', `/lessons/${opened.id}/attendance`);
  const box = element('sched-attendance');
  box.replaceChildren();

  for (const record of list) {
    const label = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = true; // по умолчанию все были на занятии
    checkbox.value = record.student_id;
    label.append(checkbox, ` ${record.full_name}`);
    box.append(label);
  }

  // Подписанная ведомость нужна только для теории, и загрузить её может только администратор.
  showFields('sched-statement-box', opened.kind === 'theory');
  return null;
}

export async function loadSchedule(account: Account | null): Promise<void> {
  if (!account) return;

  clearMessage(MESSAGE);
  resetForm('sched-book-form');
  setValue('sched-kind', 'driving');
  opened = null;
  bookingSlots = [];
  moveSlots = [];
  names.clear();
  openForm('');

  const admin = account.role === 'admin';
  text('sched-lead', LEAD[account.role]);
  show('sched-book-form', admin || account.role === 'student');
  show('sched-kind-field', admin);
  show('sched-absences-card', account.role === 'instructor');
  show('sched-lesson-card', false);

  [instructors, cars, groups, students, classrooms] = await Promise.all([
    api<Instructor[]>('GET', '/instructors'),
    api<Car[]>('GET', '/cars'),
    api<StudyGroup[]>('GET', '/groups'),
    admin ? api<Student[]>('GET', '/students' + query({ limit: '200' })) : Promise.resolve([]),
    api<Classroom[]>('GET', '/classrooms'),
  ]);

  if (admin) {
    // Имена учеников берём из отчёта об успеваемости: один запрос вместо запроса на каждого.
    const rows = await api<ProgressRow[]>('GET', '/reports/progress');
    names = new Map(rows.map((row) => [row.student_id, row.full_name]));
  }

  const week = weekOf(moscowToday());
  setValue('sched-from', week.from);
  setValue('sched-to', week.to);
  setValue('sched-date', moscowToday());
  drawBooking();
  await showLessons();

  if (account.role === 'instructor' && account.instructor_id) {
    const absences = await api<Absence[]>('GET', `/instructors/${account.instructor_id}/absences`);
    table('sched-absences', [{ title: 'С', cell: (item) => ruDateTime(item.starts_at) }, { title: 'По', cell: (item) => ruDateTime(item.ends_at) }], absences, 'Периодов недоступности нет');
  }
}

export function initSchedule(): void {
  on('sched-kind', 'change', drawBooking);
  on('sched-group_id', 'change', drawBooking);
  on('sched-student_id', 'change', drawBooking);

  click('sched-week', MESSAGE, async () => {
    const week = weekOf(moscowToday());
    setValue('sched-from', week.from);
    setValue('sched-to', week.to);
    await showLessons();
    return null;
  });

  submit('sched-period-form', MESSAGE, async () => {
    await showLessons();
    return `Занятий за период: ${lessons.length}`;
  });

  // ---- Запись на занятие ----

  submit('sched-book-form', MESSAGE, book);

  click('sched-find-slots', MESSAGE, async () => {
    const body = lessonBody();
    const list = await api<Slot[]>('POST', '/lessons/slots' + query({ limit: '10' }), body);
    bookingSlots = list;
    showSlots(list, 'sched-slots-box', 'sched-slots', 'sched-slot', 'Свободное время на ближайшие дни. Выберите вариант:');
    if (list.length === 0) throw new Error('Свободного времени не найдено. Попробуйте другого инструктора или другую длительность.');
    return `Найдено свободного времени: ${list.length}.`;
  });

  click('sched-book-slot', MESSAGE, async () => {
    if (!takeSlot(bookingSlots, 'sched-slot')) throw new Error('Выберите время в списке');
    return book();
  });

  // ---- Отмена ----

  submit('sched-cancel-form', MESSAGE, async () => {
    if (!opened) return null;
    const reason = value('sched-cancel-reason');
    await api('POST', `/lessons/${opened.id}/cancel`, { reason });
    resetForm('sched-cancel-form');
    await showLessons();
    await openLesson(opened.id);
    return 'Занятие отменено.';
  });

  // ---- Перенос ----

  click('sched-move-slots', MESSAGE, async () => {
    if (!opened) return null;
    moveSlots = await api<Slot[]>('GET', `/lessons/${opened.id}/reschedule-slots` + query({ limit: '10' }));
    showSlots(moveSlots, 'sched-move-slots-box', 'sched-move-options', 'sched-move-slot', '');
    if (moveSlots.length === 0) throw new Error('Свободного времени не найдено.');
    return null;
  });

  submit('sched-move-form', MESSAGE, async () => {
    if (!opened) return null;
    const reason = value('sched-move-reason');

    // Для вождения новое время выбирают из предложенного сервером, для теории вводят вручную.
    const slot = opened.kind === 'driving' ? moveSlots[Number(chosen('sched-move-slot'))] : undefined;
    const startsAt = slot?.starts_at ?? (opened.kind === 'theory' ? moscowDateTimeInput(value('sched-move-starts_at')) : '');
    if (!startsAt) throw new Error(opened.kind === 'driving' ? 'Выберите новое время из списка' : 'Введите новое время');

    const moved = await api<Lesson>('POST', `/lessons/${opened.id}/reschedule`, { starts_at: startsAt, car_id: slot?.car_id ?? null, reason });
    resetForm('sched-move-form');
    await showLessons();
    await openLesson(moved.id);
    return `Занятие перенесено на ${ruDateTime(moved.starts_at)}.`;
  });

  // ---- Проведение занятия ----

  submit('sched-complete-form', MESSAGE, async () => {
    if (!opened) return null;

    const marks = [...element('sched-attendance').querySelectorAll<HTMLInputElement>('input[type="checkbox"]')].map((box) => ({
      student_id: box.value,
      present: box.checked,
    }));

    // Теорию закрывают по подписанной ведомости: сначала загружаем скан, затем привязываем его к занятию.
    let evidence: string | null = null;
    if (opened.kind === 'theory') {
      const day = localInput(opened.ends_at).slice(0, 10); // московская дата занятия
      evidence = (await uploadEvidence({ kind: 'theory_statement', number: value('sched-statement-number'), issued_on: day, file: file('sched-statement-file') })).id;
    }

    await api('POST', `/lessons/${opened.id}/complete`, { attendance: marks, evidence_id: evidence });
    resetForm('sched-complete-form');
    await showLessons();
    await openLesson(opened.id);
    return 'Занятие проведено, посещаемость отмечена.';
  });
}
