/* KHAN TRADE - front end (core, dashboard, customers). Pages for payments/reports/admin are in app2.js */
'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const m = n => n == null || n === '' ? '' : (Math.abs(n * 100 % 100) < 0.5 || Math.abs(n * 100 % 100) > 99.5 ? Math.round(n).toLocaleString('en-US') : Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const rs = n => n == null || n === '' ? '' : 'Rs. ' + m(n);
const dmy = d => d ? d.slice(8, 10) + '/' + d.slice(5, 7) + '/' + d.slice(0, 4) : '';
const todayISO = () => ME && ME.today ? ME.today : new Date().toISOString().slice(0, 10);
const num = v => v === '' || v == null ? 0 : Number(v);
let ME = null, routes = {}, view = () => $('#view');

const PILL = { Paid: 'green', Completed: 'green', Pending: 'gray', Partial: 'amber', Overdue: 'red', Behind: 'red', 'On track': 'blue', Running: 'yellow', received: 'green', pending: 'amber' };
const pill = s => `<span class="pill p-${PILL[s] || 'gray'}">${esc(s)}</span>`;

async function api(path, { method = 'GET', body, form } = {}) {
  const opt = { method, headers: { 'X-Requested-With': 'KT' }, credentials: 'same-origin' };
  if (form) opt.body = form; else if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  const r = await fetch('/api' + path, opt);
  if (r.status === 401 && path !== '/login') { showLogin('Your session ended. Please log in again.'); throw new Error('auth'); }
  let j = {}; try { j = await r.json(); } catch (e) { }
  if (!r.ok) { const e = new Error(j.error || 'Something went wrong.'); e.status = r.status; e.data = j; throw e; }
  return j;
}
function toast(msg, bad) { const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (bad ? ' err' : ''); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add('hidden'), bad ? 6000 : 3000); }
const fail = e => { if (e.message !== 'auth') toast(e.message, true); };
function modal(html, wide) {
  const bg = document.createElement('div'); bg.className = 'modal-bg';
  bg.innerHTML = `<div class="modal ${wide ? 'wide' : ''}">${html}</div>`;
  bg.addEventListener('mousedown', e => { if (e.target === bg) bg.remove(); });
  $('#modalRoot').appendChild(bg); return bg;
}
const closeModals = () => $('#modalRoot').innerHTML = '';

