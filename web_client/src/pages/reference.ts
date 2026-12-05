// Страница «Ресурсы и группы»: справочники автошколы и учебные группы. Доступна только администратору.

import { api } from '../api';
import { action, badge, button, checked, click, element, fillForm, on, options, readForm, resetForm, setChecked, show, submit, table, text, value, type Column, type FormValue } from '../dom';
import { INSTRUCTOR_STATUS, money, moneyInput, moscowDateTimeInput, moscowToday, ruDate, ruDateTime } from '../format';
import type { Absence, Car, Classroom, Curriculum, Instructor, Maintenance, StudyGroup, Tariff } from '../types';

const MESSAGE = 'ref-message';

let curricula: Curriculum[] = [];
let tariffs: Tariff[] = [];
let instructors: Instructor[] = [];
let cars: Car[] = [];
let classrooms: Classroom[] = [];
let groups: StudyGroup[] = [];

// ---- Простые справочники ----
//
// Учебные планы, тарифы, автомобили и кабинеты устроены одинаково: таблица, форма добавления
// и кнопки «Изменить» и «Выключить» в каждой строке. Общая для них логика — в функциях
// drawDirectory, saveDirectory и resetDirectory, а различия описаны в четырёх настройках ниже.

interface HasActive {
  id: string;
  active: boolean;
}

interface Directory<T extends HasActive> {
  name: string; // название в сообщениях
  endpoint: string; // часть адреса API
  prefix: string; // префикс id элементов: ref-tariff (форма ref-tariff-form, кнопки ref-tariff-submit и ref-tariff-cancel)
  list: string; // id контейнера с таблицей
  fields: string[]; // какие поля читать из формы
  items: () => T[]; // загруженный список записей
  columns: Column<T>[]; // столбцы таблицы, кроме статуса и действий
  convert?: (body: Record<string, FormValue>) => Record<string, FormValue>; // поправляет данные перед отправкой
}

const CURRICULUM: Directory<Curriculum> = {
  name: 'учебный план',
  endpoint: '/curricula',
  prefix: 'ref-curriculum',
  list: 'ref-curricula',
  fields: ['name', 'category', 'theory_hours', 'driving_hours'],
  items: () => curricula,
  columns: [
    { title: 'Название', cell: (item) => item.name },
    { title: 'Категория', cell: (item) => item.category },
    { title: 'Часов теории', cell: (item) => item.theory_hours },
    { title: 'Часов вождения', cell: (item) => item.driving_hours },
  ],
};

const TARIFF: Directory<Tariff> = {
  name: 'тариф',
  endpoint: '/tariffs',
  prefix: 'ref-tariff',
  list: 'ref-tariffs',
  fields: ['name', 'category', 'amount'],
  items: () => tariffs,
  columns: [
    { title: 'Название', cell: (item) => item.name },
    { title: 'Категория', cell: (item) => item.category },
    { title: 'Стоимость', cell: (item) => money(item.amount) },
  ],
  convert: (body) => ({ ...body, amount: moneyInput(body.amount as number) }), // сервер ждёт сумму строкой "5000.00"
};

const CAR: Directory<Car> = {
  name: 'автомобиль',
  endpoint: '/cars',
  prefix: 'ref-car',
  list: 'ref-cars',
  fields: ['plate', 'model', 'category'],
  items: () => cars,
  columns: [
    { title: 'Госномер', cell: (item) => item.plate },
    { title: 'Модель', cell: (item) => item.model },
    { title: 'Категория', cell: (item) => item.category },
    { title: '', cell: (item) => button('Техобслуживание', () => openMaintenance(item)) },
  ],
};

const CLASSROOM: Directory<Classroom> = {
  name: 'кабинет',
  endpoint: '/classrooms',
  prefix: 'ref-classroom',
  list: 'ref-classrooms',
  fields: ['name', 'capacity'],
  items: () => classrooms,
  columns: [
    { title: 'Название', cell: (item) => item.name },
    { title: 'Вместимость', cell: (item) => item.capacity },
  ],
};

const DIRECTORIES: Directory<HasActive>[] = [CURRICULUM, TARIFF, CAR, CLASSROOM];

