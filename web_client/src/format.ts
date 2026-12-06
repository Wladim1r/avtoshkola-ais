// Перевод кодов сервера на русский язык и форматирование дат, времени и сумм.

export type Dictionary = Record<string, string>;

let schoolTimeOffset = 0;

export function synchronizeSchoolTime(value: string | null): void {
  if (!value) return;

  const timestamp = Date.parse(value);

  if (!Number.isNaN(timestamp)) {
    schoolTimeOffset = timestamp - Date.now();
  }
}

export function schoolNow(): Date {
  return new Date(Date.now() + schoolTimeOffset);
}

// Сервер хранит статусы и виды короткими кодами. Эти словари превращают код в русское название.
export const ROLE: Dictionary = {
  admin: 'Администратор',
  instructor: 'Инструктор',
  student: 'Ученик',
  director: 'Руководитель',
};

export const APPLICATION_STATUS: Dictionary = {
  submitted: 'Подана',
  review: 'На проверке',
  incomplete: 'Нужно дозаполнить',
  rejected: 'Отклонена',
  contract: 'К договору',
  archived: 'В архиве',
};

export const STUDENT_STATUS: Dictionary = {
  enrolled: 'Зачислен',
  learning: 'Обучается',
  attested: 'Аттестован',
  graduated: 'Выпущен',
  expelled: 'Отчислен',
};

export const CONTRACT_STATUS: Dictionary = {
  draft: 'Черновик',
  signed: 'Подписан',
  fulfilled: 'Исполнен',
  terminated: 'Расторгнут',
};

export const LESSON_KIND: Dictionary = {
  theory: 'Теория',
  driving: 'Вождение',
};

export const LESSON_STATUS: Dictionary = {
  planned: 'Запланировано',
  done: 'Проведено',
  rescheduled: 'Перенесено',
  cancelled: 'Отменено',
};

export const DOCUMENT_KIND: Dictionary = {
  contract: 'Договор',
  order: 'Приказ о зачислении',
  reference: 'Справка',
  group_journal: 'Журнал группы',
  certificate: 'Свидетельство об окончании',
};

export const DOCUMENT_STATUS: Dictionary = {
  draft: 'Черновик',
  signed: 'Подписан',
  void: 'Погашен',
};

export const ACCOUNT_STATUS: Dictionary = {
  created: 'Создана, пароль не сменён',
  active: 'Активна',
  blocked: 'Заблокирована',
  deactivated: 'Деактивирована',
};

export const INSTRUCTOR_STATUS: Dictionary = {
  working: 'Работает',
  unavailable: 'Недоступен',
  dismissed: 'Уволен',
};

export const PRIVACY_KIND: Dictionary = {
  provide: 'Предоставление данных',
  correct: 'Уточнение данных',
  block: 'Блокирование обработки',
  destroy: 'Уничтожение данных',
};

export const PRIVACY_STATUS: Dictionary = {
  open: 'Открыт',
  resolved: 'Исполнен',
  restricted: 'Отложен: есть договор',
};

export const RESOURCE_TYPE: Dictionary = {
  instructor: 'Инструктор',
  car: 'Автомобиль',
};

/** Русское название кода. Если код в словаре не найден, показывается как есть. */
export function label(dictionary: Dictionary, code: string): string {
  return dictionary[code] ?? code;
}

// Цвет статуса в таблицах: зелёный — всё хорошо, красный — отказ или отмена, серый — в работе.
const GOOD = ['active', 'signed', 'done', 'attested', 'graduated', 'fulfilled', 'working', 'resolved', 'enrolled', 'learning'];
const BAD = ['rejected', 'cancelled', 'void', 'blocked', 'deactivated', 'dismissed', 'expelled', 'terminated'];

export function tone(code: string): 'ok' | 'bad' | 'none' {
  if (GOOD.includes(code)) return 'ok';
  if (BAD.includes(code)) return 'bad';
  return 'none';
}

// ---- Даты и время ----

