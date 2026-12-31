const checklistItems = [...document.querySelectorAll('[data-checklist]')];
const quizForm = document.querySelector('#safety-quiz');
const storageKey = 'aipa.session01.safety-record.v1';

function updateProgress() {
  const checked = checklistItems.filter(item => item.checked).length;
  const percent = checklistItems.length ? (checked / checklistItems.length) * 100 : 0;
  document.querySelector('#checked-count').textContent = String(checked);
  document.querySelector('#total-checks').textContent = String(checklistItems.length);
  document.querySelector('#progress-fill').style.width = `${percent}%`;
  document.querySelector('.progress-track').setAttribute('aria-valuemax', String(checklistItems.length));
  document.querySelector('.progress-track').setAttribute('aria-valuenow', String(checked));
}

function collectRecord() {
  return {
    checks: checklistItems.map(item => item.checked),
    date: document.querySelector('#activity-date').value,
    instructor: document.querySelector('#instructor-name').value.trim(),
    status: document.querySelector('#drill-status').value,
    notes: document.querySelector('#activity-notes').value.trim(),
    answers: Object.fromEntries(new FormData(quizForm).entries())
  };
}

function saveRecord() {
  try {
    localStorage.setItem(storageKey, JSON.stringify(collectRecord()));
    const status = document.querySelector('#save-status');
    status.textContent = 'Progress saved in this browser.';
    status.className = 'status-message success';
  } catch (error) {
    const status = document.querySelector('#save-status');
    status.textContent = `Could not save progress in this browser. ${error.message}`;
    status.className = 'status-message warning';
  }
}

function restoreRecord() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || 'null');
    if (!saved) return;

    checklistItems.forEach((item, index) => {
      item.checked = Boolean(saved.checks?.[index]);
    });
    document.querySelector('#activity-date').value = saved.date || '';
    document.querySelector('#instructor-name').value = saved.instructor || '';
    document.querySelector('#drill-status').value = saved.status || 'Not started';
    document.querySelector('#activity-notes').value = saved.notes || '';
    for (const [name, value] of Object.entries(saved.answers || {})) {
      const field = quizForm.elements.namedItem(name);
      if (field) field.value = value;
    }

    const status = document.querySelector('#save-status');
    status.textContent = 'Saved progress restored from this browser.';
    status.className = 'status-message success';
  } catch (error) {
    const status = document.querySelector('#save-status');
    status.textContent = `Saved progress could not be restored. ${error.message}`;
    status.className = 'status-message warning';
  }
}

function checkAnswers(event) {
  event.preventDefault();
  const answers = new FormData(quizForm);
  const expected = {
    'power-point': 'report',
    alarm: 'evacuate',
    equipment: 'identify',
    'camera-cable': 'report',
    linefx: 'stay-clear',
    'esp32-s3': 'trainer'
  };

  if (Object.keys(expected).some(name => !answers.get(name))) {
    document.querySelector('#quiz-result').textContent = `Answer all ${Object.keys(expected).length} questions first.`;
    document.querySelector('#quiz-result').className = 'warning';
    return;
  }

  const score = Object.entries(expected)
    .filter(([name, correct]) => answers.get(name) === correct)
    .length;
  const total = Object.keys(expected).length;
  const result = document.querySelector('#quiz-result');
  result.textContent = score === total
    ? `${score} out of ${total} correct. Review your answers with the instructor.`
    : `${score} out of ${total} correct. Review the safety notes and try again.`;
  result.className = score === total ? 'success' : 'warning';
}

function csvCell(value) {
  let text = String(value ?? '');
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

function downloadRecord() {
  const record = collectRecord();
  const labels = [
    'Nearest and alternate exits identified',
    'Assembly point and head-count contact identified',
    'Alarm location identified without activating it',
    'Fire-safety equipment location identified',
    'Walkways and escape routes checked for obstructions',
    'Approved kit power points identified',
    'Electrical warning signs reviewed',
    'Instructor or facility contact identified',
    'VisionFX camera and cable checked',
    'LineFX conveyor boundary and operator identified',
    'ESP32-S3 board and approved power/USB setup identified',
    'Camera and USB/serial leads routed safely'
  ];
  const rows = [
    ['AIPA Session 01 - Lab Safety and Fire Drill'],
    ['Activity date', record.date || 'Not entered'],
    ['Instructor or supervisor', record.instructor || 'Not entered'],
    ['Activity status', record.status],
    [],
    ['Walk-through item', 'Checked'],
    ...labels.map((label, index) => [label, record.checks[index] ? 'Yes' : 'No']),
    [],
    ['Knowledge check question', 'Answer'],
    ['Damaged power point', record.answers['power-point'] || 'Not answered'],
    ['Fire alarm during drill', record.answers.alarm || 'Not answered'],
    ['Fire equipment during walk-through', record.answers.equipment || 'Not answered'],
    ['VisionFX camera cable', record.answers['camera-cable'] || 'Not answered'],
    ['LineFX conveyor', record.answers.linefx || 'Not answered'],
    ['ESP32-S3 connection change', record.answers['esp32-s3'] || 'Not answered'],
    [],
    ['Observations or follow-up notes', record.notes || 'None entered']
  ];
  const csv = rows.map(row => row.map(csvCell).join(',')).join('\r\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `AIPA_Session01_Safety_Record_${record.date || 'undated'}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

document.querySelector('#activity-date').value = (() => {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 10);
})();

checklistItems.forEach(item => item.addEventListener('change', updateProgress));
quizForm.addEventListener('submit', checkAnswers);
document.querySelector('#save-record').addEventListener('click', saveRecord);
document.querySelector('#export-record').addEventListener('click', downloadRecord);
document.querySelector('#print-record').addEventListener('click', () => window.print());

restoreRecord();
updateProgress();
