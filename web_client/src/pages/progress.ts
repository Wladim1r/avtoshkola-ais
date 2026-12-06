// Страница «Успеваемость и экзамены».
// Администратор видит всех учеников, вносит результаты внутреннего экзамена и выпускает учеников.
// Ученик видит только свои часы и свои результаты.

import { api, uploadEvidence } from '../api';
import { action, button, element, file, readForm, resetForm, show, submit, table, text, value } from '../dom';
import { LESSON_KIND, STUDENT_STATUS, label, money, moscowToday, ruDate } from '../format';
import { me } from '../session';
import type { Account, ExamAttempt, Progress, ProgressRow, Student, StudentFile } from '../types';

const MESSAGE = 'progress-message';

let rows: ProgressRow[] = []; // ученики с их прогрессом — их видит администратор
let opened: StudentFile | null = null; // личное дело ученика в открытой карточке

function isAdmin(): boolean {
  return me()?.role === 'admin';
}

/** «12 из 130» — сколько часов пройдено и сколько требует учебный план. */
function hours(done: number, required: number): string {
  return `${done} из ${required}`;
}

/** Таблица всех учеников. Её видит только администратор. */
function drawStudents(): void {
  table(
    'progress-table',
    [
      { title: 'ФИО', cell: (row) => row.full_name },
      { title: 'Теория, ч', cell: (row) => hours(row.progress.theory_hours, row.progress.theory_required) },
      { title: 'Вождение, ч', cell: (row) => hours(row.progress.driving_hours, row.progress.driving_required) },
      { title: 'Допуск к экзамену', cell: (row) => (row.progress.eligible ? 'Да' : 'Нет') },
      { title: '', cell: (row) => button('Открыть', () => openStudent(row.student_id)) },
    ],
    rows,
    'Учеников нет',
  );
}

/** Открывает карточку ученика: часы обучения, экзамены и доступные действия. */
async function openStudent(id: string): Promise<void> {
  const file = await api<StudentFile>('GET', `/students/${id}`);
  const progress = await api<Progress>('GET', `/students/${id}/progress`);
  const exams = await api<ExamAttempt[]>('GET', `/students/${id}/exams`);
  opened = file;

  show('progress-card', true);
  text('progress-name', file.application.full_name);
  text(
    'progress-summary',
    `Статус: ${label(STUDENT_STATUS, file.student.status)}. Договор № ${file.contract.number} на ${money(file.contract.amount)}. ` +
      `Теория: ${hours(progress.theory_hours, progress.theory_required)} ч, вождение: ${hours(progress.driving_hours, progress.driving_required)} ч. ` +
      `К экзамену ${progress.eligible ? 'допущен' : 'не допущен — часы не набраны'}.`,
  );

  table(
    'progress-exams',
    [
      { title: 'Часть экзамена', cell: (exam) => label(LESSON_KIND, exam.kind) },
      { title: 'Попытка', cell: (exam) => exam.attempt_number },
      { title: 'Дата', cell: (exam) => ruDate(exam.examined_on) },
      { title: 'Результат', cell: (exam) => (exam.annulled_reason ? 'Аннулирован' : exam.passed ? 'Сдано' : 'Не сдано') },
      {
        title: '',
        cell: (exam) => {
          if (!isAdmin() || file.student.archive_year !== 0 || exam.annulled_reason) {
            return null;
          }

          return action('Аннулировать', MESSAGE, () => annul(exam));
        },
      },
    ],
    exams,
    'Экзамены ещё не сдавались',
  );

  // Результат экзамена вносит администратор и только ученику в обучении.
  show('progress-exam-form', isAdmin() && file.student.status === 'learning');
  element<HTMLInputElement>('progress-exam-examined_on').max = moscowToday();

  // Выпустить можно аттестованного ученика — того, кто сдал обе части экзамена.
  const actions = element('progress-actions');
  actions.replaceChildren();
  if (isAdmin() && file.student.status === 'attested') {
    actions.append(action('Выпустить ученика', MESSAGE, graduate, 'button button--primary'));
  }
  element('progress-card').scrollIntoView({ block: 'start' });
}

/** Аннулирование результата: причину спрашиваем в диалоговом окне браузера. */
async function annul(exam: ExamAttempt): Promise<string | null> {
  const reason = prompt('Почему результат аннулируется?');
  if (!reason) return null; // пользователь закрыл окно
  await api('POST', `/exams/${exam.id}/annul`, { reason });
  await openStudent(exam.student_id);
  return 'Результат экзамена аннулирован.';
}

async function graduate(): Promise<string> {
  if (!opened) return '';
  const student = await api<Student>('POST', `/students/${opened.student.id}/graduate`);
  await openStudent(opened.student.id);
  rows = await api<ProgressRow[]>('GET', '/reports/progress');
  drawStudents();
  return `Ученик выпущен, дата выпуска ${ruDate(student.completed_on)}.`;
}

export async function loadProgress(account: Account | null): Promise<void> {
  if (!account) return;

  if (account.role === 'student') {
    // Ученик видит только себя: таблица всех учеников ему не нужна.
    text('progress-lead', 'Ваши часы обучения и результаты внутреннего экзамена.');
    show('progress-list-card', false);
    if (account.student_id) await openStudent(account.student_id);
    return;
  }

  text('progress-lead', 'Часы учеников и внутренние экзамены. Свидетельство об окончании формируется на странице «Документы».');
  show('progress-list-card', true);
  show('progress-card', false);
  rows = await api<ProgressRow[]>('GET', '/reports/progress');
  drawStudents();
}

export function initProgress(): void {
  submit('progress-exam-form', MESSAGE, async () => {
    if (!opened) return null;

    // Результат вносится по подписанной ведомости: сначала загружаем её скан, потом привязываем к результату.
    const exam = readForm('progress-exam', ['examined_on', 'number']);
    const evidence = await uploadEvidence({
      kind: 'exam_statement',
      number: exam.number as string,
      issued_on: exam.examined_on as string,
      file: file('progress-exam-file'),
      application_id: opened.application.id,
    });

    await api('POST', `/students/${opened.student.id}/exams`, {
      kind: value('progress-exam-kind'),
      examined_on: exam.examined_on,
      passed: value('progress-exam-passed') === 'true',
      evidence_id: evidence.id,
    });
    resetForm('progress-exam-form');
    await openStudent(opened.student.id);
    rows = await api<ProgressRow[]>('GET', '/reports/progress');
    drawStudents();
    return 'Результат экзамена добавлен.';
  });
}
