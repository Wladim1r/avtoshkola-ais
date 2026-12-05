// Точка входа: какие страницы есть в приложении, кому они доступны и как между ними переходить.
//
// Приложение одностраничное: index.html один, а «страницы» — это разделы <section> в нём.
// Адрес вида http://localhost:5173/#/schedule называют маршрутом: после решётки стоит id раздела.
// При переходе открывается нужный раздел и вызывается функция load страницы — она загружает данные с сервера.

import './styles.css';
import { api } from './api';
import { clearMessage, click, element, message, show, text } from './dom';
import { ROLE, label } from './format';
import { loadSession, setMe } from './session';
import type { Account, Role } from './types';
import { initPasswordToggles } from './password';
import { initApply } from './pages/apply';
import { initLogin, loadLogin } from './pages/login';
import { initApplications, loadApplications } from './pages/applications';
import { initContracts, loadContracts } from './pages/contracts';
import { initSchedule, loadSchedule } from './pages/schedule';
import { initReference, loadReference } from './pages/reference';
import { initProgress, loadProgress } from './pages/progress';
import { initDocuments, loadDocuments } from './pages/documents';
import { initReports, loadReports } from './pages/reports';
import { initAdmin, loadAdmin } from './pages/admin';

export interface Page {
  id: string; // id раздела в адресе и в index.html: "schedule" → <section id="page-schedule">
  title: string; // заголовок вкладки браузера
  menu: string; // название пункта меню; пустая строка — пункта в меню нет
  roles: Role[] | null; // кому доступна страница: null — всем, включая гостей; [] — только гостям; иначе — перечисленным ролям
  load?: (me: Account | null) => Promise<void>; // вызывается при каждом открытии страницы
}

const pages: Page[] = [
  // Заявку подаёт посетитель, который ещё не вошёл. Сотрудникам и ученикам эта форма не нужна.
  { id: 'apply', title: 'Заявка на обучение', menu: 'Подать заявку', roles: [] },
  { id: 'login', title: 'Вход', menu: 'Вход', roles: null, load: loadLogin },
  { id: 'applications', title: 'Заявки', menu: 'Заявки', roles: ['admin'], load: loadApplications },
  { id: 'contracts', title: 'Договоры и зачисление', menu: 'Договоры', roles: ['admin'], load: loadContracts },
  { id: 'schedule', title: 'Расписание занятий', menu: 'Расписание', roles: ['admin', 'instructor', 'student'], load: loadSchedule },
  { id: 'reference', title: 'Ресурсы и группы', menu: 'Ресурсы', roles: ['admin'], load: loadReference },
  { id: 'progress', title: 'Успеваемость и экзамены', menu: 'Успеваемость', roles: ['admin', 'student'], load: loadProgress },
  { id: 'documents', title: 'Документы', menu: 'Документы', roles: ['admin', 'student'], load: loadDocuments },
  { id: 'reports', title: 'Отчёты', menu: 'Отчёты', roles: ['admin', 'director'], load: loadReports },
  { id: 'admin', title: 'Администрирование', menu: 'Администрирование', roles: ['admin'], load: loadAdmin },
];

// Обработчики событий страницы настраиваются один раз при запуске приложения — в функции init.
const initializers = [initApply, initLogin, initApplications, initContracts, initSchedule, initReference, initProgress, initDocuments, initReports, initAdmin];

function pageById(id: string): Page | undefined {
  return pages.find((page) => page.id === id);
}

function allowed(page: Page, account: Account | null): boolean {
  if (!page.roles) return true; // страница открыта всем, включая гостей
  if (account === null) return page.roles.length === 0; // гостю открыта только страница заявки
  return page.roles.includes(account.role); // вошедшим — страницы их роли
}

/** Первая страница, которую видит пользователь: у каждой роли своя, у гостя — заявка. */
function home(account: Account | null): string {
  if (!account) return 'apply';
  if (account.must_change_password) return 'login';
  const first = pages.find((page) => allowed(page, account) && page.id !== 'login');
  return first ? first.id : 'login';
}

/** Открывает страницу по id. Если она уже открыта — просто обновляет её. */
async function open(id: string): Promise<void> {
  if (location.hash === `#/${id}`) await route(); // адрес не изменится, событие не придёт
  else location.hash = `#/${id}`; // адрес изменится, и route() вызовется сам
}

/** Рисует меню: показывает пункты, доступные роли, и подсвечивает открытую страницу. */
function drawMenu(active: Page, account: Account | null): void {
  const nav = element('nav');
  nav.replaceChildren();
  // Пока не сменён временный пароль, сервер пускает только на страницу входа — остальные пункты не показываем.
  const mustChange = account !== null && account.must_change_password;

  for (const page of pages) {
    if (mustChange && page.id !== 'login') continue;
    if (!page.menu || !allowed(page, account)) continue;
    if (page.id === 'login' && account !== null && !mustChange) continue; // «Вход» не нужен тем, кто уже вошёл

    const link = document.createElement('a');
    link.href = `#/${page.id}`;
    link.textContent = page.menu;
    link.className = page === active ? 'nav__link nav__link--active' : 'nav__link';
    nav.append(link);
  }
}

/** Показывает в шапке, кто вошёл. */
function drawUser(account: Account | null): void {
  show('user-info', account !== null);
  if (!account) return;
  text('user-name', account.full_name);
  text('user-role', label(ROLE, account.role));
}

/** Открывает страницу, записанную в адресе. Вызывается при каждом изменении адреса. */
async function route(): Promise<void> {
  const account = await loadSession(); // уточняем у сервера: сессия могла истечь
  const page = pageById(location.hash.slice(2)); // "#/schedule" → "schedule"

  // Страница неизвестна, закрыта для роли или нужно сменить пароль — отправляем на стартовую.
  if (!page || !allowed(page, account) || (account?.must_change_password && page.id !== 'login')) {
    await open(home(account));
    return;
  }

  for (const candidate of pages) show(`page-${candidate.id}`, candidate === page);
  document.title = `${page.title} — АИС «Автошкола»`;
  drawMenu(page, account);
  drawUser(account);
  clearMessage('global-message');
  window.scrollTo(0, 0);

  try {
    await page.load?.(account);
  } catch (error) {
    // Ошибку показываем вверху страницы: например, «Сервер недоступен».
    message('global-message', 'error', error instanceof Error ? error.message : 'Неизвестная ошибка');
  }
}

async function start(): Promise<void> {
  initPasswordToggles();
  for (const initialize of initializers) initialize();

  click('logout-button', 'global-message', async () => {
    await api('POST', '/auth/logout');
    setMe(null);
    await open('apply');
  });

  window.addEventListener('hashchange', route); // переход по ссылке или ввод адреса
  await route();
}

start();
