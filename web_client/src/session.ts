// Текущая сессия: кто вошёл в систему.

import { api } from './api';
import type { Account } from './types';

let current: Account | null = null; // null — гость, никто не вошёл

/** Кто сейчас вошёл. */
export function me(): Account | null {
  return current;
}

export function setMe(account: Account | null): void {
  current = account;
}

/**
 * Спрашивает у сервера, чья это сессия: сервер узнаёт ученика по cookie.
 * Если сессии нет или сервер недоступен, считается, что никто не вошёл.
 */
export async function loadSession(): Promise<Account | null> {
  try {
    current = await api<Account>('GET', '/auth/me');
  } catch {
    current = null;
  }

  return current;
}