/* ---------- charts (plain SVG, no external libraries) ---------- */
const COLORS = ['#111111', '#ffd400', '#8a8a82', '#c62828', '#1f8a4c', '#1d5fa8'];
function barChart(data, { fmt = m, color = '#ffd400', labelFmt = s => s } = {}) {
  if (!data.length || data.every(d => !d.value)) return '<div class="empty">No data yet</div>';
  const W = 640, H = 240, pl = 8, pb = 46, pt = 22, max = Math.max(...data.map(d => d.value)) || 1, bw = (W - pl * 2) / data.length;
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img">`;
  data.forEach((d, i) => {
    const h = (H - pb - pt) * d.value / max, x = pl + i * bw + bw * .15, y = H - pb - h;
    s += `<rect x="${x}" y="${y}" width="${bw * .7}" height="${Math.max(h, d.value ? 2 : 0)}" rx="4" fill="${color}" stroke="#111" stroke-width=".6"><title>${esc(d.label)}: ${fmt(d.value)}</title></rect>`;
    if (d.value) s += `<text x="${x + bw * .35}" y="${y - 5}" font-size="10" text-anchor="middle" fill="#333">${d.value >= 1000 ? Math.round(d.value / 1000) + 'k' : d.value}</text>`;
    s += `<text x="${x + bw * .35}" y="${H - pb + 14}" font-size="10" text-anchor="middle" fill="#555" transform="rotate(${data.length > 6 ? 28 : 0} ${x + bw * .35} ${H - pb + 14})">${esc(labelFmt(d.label)).slice(0, 12)}</text>`;
  });
  return s + `<line x1="0" x2="${W}" y1="${H - pb}" y2="${H - pb}" stroke="#bbb"/></svg>`;
}
function donut(data) {
  const tot = data.reduce((a, d) => a + d.value, 0);
  if (!tot) return '<div class="empty">No data yet</div>';
  let a0 = -Math.PI / 2, s = '<svg viewBox="0 0 200 200">';
  data.forEach((d, i) => {
    if (!d.value) return; const a1 = a0 + 2 * Math.PI * d.value / tot, big = a1 - a0 > Math.PI ? 1 : 0, R = 85, r = 52;
    const p = (a, rad) => [100 + rad * Math.cos(a), 100 + rad * Math.sin(a)];
    const [x0, y0] = p(a0, R), [x1, y1] = p(a1 - .0001, R), [x2, y2] = p(a1 - .0001, r), [x3, y3] = p(a0, r);
    s += d.value === tot ? `<circle cx="100" cy="100" r="68" fill="none" stroke="${COLORS[i % 6]}" stroke-width="33"/>` : `<path d="M${x0} ${y0}A${R} ${R} 0 ${big} 1 ${x1} ${y1}L${x2} ${y2}A${r} ${r} 0 ${big} 0 ${x3} ${y3}Z" fill="${COLORS[i % 6]}" stroke="#fff" stroke-width="1.5"><title>${esc(d.label)}: ${d.value}</title></path>`;
    a0 = a1;
  });
  s += `<text x="100" y="106" text-anchor="middle" font-size="22" font-weight="700">${tot}</text></svg><div class="legend">` + data.map((d, i) => `<span><i style="background:${COLORS[i % 6]}"></i>${esc(d.label)} (${d.value})</span>`).join('') + '</div>';
  return s;
}

/* ---------- login / shell ---------- */
const NAV = [['dashboard', 'Dashboard', '▦'], ['register-customer', 'Register Customer', '＋'], ['customers', 'Customer Register', '☰'], ['collect', 'Payment Collection', '₨'],
['installments', 'Installment Management', '▤'], ['overdue', 'Overdue Customers', '!'], ['reminders', 'Reminders (WhatsApp / SMS)', '✉'], ['agreements', 'Agreements', '✎'], ['reports', 'Reports', '▥'], ['users', 'User Management', '☺', 'admin'], ['settings', 'Backup and Settings', '⚙', 'admin']];
function showLogin(msg) {
  ME = null; $('#shell').classList.add('hidden'); $('#login').classList.remove('hidden'); closeModals();
  const a = $('#loginMsg'); a.textContent = msg || ''; a.classList.toggle('hidden', !msg);
}
function enterApp(me) {
  ME = me; $('#login').classList.add('hidden'); $('#shell').classList.remove('hidden');
  $('#who').textContent = `${me.full_name || me.username} (${me.role})`;
  $('#nav').innerHTML = NAV.filter(n => !n[3] || n[3] === me.role).map(n => `<a href="#/${n[0]}" data-r="${n[0]}"><i>${n[2]}</i>${n[1]}</a>`).join('');
  const d = new Date(me.today + 'T00:00:00'); $('#today').textContent = d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  if (me.must_change) forcePassword(); route();
}
function forcePassword() {
  const bg = modal(`<h2>Set a new password</h2><p class="muted">For security, choose your own password before continuing.</p><form id="pwf"><label>Current password<input type="password" name="old" required></label><br><label>New password (8+ characters, letters and numbers)<input type="password" name="new" required minlength="8"></label><button class="btn primary block">Save password</button></form>`);
  $('#pwf').onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target); try { await api('/me/password', { method: 'POST', body: { old: f.get('old'), new: f.get('new') } }); ME.must_change = false; bg.remove(); toast('Password changed.'); } catch (x) { fail(x); } };
}
$('#loginForm').onsubmit = async e => {
  e.preventDefault(); const f = new FormData(e.target);
  try { enterApp(await api('/login', { method: 'POST', body: { username: f.get('username'), password: f.get('password') } })); e.target.reset(); } catch (x) { showLogin(x.message); }
};
$('#logout').onclick = async () => { await fetch('/api/logout', { method: 'POST', headers: { 'X-Requested-With': 'KT' } }); showLogin('You have been logged out.'); };
$('#burger').onclick = () => $('#side').classList.toggle('open');

