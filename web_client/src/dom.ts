// Помощники для работы со страницей: найти элемент, прочитать форму, построить таблицу.
// Всё создаётся через document.createElement, поэтому текст, пришедший с сервера,
// показывается как текст и не может исполниться как HTML.

import { ApiError } from './api';
import { label, tone, type Dictionary } from './format';

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

export type FormValue = string | number | boolean | null;

/** Что можно показать в ячейке таблицы: текст, готовый элемент или список элементов (кнопок). */
export type Cell = string | number | Node | Node[] | null;

export interface Column<T> {
  title: string; // название столбца
  cell(item: T): Cell; // что записать в ячейку строки item
}

function isField(element: Element | null): element is Field {
  return element instanceof HTMLInputElement || element instanceof HTMLSelectElement || element instanceof HTMLTextAreaElement;
}

/** Находит элемент по id. Если элемента нет — это ошибка в index.html, о ней сразу видно в консоли. */
export function element<T extends HTMLElement>(id: string): T {
  const found = document.getElementById(id);
  if (!found) throw new Error(`На странице нет элемента с id="${id}"`);
  return found as T;
}

// ---- Поля ввода ----

export function value(id: string): string {
  return element<Field>(id).value.trim();
}

/** Значение поля пароля. В отличие от value, пробелы по краям не обрезаются. */
export function secret(id: string): string {
  return element<HTMLInputElement>(id).value;
}

export function setValue(id: string, text: string): void {
  element<Field>(id).value = text;
}

export function checked(id: string): boolean {
  return element<HTMLInputElement>(id).checked;
}

export function setChecked(id: string, state: boolean): void {
  element<HTMLInputElement>(id).checked = state;
}

export function resetForm(formId: string): void {
  element<HTMLFormElement>(formId).reset();
}

export function file(id: string): File {
  const found = element<HTMLInputElement>(id).files?.[0];
  if (!found) throw new Error('Выберите файл');
  return found;
}

/**
 * Читает поля формы в объект для отправки на сервер.
 * У полей в index.html id состоит из префикса и названия: prefix + "-full_name".
 * Названия в объекте совпадают с названиями полей в контракте API.
 * Числовые поля превращаются в числа, флажки — в true/false,
 * а пустые необязательные поля из списка optional — в null.
 */
export function readForm(prefix: string, names: string[], optional: string[] = []): Record<string, FormValue> {
  const body: Record<string, FormValue> = {};

  for (const name of names) {
    const input = element<Field>(`${prefix}-${name}`);

    if (input instanceof HTMLInputElement && input.type === 'checkbox') body[name] = input.checked;
    else if (input instanceof HTMLInputElement && input.type === 'number') body[name] = Number(input.value);
    else body[name] = input.value.trim();

    if (body[name] === '' && optional.includes(name)) body[name] = null;
  }

  return body;
}

/** Заполняет поля формы значениями объекта. У полей с флажком значение true включает флажок. */
export function fillForm(prefix: string, data: object): void {
  for (const [name, value] of Object.entries(data)) {
    const input = document.getElementById(`${prefix}-${name}`);
    if (!isField(input)) continue;
    if (input instanceof HTMLInputElement && input.type === 'checkbox') input.checked = value === true;
    else input.value = value === null || value === undefined ? '' : String(value);
  }
}

/** Заполняет выпадающий список вариантами. Первый вариант — подсказка с пустым значением. */
export function options<T>(id: string, items: T[], placeholder: string, getValue: (item: T) => string, getLabel: (item: T) => string): void {
  const select = element<HTMLSelectElement>(id);
  select.replaceChildren();
  if (placeholder) select.append(new Option(placeholder, ''));
  for (const item of items) select.append(new Option(getLabel(item), getValue(item)));
}

export interface Choice {
  value: string; // что вернёт chosen, если выбрать этот пункт
  label: string; // текст рядом с переключателем
}

/** Рисует список переключателей: включить можно только один из списка. */
export function radioList(id: string, name: string, items: Choice[]): void {
  const box = element(id);
  box.replaceChildren();

  for (const item of items) {
    const label = document.createElement('label');
    const radio = document.createElement('input');
    radio.type = 'radio';
    radio.name = name;
    radio.value = item.value;
    label.append(radio, ` ${item.label}`);
    box.append(label);
  }
}

/** Значение включённого переключателя из группы name. Если ничего не включено — пустая строка. */
export function chosen(name: string): string {
  const radio = document.querySelector<HTMLInputElement>(`input[name="${name}"]:checked`);
  return radio?.value ?? '';
}

// ---- События ----

export function on(id: string, event: string, handler: (event: Event) => void): void {
  element(id).addEventListener(event, handler);
}

/** Кнопка, которая запускает действие и показывает его итог в сообщении messageId. */
export function click(buttonId: string, messageId: string, action: () => Promise<unknown>): void {
  on(buttonId, 'click', () => act(messageId, action));
}

/** Отправка формы: отменяет перезагрузку страницы, выполняет действие и показывает итог. */
export function submit(formId: string, messageId: string, action: () => Promise<unknown>): void {
  on(formId, 'submit', (event) => {
    event.preventDefault();
    act(messageId, action);
  });
}

/**
 * Выполняет действие — обычно запрос к серверу — и показывает итог в сообщении:
 * то, что вернуло действие, зелёным, а текст ошибки — красным.
 * Если действие вернуло null (пользователь передумал), сообщение скрывается.
 */
