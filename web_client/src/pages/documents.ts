// Страница «Документы»: формирование документов по шаблонам, скачивание, подписание и погашение.
// Администратор работает со всеми документами, ученик видит и скачивает документы только своего договора.

import { api, download, query, uploadEvidence } from '../api';
import { action, badge, button, click, element, file, on, options, resetForm, show, submit, table, text, value } from '../dom';
import { DOCUMENT_KIND, DOCUMENT_STATUS, label, moscowToday, ruDate } from '../format';
import { me } from '../session';
import type { Account, Application, Contract, SchoolDocument, StudyGroup } from '../types';

const MESSAGE = 'docs-message';

let documents: SchoolDocument[] = []; // документы в таблице
let contracts: Contract[] = []; // нужны администратору, чтобы назвать договор в таблице
let applications: Application[] = [];
let groups: StudyGroup[] = [];
let opened: SchoolDocument | null = null; // документ в открытой карточке

function isAdmin(): boolean {
  return me()?.role === 'admin';
}

/** К какому договору или группе относится документ. */
function describe(doc: SchoolDocument): string {
  if (doc.group_id) return `Группа «${groups.find((group) => group.id === doc.group_id)?.name ?? ''}»`;

  const contract = contracts.find((item) => item.id === doc.contract_id);
  if (!contract) return '';
  const student = applications.find((app) => app.id === contract.application_id);
  return `Договор № ${contract.number}${student ? `, ${student.full_name}` : ''}`;
}

/** Скачивает документ в формате pdf или docx. */
function save(doc: SchoolDocument, format: string): Promise<void> {
  return download(`/documents/${doc.id}/file` + query({ format }), `${doc.kind}-${doc.id.slice(0, 8)}.${format}`);
}

/** В списке «Документ формируется для» — группы для журнала группы и договоры для остальных документов. */
function fillObjects(): void {
  if (value('docs-kind') === 'group_journal') {
    options('docs-object', groups, 'Выберите группу', (group) => group.id, (group) => group.name);
    return;
  }

  options('docs-object', contracts, 'Выберите договор', (contract) => contract.id, (contract) => {
    const student = applications.find((app) => app.id === contract.application_id);
    return `№ ${contract.number}${student ? ` — ${student.full_name}` : ''}`;
  });
}

/** Загружает документы с учётом фильтров и рисует таблицу. */
async function showDocuments(): Promise<string> {
  const admin = isAdmin();
  documents = await api<SchoolDocument[]>(
    'GET',
    '/documents' + query({ contract_id: admin ? value('docs-contract') : '', group_id: admin ? value('docs-group') : '' }),
  );

  table(
    'docs-table',
    [
      { title: '№', cell: (doc) => doc.number },
      { title: 'Вид', cell: (doc) => label(DOCUMENT_KIND, doc.kind) },
      { title: 'Дата', cell: (doc) => ruDate(doc.issued_on) },
      { title: 'Статус', cell: (doc) => badge(DOCUMENT_STATUS, doc.status) },
      { title: 'Договор или группа', cell: describe },
      {
        title: '',
        cell: (doc) => [
          action('PDF', MESSAGE, () => save(doc, 'pdf')),
          action('DOCX', MESSAGE, () => save(doc, 'docx')),
          // изменить документ может только администратор
          ...(admin ? [button('Открыть', () => openDocument(doc.id))] : []),
        ],
      },
    ],
    documents,
    'Документов нет',
  );
  return `Документов в списке: ${documents.length}`;
}

/** Открывает карточку документа с кнопками скачивания, подписания и погашения. */
async function openDocument(id: string): Promise<void> {
  const doc = documents.find((item) => item.id === id);
  if (!doc) return;
  opened = doc;

  show('docs-card', true);
  text('docs-title', `${label(DOCUMENT_KIND, doc.kind)} № ${doc.number}`);
  text(
    'docs-summary',
    `Сформирован ${ruDate(doc.issued_on)}. ${describe(doc)}. ` +
      `${doc.void_reason ? `Причина погашения: ${doc.void_reason}.` : ''}`,
  );

  const downloads = element('docs-downloads');
  downloads.replaceChildren(action('Скачать PDF', MESSAGE, () => save(doc, 'pdf')), action('Скачать DOCX', MESSAGE, () => save(doc, 'docx')));

  // Подписать можно только черновик, погасить — любой ещё не погашенный документ.
  show('docs-sign-form', doc.status === 'draft');

  // Скан подписывают не раньше формирования документа и не позже сегодняшнего дня.
  const signedOn = element<HTMLInputElement>('docs-sign-issued_on');
  signedOn.min = doc.issued_on;
  signedOn.max = moscowToday();
  signedOn.value = moscowToday();
  show('docs-void-form', doc.status !== 'void');
  element('docs-card').scrollIntoView({ block: 'start' });
}

/** Обновляет таблицу и карточку после изменения документа. */
async function refreshCard(): Promise<void> {
  await showDocuments();
  const fresh = documents.find((item) => item.id === opened?.id);
  if (fresh) await openDocument(fresh.id);
}

export async function loadDocuments(account: Account | null): Promise<void> {
  if (!account) return;

  const admin = isAdmin();
  text('docs-lead', admin ? 'Формирование документов по шаблонам из данных базы, подписание сканами и погашение.' : 'Документы вашего обучения: договор, приказ, справки.');
  show('docs-render-form', admin);
  show('docs-filter', admin);
  show('docs-card', false);

  if (admin) {
    [contracts, applications, groups] = await Promise.all([
      api<Contract[]>('GET', '/contracts' + query({ limit: '200' })),
      api<Application[]>('GET', '/applications' + query({ limit: '200' })),
      api<StudyGroup[]>('GET', '/groups'),
    ]);
    options('docs-contract', contracts, 'Все договоры', (contract) => contract.id, (contract) => `№ ${contract.number}`);
    options('docs-group', groups, 'Все группы', (group) => group.id, (group) => group.name);
    fillObjects();
  } else {
    // ученику сервер отдаёт только его группу
    groups = await api<StudyGroup[]>('GET', '/groups');
  }

  await showDocuments();
}

export function initDocuments(): void {
  on('docs-kind', 'change', fillObjects);
  click('docs-refresh', MESSAGE, showDocuments);

  submit('docs-render-form', MESSAGE, async () => {
    // Журнал группы формируется на группу, остальные документы — на договор.
    const kind = value('docs-kind');
    const id = value('docs-object');
    await api('POST', `/documents/${kind}/render`, kind === 'group_journal' ? { group_id: id } : { contract_id: id });
    await showDocuments();
    return 'Документ сформирован. Скачайте его, подпишите и загрузите скан.';
  });

  submit('docs-sign-form', MESSAGE, async () => {
    if (!opened) return null;

    // Скан подписанного документа должен относиться к тому же личному делу, что и сам документ.
    const contract = contracts.find((item) => item.id === opened?.contract_id);
    const evidence = await uploadEvidence({
      kind: opened.kind,
      number: value('docs-sign-number'),
      issued_on: value('docs-sign-issued_on'),
      file: file('docs-sign-file'),
      application_id: contract?.application_id ?? null,
    });

    await api('POST', `/documents/${opened.id}/sign`, { evidence_id: evidence.id });
    resetForm('docs-sign-form');
    await refreshCard();
    return 'Документ подписан.';
  });

  submit('docs-void-form', MESSAGE, async () => {
    if (!opened) return null;
    await api('POST', `/documents/${opened.id}/void`, { reason: value('docs-void-reason') });
    resetForm('docs-void-form');
    await refreshCard();
    return 'Документ погашен.';
  });
}