/* ---------- router ---------- */
function route() {
  if (!ME) return;
  const h = location.hash.replace(/^#\/?/, '') || 'dashboard', [path, qs] = h.split('?'), parts = path.split('/'), name = parts[0], q = Object.fromEntries(new URLSearchParams(qs || ''));
  $$('#nav a').forEach(a => a.classList.toggle('on', a.dataset.r === name || (name === 'customer' && a.dataset.r === 'customers') || (name === 'agreement' && a.dataset.r === 'agreements')));
  $('#side').classList.remove('open'); closeModals();
  const fn = routes[name]; if (!fn) { view().innerHTML = '<div class="card">Page not found.</div>'; return; }
  window.scrollTo(0, 0);
  Promise.resolve(fn(parts[1], q, parts[2])).catch(e => { if (e.message !== 'auth') view().innerHTML = `<div class="alert">${esc(e.message)}</div>`; });
}
window.addEventListener('hashchange', route);
const title = t => $('#pageTitle').textContent = t;
const go = h => { location.hash = h; };

/* ---------- dashboard ---------- */
routes.dashboard = async () => {
  title('Dashboard'); view().innerHTML = '<div class="empty">Loading…</div>';
  const d = await api('/dashboard'), s = d.stats, st = s.month_status.startsWith('ALL') ? 'green' : s.month_status.startsWith('PENDING') ? 'yellow' : 'red';
  const card = (l, v, dark) => `<div class="stat ${dark ? 'dark' : ''}"><small>${l}</small><b>${v}</b></div>`;
  view().innerHTML = `
  <div class="banner ${st}"><div><small>This month</small><br><big>${esc(s.month_status)}</big></div><div>Still to receive this month: <big>${rs(s.still_to_receive)}</big></div><div>${d.overdue_count ? `<a href="#/overdue" style="color:inherit;text-decoration:underline">${d.overdue_count} customer(s) overdue</a>` : 'No overdue customers'}</div></div>
  <div class="grid g5" style="margin-bottom:18px">
   ${card('Total Customers', s.total_customers, 1)}${card('Total Financed Amount', rs(s.total_financed))}${card('Total Received Amount', rs(s.total_received))}${card('Total Remaining Balance', rs(s.total_remaining))}${card('Total Investment', rs(s.total_investment))}
   ${card('Monthly Revenue', rs(s.monthly_revenue))}${card('Money Currently in the Market', rs(s.money_in_market))}${card('Expected Collection This Month', rs(s.expected_this_month), 1)}${card('Amount Due This Month', rs(s.due_this_month), 1)}${card('Amount Still to Receive This Month', rs(s.still_to_receive), 1)}
  </div>
  <div class="grid g2">
   <div class="card chart"><h2>Monthly collections (last 12 months)</h2>${barChart(d.charts.collections, { labelFmt: l => l.slice(2) })}</div>
   <div class="card chart"><h2>Monthly revenue trend - expected collection (next 12 months)</h2>${barChart(d.charts.expected, { color: '#111', labelFmt: l => l.slice(2) })}</div>
   <div class="card chart"><h2>Total outstanding amounts (top 10 customers)</h2>${barChart(d.charts.outstanding, { color: '#c62828' })}</div>
   <div class="card chart"><h2>Customer payment performance</h2>${donut(d.charts.performance)}</div>
   <div class="card chart"><h2>Completed vs running installment plans</h2>${donut(d.charts.plans)}</div>
   <div class="card"><h2>Received this month</h2><p style="font-size:26px;margin:6px 0"><b>${rs(s.received_this_month)}</b></p><p class="muted">Due this month ${rs(s.due_this_month)} · grace day ${s.grace_day} (yellow until that day, red after it - same as your Excel Register).</p></div>
  </div>`;
};

/* ---------- customer register (list) ---------- */
const COLS = [['sr_no', 'Sr.'], ['name', 'Customer'], ['cnic', 'CNIC'], ['phone', 'Phone'], ['address', 'Address', 'x'], ['occupation', 'Occupation', 'x'], ['employer', 'Employer / Business', 'x'], ['income', 'Monthly Income', 'x', 1],
['item', 'Item'], ['cash_price', 'Cash Price', 'x', 1], ['total_price', 'Total Price', 0, 1], ['extra_over_cash', 'Extra Over Cash', 'x', 1], ['advance', 'Advance', 0, 1], ['balance', 'Balance', 0, 1], ['monthly', 'Monthly Inst.', 0, 1], ['first_due', 'First Due', 0, 0, 1],
['g1_name', 'Guarantor 1', 'x'], ['g2_name', 'Guarantor 2', 'x'], ['cheque_text', 'Cheque (Bank / No.)', 'x'], ['cheque_received', 'Cheque Rcvd', 'x'], ['total_paid', 'Total Paid', 0, 1], ['remaining', 'Remaining', 0, 1], ['status', 'Status'], ['months', 'Plan (mo.)']];
let LST = { q: '', status: '', from: '', to: '', sort: 'sr_no', dir: 'asc', page: 1, more: false, monthly: false };
routes.customers = async () => {
  title('Customer Register');
  view().innerHTML = `<div class="card"><div class="bar noprint">
   <label class="grow">Search name, CNIC or phone<input id="lq" value="${esc(LST.q)}" placeholder="Type to search…"></label>
   <label>Status<select id="ls"><option value="">All</option>${['Running', 'On track', 'Behind', 'Completed'].map(x => `<option ${LST.status === x ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
   <label>Registered from<input type="date" id="lf" value="${LST.from}"></label><label>to<input type="date" id="lt" value="${LST.to}"></label>
   <label><input type="checkbox" id="lm" ${LST.more ? 'checked' : ''}>All Excel columns</label><label><input type="checkbox" id="lmo" ${LST.monthly ? 'checked' : ''}>Monthly payments</label>
   <a class="btn" href="/api/reports/outstanding?format=xlsx">Export Excel</a><button class="btn" onclick="print()">Print</button></div><div id="lres"></div></div>`;
  const load = async () => {
    const p = new URLSearchParams({ q: LST.q, status: LST.status, from: LST.from, to: LST.to, sort: LST.sort, dir: LST.dir, page: LST.page, per: 50 });
    const r = await api('/customers?' + p), cols = COLS.filter(c => LST.more || c[2] !== 'x');
    const maxm = Math.max(0, ...r.rows.map(x => x.months));
    $('#lres').innerHTML = r.rows.length ? `<div class="tw"><table><thead><tr>${cols.map(c => `<th class="sortable ${c[3] ? 'num' : ''}" data-s="${c[0]}">${c[1]}${LST.sort === c[0] ? (LST.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`).join('')}${LST.monthly ? Array.from({ length: maxm }, (_, i) => `<th class="num">M${i + 1}</th>`).join('') : ''}</tr></thead><tbody>${r.rows.map(x => `<tr class="click" data-id="${x.id}">${cols.map(c => `<td class="${c[3] ? 'num' : ''}">${c[0] === 'status' ? pill(x.status) : c[0] === 'first_due' ? dmy(x.first_due) : c[3] ? m(x[c[0]]) : esc(x[c[0]])}</td>`).join('')}${LST.monthly ? Array.from({ length: maxm }, (_, i) => `<td class="num">${m(x.monthly_paid[i])}</td>`).join('') : ''}</tr>`).join('')}</tbody></table></div>
     <div class="pager noprint"><span class="muted">${r.total} customer(s)</span><button class="btn sm" ${LST.page <= 1 ? 'disabled' : ''} id="pp">‹ Prev</button><span>Page ${LST.page}</span><button class="btn sm" id="pn" ${LST.page * 50 >= r.total ? 'disabled' : ''}>Next ›</button></div>` : '<div class="empty">No customers found.</div>';
    $$('#lres th.sortable').forEach(th => th.onclick = () => { LST.dir = LST.sort === th.dataset.s && LST.dir === 'asc' ? 'desc' : 'asc'; LST.sort = th.dataset.s; load(); });
    $$('#lres tr.click').forEach(tr => tr.onclick = () => go('/customer/' + tr.dataset.id));
    if ($('#pp')) { $('#pp').onclick = () => { LST.page--; load(); }; $('#pn').onclick = () => { LST.page++; load(); }; }
  };
  let tm; $('#lq').oninput = e => { clearTimeout(tm); tm = setTimeout(() => { LST.q = e.target.value; LST.page = 1; load().catch(fail); }, 250); };
  [['ls', 'status'], ['lf', 'from'], ['lt', 'to']].forEach(([id, k]) => $('#' + id).onchange = e => { LST[k] = e.target.value; LST.page = 1; load().catch(fail); });
  $('#lm').onchange = e => { LST.more = e.target.checked; load(); }; $('#lmo').onchange = e => { LST.monthly = e.target.checked; load(); };
  await load();
};

/* ---------- customer form (register / edit) ---------- */
const F = (label, key, o = {}) => `<label class="${o.wide ? 'wide' : ''}">${label}${o.req ? ' *' : ''}${o.type === 'select' ? `<select data-k="${key}">${o.opts.map(x => `<option value="${x[0]}">${x[1]}</option>`).join('')}</select>` : o.type === 'area' ? `<textarea rows="2" data-k="${key}"></textarea>` : `<input data-k="${key}" type="${o.type || 'text'}" ${o.req ? 'required' : ''} ${o.step ? `step="${o.step}"` : ''} ${o.min != null ? `min="${o.min}"` : ''} ${o.max ? `max="${o.max}"` : ''} ${o.ro ? 'readonly' : ''}>`}</label>`;
const YN = [['', '—'], ['Yes', 'Yes'], ['No', 'No']];
function guarantorBlock(i) {
  const k = `guarantors.${i}.`;
  return `<div class="sec">GUARANTOR ${i + 1}</div><div class="fg">${F('Full Name', k + 'name')}${F('Father Name', k + 'father_name')}${F('CNIC Number', k + 'cnic')}${F('Phone Number', k + 'phone', { type: 'tel' })}${F('Address', k + 'address', { wide: 1 })}${F('Relation with Customer', k + 'relation')}${F('Occupation / Workplace', k + 'occupation')}</div>`;
}
function chequeRow(c = {}) {
  return `<tr class="chq"><td><select class="c-from">${['Customer', 'Guarantor 1', 'Guarantor 2'].map(x => `<option ${c.taken_from === x ? 'selected' : ''}>${x}</option>`).join('')}</select></td><td><input class="c-bank" value="${esc(c.bank)}"></td><td><input class="c-no" value="${esc(c.cheque_no)}"></td><td><input class="c-amt" type="number" step="0.01" min="0" value="${c.amount ?? ''}"></td><td><input class="c-date" type="date" value="${c.cheque_date || ''}"></td><td><select class="c-rcv"><option ${c.received === 'Yes' ? 'selected' : ''}>Yes</option><option ${c.received !== 'Yes' ? 'selected' : ''}>No</option></select></td><td><input class="c-rem" value="${esc(c.remarks)}"></td><td><button type="button" class="btn sm danger c-del">✕</button></td></tr>`;
}
const setPath = (o, path, v) => { const ks = path.split('.'); ks.slice(0, -1).forEach((k, i) => { if (o[k] == null) o[k] = /^\d+$/.test(ks[i + 1]) ? [] : {}; o = o[k]; }); o[ks.at(-1)] = v; };
const getPath = (o, path) => path.split('.').reduce((a, k) => a == null ? a : a[k], o);

routes['register-customer'] = async (mode, q, id) => {
  const editing = mode === 'edit'; let cu = null;
  if (editing) cu = await api('/customers/' + id);
  title(editing ? `Edit Customer - ${cu.name}` : 'Register Customer');
  view().innerHTML = `<form id="cf" class="card" autocomplete="off"><div class="sec" style="margin-top:0">CUSTOMER DETAILS</div><div class="fg">${F('Customer Name', 'name', { req: 1 })}${F('Father / Husband Name', 'father_name')}${F('CNIC Number', 'cnic')}${F('Phone Number', 'phone', { type: 'tel' })}${F('Address', 'address', { wide: 1 })}</div>
  <div class="sec">CUSTOMER EMPLOYMENT &amp; INCOME DETAILS</div><div class="fg">${F('Occupation / Designation', 'employment.occupation')}${F('Employer / Business Name', 'employment.employer')}${F('Employer / Business Address', 'employment.employer_address', { wide: 1 })}${F('Work / Business Phone', 'employment.work_phone', { type: 'tel' })}${F('Years in Job / Business', 'employment.years')}${F('Monthly Salary / Business Income (Rs.)', 'employment.salary', { type: 'number', step: '0.01', min: 0 })}${F('Other Monthly Income (Rs.)', 'employment.other_income', { type: 'number', step: '0.01', min: 0 })}
   <label>Total Monthly Income (Rs.)<input id="totinc" readonly></label>${F('Income Proof Seen?', 'employment.income_proof_seen', { type: 'select', opts: YN })}${F('Proof Type (salary slip, bank statement, etc.)', 'employment.proof_type')}</div>
  <div class="sec">ITEM &amp; PRICE DETAILS</div><div class="fg">${F('Item Purchased', 'sale.item', { req: 1, wide: 1 })}${F('Date of Sale', 'sale.sale_date', { type: 'date' })}${F('Cash Price (Rs.) - price if paid in cash', 'sale.cash_price', { type: 'number', step: '0.01', min: 0 })}${F('Total Price on Installment (Rs.)', 'sale.total_price', { type: 'number', step: '0.01', min: 0, req: 1 })}${F('Advance Paid (Rs.)', 'sale.advance', { type: 'number', step: '0.01', min: 0 })}${F('Plan Duration (months, 1 to 12)', 'plan.months', { type: 'number', min: 1, max: 12, req: 1 })}${F('First Installment Due Date', 'plan.first_due', { type: 'date', req: 1 })}</div>
  <div class="calc" style="margin-top:12px"><div><small>Extra charged over cash price</small><b id="c-extra">-</b></div><div><small>Balance to pay in installments</small><b id="c-bal">-</b></div><div><small>Monthly installment</small><b id="c-mon">-</b></div><div><small>Installment as % of income</small><b id="c-pct">-</b></div></div>
  <p class="muted">Balance = Total price − Advance. Monthly installment = Balance ÷ Plan months (calculated by the server when saved; the last installment absorbs any paisa rounding).</p>
  ${guarantorBlock(0)}${guarantorBlock(1)}
  <div class="sec">SECURITY CHEQUE DETAILS</div><div class="tw"><table><thead><tr><th>Taken From</th><th>Bank Name</th><th>Cheque No.</th><th>Amount</th><th>Cheque Date</th><th>Received?</th><th>Remarks</th><th></th></tr></thead><tbody id="chqs"></tbody></table></div><button type="button" class="btn sm" id="addChq" style="margin-top:8px">＋ Add cheque</button>
  <div class="sec">DOCUMENT VERIFICATION</div><div class="fg">${['cust_cnic:Customer CNIC Copy', 'g1_cnic:Guarantor 1 CNIC Copy', 'g2_cnic:Guarantor 2 CNIC Copy', 'signed_agreement:Signed Agreement / Stamp Paper', 'cust_photo:Customer Photo', 'guarantors_signed:Guarantors Signed'].map(x => { const [k, l] = x.split(':'); return F(l, 'documents.' + k, { type: 'select', opts: [['pending', 'Pending'], ['received', 'Received']] }); }).join('')}</div>
  <p class="muted">You can upload scanned documents from the customer profile after saving.</p>
  <div id="cferr" class="alert hidden"></div><div class="bar" style="margin-top:16px"><button class="btn primary" id="cfsave">${editing ? 'Save changes' : 'Save customer'}</button><button type="button" class="btn" onclick="history.back()">Cancel</button></div></form>`;
  const form = $('#cf');
  const calc = () => {
    const g = k => num($(`[data-k="${k}"]`).value), inc = g('employment.salary') + g('employment.other_income'), tot = g('sale.total_price'), adv = g('sale.advance'), cash = g('sale.cash_price'), mo = Math.round(g('plan.months'));
    $('#totinc').value = inc ? m(inc) : ''; const bal = tot - adv, mon = bal > 0 && mo > 0 ? bal / mo : 0;
    $('#c-extra').textContent = cash && tot ? rs(tot - cash) : '-'; $('#c-bal').textContent = tot ? rs(bal) : '-'; $('#c-mon').textContent = mon ? rs(Math.round(mon * 100) / 100) : '-'; $('#c-pct').textContent = inc && mon ? (mon / inc * 100).toFixed(1) + '%' : '-';
  };
  form.addEventListener('input', calc);
  const addChq = c => { $('#chqs').insertAdjacentHTML('beforeend', chequeRow(c)); };
  $('#addChq').onclick = () => addChq({}); form.addEventListener('click', e => { if (e.target.classList.contains('c-del')) e.target.closest('tr').remove(); });
  if (cu) { $$('[data-k]', form).forEach(el => { const v = getPath(cu, el.dataset.k); if (v != null) el.value = v; }); (cu.cheques.length ? cu.cheques : [{}]).forEach(addChq); cu.documents.forEach(d => { const el = $(`[data-k="documents.${d.key}"]`); if (el) el.value = d.status; }); }
  else { $('[data-k="sale.sale_date"]').value = todayISO(); $('[data-k="plan.months"]').value = 12; addChq({}); }
  calc();
  form.onsubmit = async e => {
    e.preventDefault(); const body = {}; $$('[data-k]', form).forEach(el => setPath(body, el.dataset.k, el.value));
    body.cheques = $$('.chq', form).map(r => ({ taken_from: $('.c-from', r).value, bank: $('.c-bank', r).value, cheque_no: $('.c-no', r).value, amount: $('.c-amt', r).value, cheque_date: $('.c-date', r).value, received: $('.c-rcv', r).value, remarks: $('.c-rem', r).value }));
    const btn = $('#cfsave'); btn.disabled = true; $('#cferr').classList.add('hidden');
    const send = async extra => api(editing ? '/customers/' + id : '/customers', { method: editing ? 'PUT' : 'POST', body: { ...body, ...extra } });
    try {
      let r; try { r = await send({}); } catch (x) { if (x.status === 409 && x.data.duplicate && confirm(x.message + '\n\nSave anyway as a separate customer?')) r = await send({ confirm_duplicate: true }); else throw x; }
      toast(editing ? 'Customer updated.' : 'Customer saved.'); go('/customer/' + (editing ? id : r.id));
    } catch (x) { if (x.message !== 'auth') { const a = $('#cferr'); a.textContent = x.message; a.classList.remove('hidden'); a.scrollIntoView({ block: 'center' }); } btn.disabled = false; }
  };
};
