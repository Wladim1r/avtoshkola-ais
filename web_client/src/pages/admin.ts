// Страница «Администрирование»: учётные записи, запросы субъектов персональных данных и журнал действий.
// Доступна только администратору.

import { api, query } from '../api';
import { action, badge, element, fillForm, on, options, readForm, resetForm, secret, show, showFields, submit, table, text, value } from '../dom';
import { ACCOUNT_STATUS, PRIVACY_KIND, PRIVACY_STATUS, ROLE, label, ruDate, ruDateTime } from '../format';
import { me } from '../session';
import type { Account, Application, AuditEntry, Instructor, PrivacyRequest } from '../types';

const MESSAGE = 'admin-message';

// Поля сведений заявки. Они понадобятся, когда субъект попросит исправить свои данные.
const DETAILS = ['full_name', 'birth_date', 'phone', 'email', 'identity_type', 'identity_series', 'identity_number', 'identity_date', 'medical_number', 'medical_issued'];

let accounts: Account[] = [];
let instructors: Instructor[] = [];
let applications: Application[] = [];
let requests: PrivacyRequest[] = [];
let resolving: PrivacyRequest | null = null; // запрос, который сейчас исполняют

function applicationNumber(id: string): string {
  return applications.find((app) => app.id === id)?.number ?? '';
}

// ---- Учётные записи ----

/** Загружает учётные записи и рисует их таблицу. */
async function loadAccounts(): Promise<void> {
  accounts = await api<Account[]>('GET', '/accounts' + query({ limit: '200' }));
  drawAccounts();
}

/** Рисует таблицу учётных записей по уже загруженному списку. */
function drawAccounts(): void {
  table(
    'admin-accounts',
    [
      { title: 'Логин', cell: (account) => account.login },
      { title: 'ФИО', cell: (account) => account.full_name },
      { title: 'Роль', cell: (account) => label(ROLE, account.role) },
      { title: 'Статус', cell: (account) => badge(ACCOUNT_STATUS, account.status) },
      { title: '', cell: statusButtons },
    ],
    accounts,
    'Учётных записей нет',
  );
}

/** Кнопки изменения статуса. Свою запись менять нельзя, деактивация необратима. */
function statusButtons(account: Account): Node[] {
  if (account.id === me()?.id || account.status === 'deactivated') return [];

  const buttons: HTMLButtonElement[] = [];
  if (account.status !== 'active') buttons.push(action('Активировать', MESSAGE, () => changeStatus(account, 'active')));
  if (account.status !== 'blocked') buttons.push(action('Заблокировать', MESSAGE, () => changeStatus(account, 'blocked')));
  buttons.push(
    action(
      'Деактивировать',
      MESSAGE,
      async () => {
        if (!confirm('Деактивировать учётную запись? Вернуть её будет нельзя.')) return null;
        return changeStatus(account, 'deactivated');
      },
      'button button--danger',
    ),
  );
  return buttons;
}

async function changeStatus(account: Account, status: string): Promise<string> {
  await api('PATCH', `/accounts/${account.id}/status`, { status });
  await refreshTables();
  return `Статус учётной записи «${account.login}» изменён.`;
}

/** В форме новой записи — инструкторы, у которых ещё нет учётной записи. */
function fillAccountInstructors(): void {
  const taken = new Set(accounts.map((account) => account.instructor_id));
  const free = instructors.filter((item) => item.status !== 'dismissed' && !taken.has(item.id));
  options('admin-account-instructor_id', free, 'Выберите инструктора', (item) => item.id, (item) => item.full_name);
}

// ---- Запросы субъектов персональных данных ----

/** Рисует таблицу запросов. */
async function loadRequests(): Promise<void> {
  requests = await api<PrivacyRequest[]>('GET', '/privacy/requests');

  table(
    'admin-privacy',
    [
      { title: 'Заявка', cell: (item) => applicationNumber(item.application_id) },
      { title: 'Вид запроса', cell: (item) => label(PRIVACY_KIND, item.kind) },
      { title: 'Получен', cell: (item) => ruDate(item.received_on) },
      { title: 'Срок исполнения', cell: (item) => ruDate(item.due_on) },
      { title: 'Статус', cell: (item) => badge(PRIVACY_STATUS, item.status) },
      { title: '', cell: requestButtons },
    ],
    requests,
    'Запросов нет',
  );
}

function requestButtons(item: PrivacyRequest): Node[] {
  if (item.status !== 'open') return [];

  const buttons: HTMLButtonElement[] = [];
  // Продлить можно только запрос о предоставлении данных и только один раз.
  if (item.kind === 'provide' && !item.extended) {
    buttons.push(
      action('Продлить', MESSAGE, async () => {
        await api('POST', `/privacy/requests/${item.id}/extend`);
        await refreshTables();
        return 'Срок исполнения запроса продлён.';
      }),
    );
  }
  buttons.push(action('Исполнить', MESSAGE, () => prepareResolution(item)));
  return buttons;
}

