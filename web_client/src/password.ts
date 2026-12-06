// «Глазок» — кнопка показать/скрыть пароль рядом с каждым полем пароля.
// Нажатие переключает поле между скрытым вводом (звёздочки) и открытым текстом.

// Иконка глаза: контур, зрачок и перечёркивающая линия. Разметка статичная, данных с сервера в ней нет.
const EYE =
  '<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">' +
  '<path d="M1.5 10c2.3-4.3 5.1-6.2 8.5-6.2s5.1 1.9 8.5 6.2c-2.3 4.3-5.1 6.2-8.5 6.2s-5.1-1.9-8.5-6.2z"/>' +
  '<circle cx="10" cy="10" r="2.7"/>' +
  '<path class="password__slash" d="M4 16.5 16 3.5"/>' +
  '</svg>';

/** Показывает пароль текстом (visible = true) или прячет его за звёздочками. */
function setVisible(input: HTMLInputElement, button: HTMLElement, visible: boolean): void {
  input.type = visible ? 'text' : 'password';
  button.classList.toggle('password__toggle--visible', visible);
  button.setAttribute('aria-pressed', String(visible)); // состояние кнопки для программ экранного доступа
  button.title = visible ? 'Скрыть пароль' : 'Показать пароль';
}

/** Добавляет кнопку к каждому полю пароля на странице. Вызывается один раз при запуске приложения. */
export function initPasswordToggles(): void {
  for (const input of document.querySelectorAll<HTMLInputElement>('input[type="password"]')) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'password__toggle';
    button.setAttribute('aria-label', 'Показать пароль');
    button.innerHTML = EYE;

    // Поле и кнопка лежат в одной обёртке, поэтому кнопка стоит на правом краю поля.
    const box = document.createElement('div');
    box.className = 'password';
    input.replaceWith(box);
    box.append(input, button);

    button.addEventListener('click', () => setVisible(input, button, input.type === 'password'));
    input.form?.addEventListener('reset', () => setVisible(input, button, false)); // после очистки формы пароль снова скрыт
  }
}