export async function act(messageId: string, action: () => Promise<unknown>): Promise<void> {
  try {
    const result = await action();

    if (result === null) clearMessage(messageId);
    else message(messageId, 'ok', typeof result === 'string' ? result : 'Готово');
  } catch (error) {
    message(messageId, 'error', errorText(error));
  }
}

/** Показывает сообщение. Тип ok — зелёное, error — красное. */
export function message(id: string, type: 'ok' | 'error', text: string): void {
  const box = element(id);
  box.className = `message message--${type}`;
  box.textContent = text;
  box.hidden = false;
}

export function clearMessage(id: string): void {
  const box = element(id);
  box.textContent = '';
  box.hidden = true;
}

// Перевод ошибок проверки полей: сервер присылает их с английскими текстами.
const VALIDATION: Dictionary = {
  missing: 'поле не заполнено',
  string_too_short: 'значение слишком короткое',
  string_too_long: 'значение слишком длинное',
  string_pattern_mismatch: 'неверный формат',
  int_parsing: 'нужно целое число',
  decimal_parsing: 'нужно число',
  decimal_not_greater: 'число должно быть больше нуля',
  greater_than_equal: 'слишком маленькое значение',
  less_than_equal: 'слишком большое значение',
  datetime_parsing: 'неверные дата и время',
  date_parsing: 'неверная дата',
  too_short: 'слишком мало элементов',
  too_long: 'слишком много элементов',
  literal_error: 'недопустимое значение',
};

function errorText(error: unknown): string {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : 'Неизвестная ошибка';

  // Если сервер не принял поля, перечисляем, что именно не так: "amount: нужно число".
  const issues = error.details.errors ?? [];
  if (issues.length === 0) return error.message;

  const parts = issues.map((issue) => `${issue.loc.slice(1).join('.')}: ${VALIDATION[issue.type] ?? issue.msg}`);
  return `${error.message}: ${parts.join('; ')}`;
}

// ---- Вывод на страницу ----

export function text(id: string, content: string): void {
  element(id).textContent = content;
}

/** Показывает элемент или прячет его. */
export function show(id: string, visible: boolean): void {
  element(id).hidden = !visible;
}

/**
 * Показывает или прячет часть формы, например блок «Согласие представителя».
 * Спрятанные поля ещё и выключаются: иначе браузер не дал бы отправить форму
 * из-за пустых обязательных полей, которых не видно.
 */
export function showFields(id: string, visible: boolean): void {
  const container = element(id);
  container.hidden = !visible;
  for (const input of container.querySelectorAll<Field>('input, select, textarea')) input.disabled = !visible;
}

/**
 * В форме есть поля с атрибутом data-kind: одни нужны для теории, другие для вождения.
 * Поля заданного вида показываются, а поля остальных видов прячутся и выключаются.
 */
export function showKind(formId: string, kind: string): void {
  for (const field of element(formId).querySelectorAll<HTMLElement>('[data-kind]')) {
    const visible = field.dataset.kind === kind;
    field.hidden = !visible;
    for (const input of field.querySelectorAll<Field>('input, select, textarea')) input.disabled = !visible;
  }
}

export function clear(id: string): void {
  element(id).replaceChildren();
}

/** Кладёт элемент внутрь другого, убрав оттуда всё прежнее. */
export function putInto(id: string, content: Node): void {
  clear(id);
  element(id).append(content);
}

export function button(itemLabel: string, onClick: () => void, className = 'button button--link'): HTMLButtonElement {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = className;
  button.textContent = itemLabel;
  button.addEventListener('click', onClick);
  return button;
}

/** Кнопка, которая запускает действие и показывает его итог в сообщении messageId. */
export function action(itemLabel: string, messageId: string, task: () => Promise<unknown>, className?: string): HTMLButtonElement {
  return button(itemLabel, () => act(messageId, task), className);
}

/** Статус в виде цветной метки: код status превращается в русское название. */
export function badge(dictionary: Dictionary, code: string): HTMLSpanElement {
  const span = document.createElement('span');
  span.className = `badge badge--${tone(code)}`;
  span.textContent = label(dictionary, code);
  return span;
}

function fillCell(cell: HTMLTableCellElement, content: Cell): void {
  if (Array.isArray(content)) {
    const actions = document.createElement('div');
    actions.className = 'actions';
    actions.append(...content);
    cell.append(actions);
  } else if (content instanceof Node) {
    cell.append(content);
  } else if (content !== null) {
    cell.textContent = String(content);
  }
}

/** Строит таблицу. Если строк нет — показывает текст emptyText. */
export function table<T>(id: string, columns: Column<T>[], rows: T[], emptyText = 'Нет данных'): void {
  const container = element(id);

  if (rows.length === 0) {
    const note = document.createElement('p');
    note.className = 'empty';
    note.textContent = emptyText;
    container.replaceChildren(note);
    return;
  }

  const head = document.createElement('thead');
  const headRow = document.createElement('tr');
  for (const column of columns) {
    const cell = document.createElement('th');
    cell.textContent = column.title;
    headRow.append(cell);
  }
  head.append(headRow);

  const body = document.createElement('tbody');
  for (const item of rows) {
    const row = document.createElement('tr');
    for (const column of columns) {
      const cell = document.createElement('td');
      fillCell(cell, column.cell(item));
      row.append(cell);
    }
    body.append(row);
  }

  const table = document.createElement('table');
  table.className = 'table';
  table.append(head, body);
  container.replaceChildren(table);
}
