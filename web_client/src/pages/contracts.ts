// Страница «Договоры и зачисление»: договор по заявке, подписание, оплаты и зачисление ученика.
// Доступна только администратору.
//
// Юридически значимые записи (договор, оплата, соглашение) получают силу только после загрузки
// скана подписанного бумажного документа. Скан загружается первым запросом, а второй запрос
// привязывает его к записи — поэтому почти в каждой форме два обращения к серверу.

import { api, query, uploadEvidence } from '../api';
import { badge, button, checked, element, file, on, options, readForm, resetForm, secret, show, showFields, submit, table, text, value } from '../dom';
import { CONTRACT_STATUS, ageOn, label, money, moneyInput, moscowToday, parseDay, ruDate } from '../format';
import type { Application, Contract, Payment, Student, StudyGroup, Tariff } from '../types';

const MESSAGE = 'contracts-message';

let contracts: Contract[] = [];
let applications: Application[] = [];
let groups: StudyGroup[] = [];
let tariffs: Tariff[] = [];
let students: Student[] = [];
let opened: Contract | null = null; // договор, открытый в карточке

function applicationOf(contract: Contract): Application | undefined {
  return applications.find((app) => app.id === contract.application_id);
}

function groupOf(contract: Contract): StudyGroup | undefined {
  return groups.find((group) => group.id === contract.group_id);
}

// ---- Новый договор ----

/** В форме нового договора оставляет только группы и тарифы категории выбранной заявки. */
function fillNewChoices(): void {
  const category = applications.find((app) => app.id === value('contracts-new-application_id'))?.category ?? '';

  options(
    'contracts-new-group_id',
    groups.filter((group) => group.category === category),
    'Выберите группу',
    (group) => group.id,
    (group) => `${group.name}, ${ruDate(group.starts_on)} — ${ruDate(group.ends_on)}`,
  );
  options(
    'contracts-new-tariff_id',
    tariffs.filter((tariff) => tariff.category === category && tariff.active),
    'Выберите тариф',
    (tariff) => tariff.id,
    (tariff) => `${tariff.name} — ${money(tariff.amount)}`,
  );
}

/** Загружает все данные страницы и рисует таблицу договоров. */
async function refresh(): Promise<void> {
  [contracts, applications, groups, tariffs, students] = await Promise.all([
    api<Contract[]>('GET', '/contracts' + query({ limit: '200' })),
    api<Application[]>('GET', '/applications' + query({ limit: '200' })),
    api<StudyGroup[]>('GET', '/groups'),
    api<Tariff[]>('GET', '/tariffs'),
    api<Student[]>('GET', '/students' + query({ limit: '200' })),
  ]);

  // Договор можно оформить только по заявке, допущенной к договору, и только один.
  const hasContract = new Set(contracts.map((contract) => contract.application_id));
  options(
    'contracts-new-application_id',
    applications.filter((app) => app.status === 'contract' && !hasContract.has(app.id)),
    'Выберите заявку',
    (app) => app.id,
    (app) => `№ ${app.number} — ${app.full_name}`,
  );
  fillNewChoices();

  table(
    'contracts-table',
    [
      { title: '№', cell: (contract) => contract.number },
      { title: 'Заявка', cell: (contract) => applicationOf(contract)?.number ?? '' },
      { title: 'Ученик', cell: (contract) => applicationOf(contract)?.full_name ?? '' },
      { title: 'Группа', cell: (contract) => groupOf(contract)?.name ?? '' },
      { title: 'Сумма', cell: (contract) => money(contract.amount) },
      { title: 'Статус', cell: (contract) => badge(CONTRACT_STATUS, contract.status) },
      { title: '', cell: (contract) => button('Открыть', () => openContract(contract.id)) },
    ],
    contracts,
    'Договоров нет',
  );
}

/** Открывает карточку договора: показывает оплаты и те формы, которые нужны в его статусе. */
async function openContract(id: string): Promise<void> {
  const contract = await api<Contract>('GET', `/contracts/${id}`);
  const application = applicationOf(contract);
  const group = groupOf(contract);
  const active = contract.status === 'signed';
  opened = contract;

  show('contracts-card', true);
  text('contracts-number', contract.number);
  text(
    'contracts-summary',
    `${application?.full_name ?? ''}, заявка № ${application?.number ?? ''}, группа «${group?.name ?? ''}». ` +
      `Статус: ${label(CONTRACT_STATUS, contract.status)}${contract.signed_on ? `, подписан ${ruDate(contract.signed_on)}` : ''}.`,
  );

  const payments = await api<Payment[]>('GET', `/contracts/${id}/payments`);
  const paid = payments.reduce((sum, payment) => sum + Number(payment.amount), 0);
  table(
    'contracts-payments',
    [
      { title: 'Дата', cell: (payment) => ruDate(payment.paid_on) },
      { title: 'Сумма', cell: (payment) => money(payment.amount) },
      { title: 'Назначение', cell: (payment) => payment.reference },
    ],
    payments,
    'Оплат ещё нет',
  );
  text('contracts-paid', `Оплачено ${money(paid.toFixed(2))} из ${money(contract.amount)}`);

  // Черновик можно только подписать, подписанный договор — оплачивать и исполнять.
  show('contracts-sign-form', contract.status === 'draft');
  show('contracts-payment-form', active);
  show('contracts-enroll-form', active && !students.some((student) => student.contract_id === contract.id));
  show('contracts-supplement-form', active);
  show('contracts-terminate-form', active);

  // Даты документов не могут быть в будущем, а оплата — раньше подписания договора.
  const today = moscowToday();
  element<HTMLInputElement>('contracts-sign-signed_on').max = today;
  element<HTMLInputElement>('contracts-supplement-signed_on').max = today;
  element<HTMLInputElement>('contracts-terminate-issued_on').max = today;

  const paidOn = element<HTMLInputElement>('contracts-payment-paid_on');
  paidOn.min = contract.signed_on ?? today;
  paidOn.max = today;

  checkGuardian();
  element('contracts-card').scrollIntoView({ block: 'start' });
}