const ACTIVE: Record<string, string> = { true: 'Активен', false: 'Выключен' };

// Что происходит в форме справочника: null — добавляется новая запись, иначе — изменяется запись с этим id.
const editingId = new Map<string, string | null>();

// Исходный текст кнопки отправки («Добавить тариф»), чтобы вернуть его после изменения записи.
const addLabels = new Map<string, string>();

/** Рисует таблицу справочника: столбцы из настройки, статус и столбец действий. */
function drawDirectory(dir: Directory<HasActive>): void {
  table(
    dir.list,
    [
      ...dir.columns,
      { title: 'Статус', cell: (item) => badge(ACTIVE, String(item.active)) },
      {
        title: '',
        cell: (item) => [
          button('Изменить', () => startEdit(dir, item)),
          action(item.active ? 'Выключить' : 'Включить', MESSAGE, () => toggle(dir, item)),
        ],
      },
    ],
    dir.items(),
    `Записей нет — добавьте ${dir.name} в форме ниже`,
  );
}

/** Включает или выключает запись. Выключенную запись нельзя использовать в новых занятиях и договорах. */
async function toggle(dir: Directory<HasActive>, item: HasActive): Promise<string> {
  await api('PATCH', `${dir.endpoint}/${item.id}`, { active: !item.active });
  await loadAll();
  return `${dir.name} ${item.active ? 'выключен' : 'включён'}.`;
}

/** Включает режим изменения: переносит запись в форму и меняет кнопку «Добавить» на «Сохранить». */
function startEdit(dir: Directory<HasActive>, item: HasActive): void {
  editingId.set(dir.prefix, item.id);
  fillForm(dir.prefix, item);
  text(`${dir.prefix}-submit`, 'Сохранить изменения');
  show(`${dir.prefix}-cancel`, true);
  element(`${dir.prefix}-form`).scrollIntoView({ block: 'center' });
}

/** Возвращает форму справочника к добавлению новой записи. */
function resetDirectory(dir: Directory<HasActive>): void {
  editingId.set(dir.prefix, null);
  resetForm(`${dir.prefix}-form`);
  text(`${dir.prefix}-submit`, addLabels.get(dir.prefix) ?? 'Добавить');
  show(`${dir.prefix}-cancel`, false);
}

/** Отправляет форму: создаёт новую запись или сохраняет изменения существующей. */
async function saveDirectory(dir: Directory<HasActive>): Promise<string> {
  const form = readForm(dir.prefix, dir.fields);
  const body = dir.convert ? dir.convert(form) : form;
  const id = editingId.get(dir.prefix) ?? null;

  if (id) await api('PUT', `${dir.endpoint}/${id}`, body);
  else await api('POST', dir.endpoint, body);

  resetDirectory(dir);
  await loadAll();
  return id ? 'Изменения сохранены.' : `Добавлен ${dir.name}.`;
}

// ---- Инструкторы ----
// У инструктора есть категории и статус, поэтому он не подходит под общую схему.

let editingInstructor: string | null = null; // id инструктора, которого изменяют
let absenceOwner: Instructor | null = null; // инструктор, чьи периоды недоступности открыты

function drawInstructors(): void {
  table(
    'ref-instructors',
    [
      { title: 'ФИО', cell: (item) => item.full_name },
      { title: 'Категории', cell: (item) => item.categories.join(', ') },
      { title: 'Почта', cell: (item) => item.email ?? '' },
      { title: 'Статус', cell: (item) => badge(INSTRUCTOR_STATUS, item.status) },
      {
        title: '',
        cell: (item) => [
          button('Изменить', () => startInstructor(item)),
          button('Недоступность', () => openAbsences(item)),
          statusControl(item),
        ],
      },
    ],
    instructors,
    'Инструкторов нет',
  );
}

/** Выпадающий список статуса и кнопка «Сменить статус» для строки таблицы. */
function statusControl(item: Instructor): HTMLElement {
  const select = document.createElement('select');
  for (const [code, name] of Object.entries(INSTRUCTOR_STATUS)) select.append(new Option(name, code, undefined, code === item.status));

  const box = document.createElement('span');
  box.className = 'status-control'; // список и кнопка стоят в одну строку
  box.append(select, action('Сменить статус', MESSAGE, () => changeStatus(item.id, select.value)));
  return box;
}

