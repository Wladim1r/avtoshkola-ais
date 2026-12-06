// Страница «Отчёты»: показатели работы автошколы. Доступна руководителю и администратору.

import { api, query } from '../api';
import { badge, element, show, submit, table } from '../dom';
import { APPLICATION_STATUS, RESOURCE_TYPE, label, money, moscowToday } from '../format';
import type { FunnelRow, LoadRow, ProgressRow, RevenueRow, Signal } from '../types';

const MESSAGE = 'reports-message';

const CARDS = ['load', 'revenue', 'funnel', 'progress', 'signals'];

/** «9:00–10:00» — час, на который пришлись минуты занятия. */
function hourRange(hour: number): string {
  const from = String(hour).padStart(2, '0');
  const to = String(hour + 1).padStart(2, '0');
  return `${from}:00–${to}:00`;
}

/** «2026-12-01» → «декабрь 2026». */
function month(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  const name = date.toLocaleString('ru-RU', { month: 'long', timeZone: 'UTC' });
  return `${name} ${date.getUTCFullYear()}`;
}

export async function loadReports(): Promise<void> {
  // По умолчанию отчёт строится с начала месяца по сегодня.
  const today = moscowToday();
  element<HTMLInputElement>('reports-from').value = `${today.slice(0, 7)}-01`;
  element<HTMLInputElement>('reports-to').value = today;

  for (const card of CARDS) show(`reports-${card}-card`, false);
}

export function initReports(): void {
  submit('reports-form', MESSAGE, async () => {
    // Загрузка, выручка и воронка считаются за период, успеваемость и сигналы — на текущий момент.
    const period = query({ from_on: element<HTMLInputElement>('reports-from').value, to_on: element<HTMLInputElement>('reports-to').value });
    const [load, revenue, funnel, progress, signals] = await Promise.all([
      api<LoadRow[]>('GET', '/reports/load' + period),
      api<RevenueRow[]>('GET', '/reports/revenue' + period),
      api<FunnelRow[]>('GET', '/reports/funnel' + period),
      api<ProgressRow[]>('GET', '/reports/progress'),
      api<Signal[]>('GET', '/reports/signals'),
    ]);

    table(
      'reports-load',
      [
        { title: 'Ресурс', cell: (row) => label(RESOURCE_TYPE, row.resource_type) },
        { title: 'Название', cell: (row) => row.name },
        { title: 'Час', cell: (row) => hourRange(row.hour) },
        { title: 'Запланировано, мин', cell: (row) => row.planned_minutes },
        { title: 'Проведено, мин', cell: (row) => row.completed_minutes },
      ],
      load,
      'Занятий за период не было',
    );

    table(
      'reports-revenue',
      [
        { title: 'Месяц', cell: (row) => month(row.month) },
        { title: 'Платежи', cell: (row) => money(row.payments) },
        { title: 'Возвраты', cell: (row) => money(row.refunds) },
        { title: 'Итого', cell: (row) => money(row.net) },
      ],
      revenue,
      'Платежей за период не было',
    );

    table(
      'reports-funnel',
      [
        { title: 'Статус заявки', cell: (row) => badge(APPLICATION_STATUS, row.status) },
        { title: 'Заявок', cell: (row) => row.count },
      ],
      funnel,
      'Заявок за период не было',
    );

    table(
      'reports-progress',
      [
        { title: 'ФИО', cell: (row) => row.full_name },
        { title: 'Теория, ч', cell: (row) => `${row.progress.theory_hours} из ${row.progress.theory_required}` },
        { title: 'Вождение, ч', cell: (row) => `${row.progress.driving_hours} из ${row.progress.driving_required}` },
        { title: 'Допуск к экзамену', cell: (row) => (row.progress.eligible ? 'Да' : 'Нет') },
      ],
      progress,
      'Учеников нет',
    );

    // В сигнале указан только id ученика, поэтому имя ищем в отчёте об успеваемости.
    const names = new Map(progress.map((row) => [row.student_id, row.full_name]));
    const list = element('reports-signals');
    list.replaceChildren();

    for (const signal of signals) {
      const item = document.createElement('p');
      const who = signal.kind === 'behind_plan' ? names.get(signal.entity_id) : `документ ${signal.entity_id.slice(0, 8)}`;
      item.textContent = `${signal.message} — ${who}.`;
      list.append(item);
    }

    if (signals.length === 0) {
      const note = document.createElement('p');
      note.className = 'empty';
      note.textContent = 'Сигналов нет';
      list.append(note);
    }

    for (const card of CARDS) show(`reports-${card}-card`, true);
    return 'Отчёты построены.';
  });
}
