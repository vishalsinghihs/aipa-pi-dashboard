const list = document.querySelector('#sessionList');
const search = document.querySelector('#searchInput');
const kitFilter = document.querySelector('#kitFilter');
const resultCount = document.querySelector('#resultCount');
const emptyState = document.querySelector('#emptyState');
const dialog = document.querySelector('#sessionDialog');
const totalSessionTag = document.querySelector('#totalSessionTag');
const totalSessionCount = document.querySelector('#totalSessionCount');

let sessions = [];

function openSession(session) {
  const sessionRoutes = {
    1: '/session/1',
    2: '/',
    3: '/session/2',
    4: '/session/3',
    6: '/session/6',
    7: '/session/7',
    8: '/session/8',
    9: '/session/9',
    10: '/session/10',
    13: '/session/13',
    14: '/session/14',
    15: '/session/15'
  };

  if (sessionRoutes[session.number]) {
    window.location.href = sessionRoutes[session.number];
    return;
  }

  document.querySelector('#detailNumber').textContent =
    `SESSION ${String(session.number).padStart(2, '0')}`;
  document.querySelector('#detailTitle').textContent = session.title;
  document.querySelector('#detailDescription').textContent = session.description;
  document.querySelector('#detailKit').textContent = session.kit;
  document.querySelector('#demoLink').href = `demo.html?session=${session.number}`;
  dialog.showModal();
}

function render() {
  const query = search.value.trim().toLowerCase();
  const kit = kitFilter.value;
  const visible = sessions.filter(session => {
    const searchable = `${session.title} ${session.description} ${session.kit}`.toLowerCase();
    const matchesText = searchable.includes(query);
    const products = session.kit.toLowerCase();
    const matchesKit = kit === 'all'
      || products === 'all kits'
      || (kit === 'multiple' ? products.includes('+') : products.includes(kit.toLowerCase()));
    return matchesText && matchesKit;
  });

  list.replaceChildren();
  visible.forEach(session => {
    const row = document.createElement('article');
    row.className = 'session-row';
    row.tabIndex = 0;
    row.setAttribute('role', 'button');
    row.setAttribute('aria-label', `Open session ${session.number}: ${session.title}`);

    const copy = document.createElement('div');
    copy.className = 'session-copy';
    const number = document.createElement('span');
    number.className = 'session-index';
    number.textContent = `SESSION ${String(session.number).padStart(2, '0')}`;
    const title = document.createElement('div');
    title.className = 'title';
    title.textContent = session.title;
    copy.append(number, title);

    const kitBadge = document.createElement('span');
    kitBadge.className = 'kit' + (session.kit.includes('+') ? ' both' : '');
    kitBadge.textContent = session.kit;
    const indicator = document.createElement('span');
    indicator.className = 'open-indicator';
    indicator.setAttribute('aria-hidden', 'true');
    indicator.textContent = '↗';

    row.append(copy, kitBadge, indicator);
    row.addEventListener('click', () => openSession(session));
    row.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openSession(session);
      }
    });
    list.append(row);
  });

  resultCount.textContent = visible.length === sessions.length
    ? `Showing all ${sessions.length} sessions`
    : `Showing ${visible.length} of ${sessions.length} sessions`;
  emptyState.hidden = visible.length > 0;
}

async function loadSessions() {
  try {
    const response = await fetch('sessions.json', { cache: 'no-store' });
    if (!response.ok) {
      throw new Error(`Session list request failed (${response.status})`);
    }

    const data = await response.json();
    if (!Array.isArray(data)) {
      throw new Error('Session list is not a JSON array');
    }

    sessions = data
      .map(session => ({ ...session, number: Number(session.number) }))
      .filter(session => Number.isInteger(session.number) && session.title && session.description && session.kit)
      .sort((left, right) => left.number - right.number);

    totalSessionTag.textContent = `${sessions.length} SESSIONS`;
    totalSessionCount.textContent = String(sessions.length);
    render();
  } catch (error) {
    resultCount.textContent = 'Session list could not be loaded';
    emptyState.hidden = false;
    emptyState.querySelector('strong').textContent = 'Session list unavailable';
    emptyState.querySelector('p').textContent = 'Refresh the dashboard to try again.';
    document.querySelector('#clearFilters').hidden = true;
    console.error(error);
  }
}

search.addEventListener('input', render);
kitFilter.addEventListener('change', render);
document.querySelector('#closeDialog').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => {
  if (event.target === dialog) dialog.close();
});
document.querySelector('#clearFilters').addEventListener('click', () => {
  search.value = '';
  kitFilter.value = 'all';
  render();
  search.focus();
});
document.addEventListener('keydown', event => {
  if (event.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) {
    event.preventDefault();
    search.focus();
  }
});
document.querySelector('#dashboardBack').addEventListener('click', () => {
  if (history.length > 1 && document.referrer.startsWith(location.origin)) {
    history.back();
  } else {
    location.href = '/';
  }
});

loadSessions();