async function changeStatus(id: string, status: string): Promise<string> {
  await api('PATCH', `/instructors/${id}/status`, { status });
  await loadAll();
  return 'Статус инструктора изменён.';
}

function startInstructor(item: Instructor): void {
  editingInstructor = item.id;
  fillForm('ref-instructor', item);
  setChecked('ref-instructor-A', item.categories.includes('A'));
  setChecked('ref-instructor-B', item.categories.includes('B'));
  text('ref-instructor-submit', 'Сохранить изменения');
  show('ref-instructor-cancel', true);
}

function resetInstructor(): void {
  editingInstructor = null;
  resetForm('ref-instructor-form');
  setChecked('ref-instructor-A', false);
  setChecked('ref-instructor-B', false);
  text('ref-instructor-submit', addLabels.get('ref-instructor') ?? 'Добавить');
  show('ref-instructor-cancel', false);
}

/** Показывает периоды недоступности инструктора и форму добавления нового периода. */
async function openAbsences(item: Instructor): Promise<void> {
  absenceOwner = item;
  show('ref-absence-card', true);
  text('ref-absence-name', item.full_name);
  const list = await api<Absence[]>('GET', `/instructors/${item.id}/absences`);
  table(
    'ref-absences',
    [
      { title: 'С', cell: (period) => ruDateTime(period.starts_at) },
      { title: 'По', cell: (period) => ruDateTime(period.ends_at) },
      { title: '', cell: (period) => action('Удалить', MESSAGE, () => removeAbsence(period)) },
    ],
    list,
    'Периодов недоступности нет',
  );
  element('ref-absence-card').scrollIntoView({ block: 'start' });
}

async function removeAbsence(period: Absence): Promise<string> {
  await api<void>('DELETE', `/absences/${period.id}`);
  if (absenceOwner) await openAbsences(absenceOwner);
  return 'Период недоступности удалён.';
}

// ---- Техническое обслуживание автомобилей ----

let serviceCar: Car | null = null; // автомобиль, чьи даты обслуживания открыты

async function openMaintenance(item: Car): Promise<void> {
  serviceCar = item;
  show('ref-maintenance-card', true);
  text('ref-maintenance-car', `${item.plate} (${item.model})`);
  element<HTMLInputElement>('ref-maintenance-service_date').min = moscowToday();
  const list = await api<Maintenance[]>('GET', `/cars/${item.id}/maintenance`);
  table(
    'ref-maintenance',
    [
      { title: 'Дата', cell: (record) => ruDate(record.service_date) },
      { title: '', cell: (record) => action('Удалить', MESSAGE, () => removeMaintenance(record)) },
    ],
    list,
    'Техническое обслуживание не запланировано',
  );
  element('ref-maintenance-card').scrollIntoView({ block: 'start' });
}

async function removeMaintenance(record: Maintenance): Promise<string> {
  await api<void>('DELETE', `/maintenance/${record.id}`);
  if (serviceCar) await openMaintenance(serviceCar);
  return 'Дата обслуживания удалена.';
}

// ---- Учебные группы ----

/** Оставляет в списке инструкторов тех, кто работает и ведёт категорию выбранного учебного плана. */
function fillGroupInstructors(): void {
  const category = curricula.find((item) => item.id === value('ref-group-curriculum_id'))?.category ?? '';
  const suitable = instructors.filter((item) => item.status === 'working' && item.categories.includes(category));
  options('ref-group-instructor_id', suitable, 'Выберите инструктора', (item) => item.id, (item) => item.full_name);
}