/** Открывает форму исполнения запроса. Для уточнения данных в неё подставляются сведения заявки. */
async function prepareResolution(item: PrivacyRequest): Promise<null> {
  resolving = item;
  show('admin-resolve-form', true);
  text('admin-resolve-title', `${label(PRIVACY_KIND, item.kind)}, заявка № ${applicationNumber(item.application_id)}`);

  const correct = item.kind === 'correct';
  showFields('admin-correct-box', correct);
  if (correct) fillForm('admin-correct', await api<Application>('GET', `/applications/${item.application_id}`));

  element('admin-resolve-form').scrollIntoView({ block: 'start' });
  return null;
}

// ---- Журнал действий ----

/** Рисует последние сто записей журнала: кто, когда и что сделал. */
async function loadAudit(): Promise<void> {
  const entries = await api<AuditEntry[]>('GET', '/audit' + query({ limit: '100' }));
  const names = new Map(accounts.map((account) => [account.id, account.full_name]));

  table(
    'admin-audit',
    [
      { title: 'Время', cell: (entry) => ruDateTime(entry.created_at) },
      { title: 'Кто', cell: (entry) => names.get(entry.actor_id ?? '') ?? '—' },
      { title: 'Действие', cell: (entry) => entry.action },
      { title: 'Объект', cell: (entry) => `${entry.entity_type} ${entry.entity_id?.slice(0, 8) ?? ''}` },
    ],
    entries,
    'Записей нет',
  );
}

/** Обновляет таблицы после любого действия на странице, чтобы журнал показывал это действие сразу. */
async function refreshTables(): Promise<void> {
  await Promise.all([loadAccounts(), loadRequests()]);
  await loadAudit(); // имена участников журнал берёт из уже загруженных записей
}

export async function loadAdmin(): Promise<void> {
  show('admin-resolve-form', false);

  [instructors, accounts, applications] = await Promise.all([
    api<Instructor[]>('GET', '/instructors'),
    api<Account[]>('GET', '/accounts' + query({ limit: '200' })),
    api<Application[]>('GET', '/applications' + query({ limit: '200' })),
  ]);

  // по обезличенным делам запрос уже не зарегистрировать — сервер его отклонит
  const alive = applications.filter((app) => !app.anonymized);
  options('admin-privacy-application_id', alive, 'Выберите заявку', (app) => app.id, (app) => `№ ${app.number} — ${app.full_name}`);

  fillAccountInstructors();
  // учётные записи уже загружены — их таблицу рисуем сразу, остальные две загружаем
  drawAccounts();
  await Promise.all([loadRequests(), loadAudit()]);
}

export function initAdmin(): void {
  // Поле «Инструктор» нужно, только когда создаётся учётная запись инструктора.
  on('admin-account-role', 'change', () => showFields('admin-account-instructor-box', value('admin-account-role') === 'instructor'));

  submit('admin-account-form', MESSAGE, async () => {
    const role = value('admin-account-role');
    await api('POST', '/accounts', {
      login: value('admin-account-login'),
      temporary_password: secret('admin-account-temporary_password'),
      full_name: value('admin-account-full_name'),
      role,
      email: value('admin-account-email') || null,
      instructor_id: role === 'instructor' ? value('admin-account-instructor_id') : null, // остальным ролям инструктор не нужен
    });
    resetForm('admin-account-form');
    showFields('admin-account-instructor-box', false);
    await refreshTables();
    fillAccountInstructors(); // список свободных инструкторов — уже с учётом новой записи
    return 'Учётная запись создана. Сообщите сотруднику логин и временный пароль.';
  });

  submit('admin-privacy-form', MESSAGE, async () => {
    await api('POST', '/privacy/requests', readForm('admin-privacy', ['application_id', 'kind']));
    await refreshTables();
    return 'Запрос зарегистрирован.';
  });

  submit('admin-resolve-form', MESSAGE, async () => {
    if (!resolving) return null;

    const body: Record<string, unknown> = { resolution: value('admin-resolve-resolution') };
    // для запроса об уточнении данных передаются исправленные сведения
    if (resolving.kind === 'correct') body.corrected_details = readForm('admin-correct', DETAILS, ['email']);

    await api('POST', `/privacy/requests/${resolving.id}/resolve`, body);
    resetForm('admin-resolve-form');
    show('admin-resolve-form', false);
    await refreshTables();
    return 'Запрос исполнен.';
  });
}
