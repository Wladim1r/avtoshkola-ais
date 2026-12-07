// Страница «Заявка на обучение»: проверка полей прямо при вводе и отправка заявки на сервер.

import { api } from '../api';
import { badge, element, message, on, putInto, readForm, show, text, value } from '../dom';
import { APPLICATION_STATUS, parseDay, ruDate, schoolNow } from '../format';
import type { Application } from '../types';

const FIELDS = ['full_name', 'birth_date', 'phone', 'category', 'email'];

let showMistakes = false; // ошибки под полями появляются только после первой попытки отправить заявку

/** Проверяет все поля и возвращает ошибки в виде «название поля → текст ошибки». */
function validate(): Record<string, string> {
  const errors: Record<string, string> = {};
  const birth = parseDay(value('apply-birth_date'));

  if (!value('apply-full_name')) errors.full_name = 'Укажите фамилию, имя и отчество';

  if (!birth) errors.birth_date = 'Укажите дату рождения';
  else if (birth > schoolNow()) errors.birth_date = 'Дата рождения не может быть в будущем';

  if (!/^\+?[0-9]{7,15}$/.test(value('apply-phone'))) errors.phone = 'Телефон: от 7 до 15 цифр, можно с плюсом в начале';

  const email = value('apply-email');

  if (!email) {
    errors.email = 'Укажите электронную почту для приглашения в автошколу';
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    errors.email = 'Проверьте адрес электронной почты';
  }

  return errors;
}

/** Подписывает под каждым полем его ошибку, а само поле обводит красным. */
function showErrors(): void {
  const errors = validate();

  for (const name of FIELDS) {
    element(`apply-${name}`).classList.toggle('input--invalid', name in errors);
    text(`apply-error-${name}`, errors[name] ?? '');
  }
}

function refresh(): void {
  if (showMistakes) showErrors(); // до первой отправки не мешаем тому, кто ещё печатает
}

/** Отправляет заявку. Если в форме есть ошибки, показывает их и ставит курсор на первое поле. */
async function send(): Promise<void> {
  const errors = validate();

  if (Object.keys(errors).length > 0) {
    showMistakes = true;
    showErrors();
    element(`apply-${Object.keys(errors)[0]}`).focus();
    return;
  }

  try {
    const application = await api<Application>('POST', '/applications', readForm('apply', FIELDS));
    show('apply-form', false);
    show('apply-result', true);
    text('apply-result-number', application.number);
    text(
      'apply-result-end',
      `Предварительная дата окончания обучения: ${ruDate(application.expected_end)}. ` +
        'Группу уточнят при оформлении.',
    );
    putInto('apply-result-status', badge(APPLICATION_STATUS, application.status));
  } catch (error) {
    message('apply-message', 'error', error instanceof Error ? error.message : 'Неизвестная ошибка');
  }
}

export function initApply(): void {
  on('apply-form', 'input', refresh); // печать текста
  on('apply-form', 'change', refresh); // выбор даты или категории
  on('apply-form', 'submit', (event) => {
    event.preventDefault(); // без этого браузер перезагрузил бы страницу
    send();
  });

  on('apply-again', 'click', () => {
    element<HTMLFormElement>('apply-form').reset();
    showMistakes = false;
    showErrors();
    show('apply-result', false);
    show('apply-form', true);
  });
}