function drawGroups(): void {
  options('ref-group-curriculum_id', curricula.filter((item) => item.active), 'Выберите учебный план', (item) => item.id, (item) => `${item.name} (${item.category})`);
  fillGroupInstructors();

  table(
    'ref-groups',
    [
      { title: 'Название', cell: (item) => item.name },
      { title: 'Категория', cell: (item) => item.category },
      { title: 'Обучение', cell: (item) => `${ruDate(item.starts_on)} — ${ruDate(item.ends_on)}` },
      { title: 'Теория / вождение, ч', cell: (item) => `${item.theory_hours} / ${item.driving_hours}` },
      { title: 'Инструктор', cell: (item) => instructors.find((person) => person.id === item.instructor_id)?.full_name ?? '' },
      { title: 'Статус', cell: (item) => badge({ open: 'Открыта', closed: 'Закрыта' }, item.closed ? 'closed' : 'open') },
      { title: '', cell: (item) => (item.closed ? '' : action('Закрыть группу', MESSAGE, () => closeGroup(item))) },
    ],
    groups,
    'Групп пока нет',
  );
}

async function closeGroup(item: StudyGroup): Promise<string> {
  await api('POST', `/groups/${item.id}/close`);
  await loadAll();
  return `Группа «${item.name}» закрыта.`;
}

// ---- Загрузка страницы ----

async function loadAll(): Promise<void> {
  [curricula, tariffs, instructors, cars, classrooms, groups] = await Promise.all([
    api<Curriculum[]>('GET', '/curricula'),
    api<Tariff[]>('GET', '/tariffs'),
    api<Instructor[]>('GET', '/instructors'),
    api<Car[]>('GET', '/cars'),
    api<Classroom[]>('GET', '/classrooms'),
    api<StudyGroup[]>('GET', '/groups'),
  ]);

  for (const dir of DIRECTORIES) drawDirectory(dir);
  drawInstructors();
  drawGroups();
}

export async function loadReference(): Promise<void> {
  show('ref-absence-card', false);
  show('ref-maintenance-card', false);
  await loadAll();
}

export function initReference(): void {
  for (const dir of DIRECTORIES) {
    addLabels.set(dir.prefix, element(`${dir.prefix}-submit`).textContent ?? '');
    submit(`${dir.prefix}-form`, MESSAGE, () => saveDirectory(dir));
    click(`${dir.prefix}-cancel`, MESSAGE, async () => {
      resetDirectory(dir);
      return null;
    });
  }
  addLabels.set('ref-instructor', element('ref-instructor-submit').textContent ?? '');

  submit('ref-instructor-form', MESSAGE, async () => {
    // Категории отмечены флажками: A и B — это два отдельных поля.
    const categories = ['A', 'B'].filter((code) => checked(`ref-instructor-${code}`));
    if (categories.length === 0) throw new Error('Отметьте хотя бы одну категорию');

    const changed = editingInstructor; // запоминаем: resetInstructor очистит эту переменную
    const body = { full_name: value('ref-instructor-full_name'), email: value('ref-instructor-email') || null, categories };

    if (changed) await api('PUT', `/instructors/${changed}`, body);
    else await api('POST', '/instructors', body);

    resetInstructor();
    await loadAll();
    return changed ? 'Изменения сохранены.' : 'Инструктор добавлен.';
  });

  click('ref-instructor-cancel', MESSAGE, async () => {
    resetInstructor();
    return null;
  });

  submit('ref-absence-form', MESSAGE, async () => {
    if (!absenceOwner) return null;
    const period = readForm('ref-absence', ['starts_at', 'ends_at']);
    await api('POST', `/instructors/${absenceOwner.id}/absences`, {
      starts_at: moscowDateTimeInput(period.starts_at as string),
      ends_at: moscowDateTimeInput(period.ends_at as string),
    });
    resetForm('ref-absence-form');
    await openAbsences(absenceOwner);
    return 'Период недоступности добавлен.';
  });

  submit('ref-maintenance-form', MESSAGE, async () => {
    if (!serviceCar) return null;
    await api('POST', `/cars/${serviceCar.id}/maintenance`, readForm('ref-maintenance', ['service_date']));
    resetForm('ref-maintenance-form');
    await openMaintenance(serviceCar);
    return 'Дата обслуживания добавлена.';
  });

  on('ref-group-curriculum_id', 'change', fillGroupInstructors);

  submit('ref-group-form', MESSAGE, async () => {
    await api('POST', '/groups', readForm('ref-group', ['name', 'curriculum_id', 'instructor_id', 'starts_on', 'ends_on']));
    resetForm('ref-group-form');
    await loadAll();
    return 'Группа создана.';
  });
}