// Автошкола живёт по московскому времени, перевода часов там нет: всегда UTC+3.
const MOSCOW = 'Europe/Moscow';
const MOSCOW_SHIFT = 3 * 60 * 60 * 1000; // на столько миллисунд московское время опережает UTC

const DAY = new Intl.DateTimeFormat('ru-RU', { timeZone: MOSCOW, day: '2-digit', month: '2-digit', year: 'numeric' });
const TIME = new Intl.DateTimeFormat('ru-RU', { timeZone: MOSCOW, hour: '2-digit', minute: '2-digit' });

/** Переводит дату из поля <input type="date"> ("2026-12-05") в объект Date. */
export function parseDay(day: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) return null;
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
}

function twoDigits(number: number): string {
  return String(number).padStart(2, '0');
}

/** Дата объекта Date в виде "2026-12-05" — так записываются значения в поля дат. */
function dayOf(date: Date): string {
  return `${date.getFullYear()}-${twoDigits(date.getMonth() + 1)}-${twoDigits(date.getDate())}`;
}

/** Сегодняшняя дата по московскому времени в виде "2026-12-05". */
export function moscowToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: MOSCOW, year: 'numeric', month: '2-digit', day: '2-digit' }).format(schoolNow());
}

/** "2026-12-05" → "05.12.2026". */
export function ruDate(day: string | null): string {
  if (!day) return '—';
  return day.split('-').reverse().join('.');
}

/** "2026-12-05T10:00:00+03:00" → "05.12.2026 10:00" (по московскому времени). */
export function ruDateTime(moment: string): string {
  const date = new Date(moment);
  return `${DAY.format(date)} ${TIME.format(date)}`;
}

/** "2026-12-05T10:00:00+03:00" → "10:00". */
export function ruTime(moment: string): string {
  return TIME.format(new Date(moment));
}

/** "2026-12-05T10:00:00+03:00" → "2026-12-05T10:00" — значение для поля <input type="datetime-local">. */
export function localInput(moment: string): string {
  return new Date(new Date(moment).getTime() + MOSCOW_SHIFT).toISOString().slice(0, 16);
}

/** Дата и время из полей ввода → строка для сервера: "2026-12-05" + "10:00" → "2026-12-05T10:00:00+03:00". */
export function moscowDateTime(day: string, time: string): string {
  return `${day}T${time}:00+03:00`;
}

/** "2026-12-05T10:00" из поля datetime-local → "2026-12-05T10:00:00+03:00". */
export function moscowDateTimeInput(local: string): string {
  return `${local}:00+03:00`;
}

/** С понедельника по воскресенье той недели, в которую попадает дата "2026-12-05". */
export function weekOf(day: string): { from: string; to: string } {
  const today = parseDay(day) ?? new Date();
  const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7));
  const sunday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);
  return { from: dayOf(monday), to: dayOf(sunday) };
}

// ---- Числа ----

/** "5000.00" → "5 000,00 ₽". */
export function money(amount: string): string {
  return `${Number(amount).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽`;
}

/** Число из поля ввода → строка с двумя знаками после запятой ("5000" → "5000.00"), как ждёт сервер. */
export function moneyInput(number: number): string {
  return number.toFixed(2);
}

/** Возраст на дату target для человека, родившегося birth. */
export function ageOn(birth: Date, target: Date): number {
  let age = target.getFullYear() - birth.getFullYear();
  const noBirthdayYet = target.getMonth() < birth.getMonth() || (target.getMonth() === birth.getMonth() && target.getDate() < birth.getDate());
  if (noBirthdayYet) age -= 1;
  return age;
}

/** Выбирает нужную форму слова: plural(1, ['год', 'года', 'лет']) → "год". */
export function plural(count: number, forms: [string, string, string]): string {
  const last = count % 10;
  const hundred = count % 100;
  if (last === 1 && hundred !== 11) return forms[0];
  if (last >= 2 && last <= 4 && (hundred < 12 || hundred > 14)) return forms[1];
  return forms[2];
}
