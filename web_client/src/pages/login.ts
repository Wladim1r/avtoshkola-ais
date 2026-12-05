// Страница «Вход»: вход по логину и паролю, обязательная смена временного пароля.

import { api } from '../api';
import { resetForm, secret, show, submit, text, value } from '../dom';
import { ROLE, label } from '../format';
import { setMe } from '../session';
import type { Account } from '../types';

/** Показывает нужную форму: смену пароля, вход или подсказку «вы уже вошли». */
function draw(account: Account | null): void {
  const mustChange = account !== null && account.must_change_password;
  const entered = account !== null && !mustChange;

  show('login-password-form', mustChange);
  show('login-form', account === null);
  show('login-already', entered);

  if (entered) {
    text(
      'login-already',
      `Вы уже вошли как ${account.full_name} (${label(ROLE, account.role)}). ` +
        'Чтобы войти под другой учётной записью, нажмите «Выйти» в шапке.',
    );
  }
}

export async function loadLogin(account: Account | null): Promise<void> {
  draw(account);
}

export function initLogin(): void {
  submit('login-form', 'login-message', async () => {
    const account = await api<Account>('POST', '/auth/login', {
      login: value('login-login'),
      password: secret('login-password'),
    });

    setMe(account); // запоминаем, кто вошёл: это нужно меню и страницам
    resetForm('login-form');

    if (account.must_change_password) {
      draw(account); // остаёмся на странице и показываем смену пароля
      return null; // без сообщения: форма смены пароля сама объясняет, что делать
    }

    location.hash = '#/'; // адрес без страницы: приложение откроет стартовую страницу для роли
    return null; // страница сразу меняется, сообщение не нужно
  });

  submit('login-password-form', 'login-message', async () => {
    await api<void>('POST', '/auth/password', {
      current_password: secret('login-current_password'),
      new_password: secret('login-new_password'),
    });

    setMe(null); // после смены пароля сервер закрывает сессию
    resetForm('login-password-form');
    draw(null);
    return 'Пароль изменён. Войдите с новым паролем.';
  });
}
