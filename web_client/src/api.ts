import type { Evidence, Slot, ValidationIssue } from './types';
import { synchronizeSchoolTime } from './format';

// Все запросы уходят на тот же адрес, что и сама страница, — их пересылает
// бэкенду прокси из vite.config.ts. Поэтому cookie сессии работают без лишних настроек.
const BASE = '/api/v1';

/** Сведения об ошибке, которые сервер кладёт в поле details. */
export interface ErrorDetails {
  slots?: Slot[]; // свободное время, когда занятие пересекается с другими
  errors?: ValidationIssue[]; // ошибки проверки полей
}

export class ApiError extends Error {
  readonly status: number; // код HTTP-ответа; 0 — сервер недоступен
  readonly details: ErrorDetails;

  constructor(status: number, message: string, details: ErrorDetails = {}) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/** Читает JSON из ответа. Если тела нет или это не JSON — возвращает пустой объект. */
async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    const data: unknown = await response.json();
    return isRecord(data) ? data : {};
  } catch {
    return {};
  }
}

/** Отправляет запрос. Если сервер ответил ошибкой — выбрасывает ApiError с его текстом. */
async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const options: RequestInit = { method, credentials: 'same-origin' }; // cookie сессии

  if (body instanceof FormData) {
    options.body = body; // для файлов браузер сам ставит заголовок Content-Type
  } else if (body !== undefined) {
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(body);
  }

  let response: Response;

  try {
    response = await fetch(`${BASE}${path}`, options);
  } catch {
    throw new ApiError(0, 'Сервер недоступен. Проверьте, запущен ли бэкенд.');
  }

  synchronizeSchoolTime(response.headers.get('X-School-Time'));

  if (response.ok) return response;

  const data = await readJson(response);
  const message = typeof data.message === 'string' ? data.message : `Ошибка сервера (код ${response.status})`;
  const details: ErrorDetails = isRecord(data.details) ? (data.details as ErrorDetails) : {};

  // Сессии нет или она истекла — возвращаем на страницу входа.
  if (response.status === 401 && !path.startsWith('/auth/')) location.hash = '#/login';

  throw new ApiError(response.status, message, details);
}

/**
 * Вызов API. В угловых скобках указывают, данные какого типа ждут от сервера:
 *   const applications = await api<Application[]>('GET', '/applications');
 */
export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body);

  // 204 — «нет содержимого»: так сервер отвечает на выход и на удаление
  let data: unknown = null;

  if (response.status !== 204) {
    try {
      data = await response.json();
    } catch {
      throw new ApiError(response.status, 'Сервер вернул неожиданный ответ');
    }
  }

  return data as T;
}

/** Собирает строку запроса: { status: 'review', group: '' } даёт "?status=review". */
export function query(params: Record<string, string>): string {
  const search = new URLSearchParams();

  for (const [name, value] of Object.entries(params)) {
    if (value !== '') search.append(name, value);
  }

  const text = search.toString();
  return text ? `?${text}` : '';
}

/** Загружает скан документа-основания и возвращает созданную запись. */
export async function uploadEvidence(data: {
  kind: string;
  number: string;
  issued_on: string;
  file: File;
  application_id?: string | null;
}): Promise<Evidence> {
  const form = new FormData();
  form.append('file', data.file);
  form.append('kind', data.kind);
  form.append('number', data.number);
  form.append('issued_on', data.issued_on);
  form.append('signed', 'true'); // сервер принимает только сканы подписанных оригиналов

  if (data.application_id) form.append('application_id', data.application_id);

  return api<Evidence>('POST', '/evidence', form);
}

/** Скачивает файл с сервера. Нужна cookie сессии, поэтому файл получают через fetch. */
export async function download(path: string, filename: string): Promise<void> {
  const response = await send('GET', path);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