/** Подсказка о возрасте ученика: если ему меньше 18 лет, к договору нужно согласие представителя. */
function checkGuardian(): void {
  const birth = parseDay((opened && applicationOf(opened)?.birth_date) || '');
  const date = parseDay(value('contracts-sign-signed_on'));

  if (!birth || !date) {
    text('contracts-sign-hint', '');
    return;
  }

  const age = ageOn(birth, date);
  text('contracts-sign-hint', age < 18 ? `Ученику на дату подписания ${age} лет — согласие обязательно` : `Ученику на дату подписания ${age} лет — согласие не требуется`);
}

export async function loadContracts(): Promise<void> {
  show('contracts-card', false);
  await refresh();
}

export function initContracts(): void {
  on('contracts-new-application_id', 'change', fillNewChoices);

  submit('contracts-new-form', MESSAGE, async () => {
    await api('POST', '/contracts', readForm('contracts-new', ['application_id', 'group_id', 'tariff_id']));
    resetForm('contracts-new-form');
    fillNewChoices();
    await refresh();
    return 'Договор оформлен. Загрузите скан подписанного договора.';
  });

  // ---- Подписание ----

  on('contracts-sign-guardian', 'change', () => showFields('contracts-sign-guardian-box', checked('contracts-sign-guardian')));
  on('contracts-sign-signed_on', 'change', checkGuardian);

  submit('contracts-sign-form', MESSAGE, async () => {
    if (!opened) return null;

    const signedOn = value('contracts-sign-signed_on');
    // Скан подписанного договора сначала загружается, а затем привязывается к договору.
    const evidence = await uploadEvidence({
      kind: 'contract',
      number: opened.number,
      issued_on: signedOn,
      file: file('contracts-sign-file'),
      application_id: opened.application_id,
    });

    let consent: string | null = null;

    if (checked('contracts-sign-guardian')) {
      consent = (
        await uploadEvidence({
          kind: 'guardian_consent',
          number: value('contracts-sign-guardian-number'),
          issued_on: signedOn,
          file: file('contracts-sign-guardian-file'),
          application_id: opened.application_id,
        })
      ).id;
    }

    await api('POST', `/contracts/${opened.id}/sign`, {
      evidence_id: evidence.id,
      signed_on: signedOn,
      guardian_evidence_id: consent,
    });
    resetForm('contracts-sign-form');
    showFields('contracts-sign-guardian-box', false);
    await refresh();
    await openContract(opened.id);
    return 'Договор подписан.';
  });

  // ---- Оплата ----

  submit('contracts-payment-form', MESSAGE, async () => {
    if (!opened) return null;

    const payment = readForm('contracts-payment', ['amount', 'paid_on', 'reference']);
    const evidence = await uploadEvidence({
      kind: 'payment',
      number: payment.reference as string,
      issued_on: payment.paid_on as string,
      file: file('contracts-payment-file'),
      application_id: opened.application_id,
    });

    await api('POST', `/contracts/${opened.id}/payments`, {
      amount: moneyInput(payment.amount as number),
      paid_on: payment.paid_on,
      reference: payment.reference,
      evidence_id: evidence.id,
    });
    resetForm('contracts-payment-form');
    await refresh();
    await openContract(opened.id);
    return 'Оплата внесена.';
  });

  // ---- Зачисление ----

  submit('contracts-enroll-form', MESSAGE, async () => {
    if (!opened) return null;

    const login = value('contracts-enroll-login');
    const password = secret('contracts-enroll-temporary_password');
    await api('POST', `/contracts/${opened.id}/enroll`, { login, temporary_password: password });
    resetForm('contracts-enroll-form');
    await refresh();
    await openContract(opened.id);
    return `Ученик зачислен в группу. Логин: ${login}, временный пароль: ${password}. Сообщите их ученику.`;
  });

  // ---- Дополнительное соглашение ----

  submit('contracts-supplement-form', MESSAGE, async () => {
    if (!opened) return null;

    const supplement = readForm('contracts-supplement', ['signed_on', 'number', 'extra_attempts']);
    const evidence = await uploadEvidence({
      kind: 'supplement',
      number: supplement.number as string,
      issued_on: supplement.signed_on as string,
      file: file('contracts-supplement-file'),
      application_id: opened.application_id,
    });

    await api('POST', `/contracts/${opened.id}/supplements`, {
      evidence_id: evidence.id,
      signed_on: supplement.signed_on,
      extra_attempts: supplement.extra_attempts,
    });
    resetForm('contracts-supplement-form');
    return 'Дополнительное соглашение добавлено.';
  });

  // ---- Расторжение ----

  submit('contracts-terminate-form', MESSAGE, async () => {
    if (!opened) return null;
    if (!confirm('Расторгнуть договор? Ученик будет отчислен.')) return null;

    const termination = readForm('contracts-terminate', ['issued_on', 'number', 'reason', 'refund_reference'], ['refund_reference']);
    const evidence = await uploadEvidence({
      kind: 'termination',
      number: termination.number as string,
      issued_on: termination.issued_on as string,
      file: file('contracts-terminate-file'),
      application_id: opened.application_id,
    });

    await api('POST', `/contracts/${opened.id}/terminate`, {
      evidence_id: evidence.id,
      reason: termination.reason,
      refund_reference: termination.refund_reference,
    });
    resetForm('contracts-terminate-form');
    await refresh();
    await openContract(opened.id);
    return 'Договор расторгнут.';
  });
}
