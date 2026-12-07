// Страница «Заявки»: список заявок, личное дело и решение по проверке документов.
// Доступна только администратору.

import { api, query } from '../api';
import { action, badge, button, click, element, fillForm, on, putInto, readForm, show, submit, table, text, value } from '../dom';
import { APPLICATION_STATUS, label, ruDate, ruDateTime } from '../format';
import type { Application } from '../types';

const MESSAGE = 'apps-message';

// Поля сведений личного дела. У всех них id вида "apps-название",
// поэтому форма читается и заполняется целиком одним вызовом.
const DETAILS = ['full_name', 'birth_date', 'phone', 'email', 'identity_type', 'identity_series', 'identity_number', 'identity_date', 'medical_number', 'medical_issued'];

// Статусы, в которых сведения личного дела ещё можно менять.
const EDITABLE = ['submitted', 'review', 'incomplete', 'contract'];

interface Step {
  status: string; // какой статус получит заявка
  label: string; // надпись на кнопке
  needReason: boolean; // обязательно ли написать причину
}

// Какие решения можно принять в каждом статусе заявки. Те же переходы проверяет сервер.
const STEPS: Record<string, Step[]> = {
  submitted: [{ status: 'review', label: 'Взять на проверку', needReason: false }],
  review: [
    { status: 'incomplete', label: 'Запросить документы', needReason: true },
    { status: 'rejected', label: 'Отклонить заявку', needReason: true },
    { status: 'contract', label: 'Допустить к договору', needReason: false },
  ],
  incomplete: [
    { status: 'review', label: 'Вернуть на проверку', needReason: false },
    { status: 'rejected', label: 'Отклонить заявку', needReason: true },
  ],
};

let selected: string | null = null; // id открытой заявки

/** Загружает список заявок с учётом фильтра и рисует таблицу. */
async function showApplications(): Promise<void> {
  const applications = await api<Application[]>('GET', '/applications' + query({ status: value('apps-filter'), limit: '200' }));

  table(
    'apps-table',
    [
      { title: '№', cell: (app) => app.number },
      { title: 'ФИО', cell: (app) => app.full_name },
      { title: 'Категория', cell: (app) => app.category },
      { title: 'Дата рождения', cell: (app) => ruDate(app.birth_date) },
      { title: 'Телефон', cell: (app) => app.phone },
      { title: 'Подана', cell: (app) => ruDateTime(app.created_at) },
      { title: 'Статус', cell: (app) => badge(APPLICATION_STATUS, app.status) },
      { title: '', cell: (app) => button('Открыть', () => openApplication(app.id)) },
    ],
    applications,
    'Заявок с таким статусом нет',
  );
}

/** Показывает статус заявки и кнопки решений, доступные в этом статусе. */
function drawSteps(app: Application): void {
  putInto('apps-status-now', badge(APPLICATION_STATUS, app.status));

  const steps = STEPS[app.status] ?? [];
  const box = element('apps-steps');
  box.replaceChildren();

  if (steps.length === 0) {
    box.append('Для заявки в этом статусе решений нет.');
    return;
  }

  for (const step of steps) {
    // Кнопка отказа красная, остальные решения — обычные
    const style = step.status === 'rejected' ? 'button button--danger' : 'button';
    box.append(action(step.label, MESSAGE, () => review(step), style));
  }
}

/** Отправляет решение по открытой заявке, затем обновляет список и личное дело. */
async function review(step: Step): Promise<string> {
  const reason = value('apps-reason');
  if (step.needReason && !reason) throw new Error('Опишите причину в поле «Причина»');

  const body = step.needReason ? { status: step.status, reason } : { status: step.status };
  await api('POST', `/applications/${selected}/review`, body);
  await showApplications();
  await openApplication(selected ?? '');
  return `Решение принято. Новый статус заявки: ${label(APPLICATION_STATUS, step.status)}.`;
}

/** Открывает личное дело: заполняет форму сведениями заявки и показывает кнопки решений. */
async function openApplication(id: string): Promise<void> {
  const app = await api<Application>('GET', `/applications/${id}`);
  selected = app.id;

  show('apps-card', true);
  text('apps-number', app.number);
  text(
    'apps-summary',
    `Категория ${app.category}, телефон ${app.phone}${app.email ? `, почта ${app.email}` : ''}. ` +
      'Предварительная дата окончания по ближайшей группе на момент подачи заявки: ' +
      `${ruDate(app.expected_end)}.`,
  );
  fillForm('apps', app);
  drawSteps(app);

  // После отказа и в архиве личное дело можно только читать.
  show('apps-details-form', EDITABLE.includes(app.status));
  show('apps-rejection', Boolean(app.rejection_reason));
  if (app.rejection_reason) text('apps-rejection', `Причина отказа: ${app.rejection_reason}`);

  element('apps-card').scrollIntoView({ block: 'start' });
}

export async function loadApplications(): Promise<void> {
  show('apps-card', false);
  await showApplications();
}

export function initApplications(): void {
  click('apps-refresh', MESSAGE, showApplications);
  on('apps-filter', 'change', showApplications);

  submit('apps-details-form', MESSAGE, async () => {
    await api('PUT', `/applications/${selected}/details`, readForm('apps', DETAILS, ['email']));
    await showApplications();
    return 'Сведения личного дела сохранены.';
  });
}
