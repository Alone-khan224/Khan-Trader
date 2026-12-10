/* KHAN TRADE - front end part 2: profile, payments, installments, overdue, agreements, reports, users, settings */
'use strict';

/* ---------- receipt ---------- */
async function showReceipt(pid) {
  const r = await api('/payments/' + pid);
  const bg = modal(`<div id="rc"><h2 style="letter-spacing:2px">${esc(r.business)}</h2><p class="muted" style="margin:0">${esc(r.address || '')}</p><hr><h3>PAYMENT RECEIPT ${r.voided ? '<span class="pill p-red">CANCELLED</span>' : ''}</h3>
  <dl class="kv"><dt>Receipt No.</dt><dd><b>${esc(r.receipt_no)}</b></dd><dt>Date</dt><dd>${dmy(r.paid_date)}</dd><dt>Customer</dt><dd>${esc(r.customer)} (Sr. ${r.sr_no})</dd><dt>CNIC</dt><dd>${esc(r.cnic || '-')}</dd><dt>Item</dt><dd>${esc(r.item || '-')}</dd><dt>Installment</dt><dd>${r.installment_no} of ${r.months}</dd>
  <dt>Amount received</dt><dd style="font-size:20px"><b>${rs(r.amount)}</b></dd><dt>Balance remaining</dt><dd>${rs(r.remaining_after)}</dd><dt>Remarks</dt><dd>${esc(r.remarks || '-')}</dd><dt>Received by</dt><dd>${esc(r.received_by || '')}</dd></dl></div>
  <div class="bar noprint" style="margin-top:14px"><button class="btn primary" id="rp">Print receipt</button><a class="btn" href="/api/payments/${pid}/receipt.pdf?download=1">Download PDF</a><button class="btn" id="rx">Close</button></div>`);
  $('#rx', bg).onclick = () => bg.remove(); $('#rp', bg).onclick = () => window.open(`/api/payments/${pid}/receipt.pdf`, '_blank');
}

/* ---------- customer profile ---------- */
routes.customer = async id => {
  const c = await api('/customers/' + id), can = ME.role !== 'readonly';
  title(`Customer Account - ${c.name}`);
  const kv = (rows) => `<dl class="kv">${rows.map(r => `<dt>${r[0]}</dt><dd>${r[2] ? r[1] : esc(r[1] ?? '')}</dd>`).join('')}</dl>`;
  const e = c.employment, pays = c.installments.flatMap(i => i.payments.map(p => ({ ...p, no: i.no }))).sort((a, b) => a.paid_date < b.paid_date ? 1 : -1);
  view().innerHTML = `
  <div class="card"><div class="card-h"><div><h2 style="font-size:21px;margin:0">${esc(c.name)} ${pill(c.status)}</h2><span class="muted">Sr. ${c.sr_no} · registered ${dmy((c.registered_at || '').slice(0, 10))}</span></div>
   <div class="bar noprint" style="margin:0">${can ? `<a class="btn" href="#/register-customer/edit/${id}">Edit Customer</a><a class="btn primary" href="#/collect/${id}">Collect Payment</a>` : ''}<a class="btn" href="#/agreement/${id}">View Agreement</a>${can ? `<a class="btn" href="#/agreement/${id}?print=1">Print Agreement</a><a class="btn" href="#/agreement/${id}?print=1&dl=1">Download Agreement</a>` : ''}<a class="btn" target="_blank" href="/api/customers/${id}/statement.pdf">Print Customer Statement</a>${ME.role === 'admin' ? '<button class="btn danger" id="delc">Delete</button>' : ''}</div></div></div>
  <div class="grid g4" style="margin-bottom:18px"><div class="stat"><small>Total price</small><b>${rs(c.total_price)}</b></div><div class="stat"><small>Total received (incl. advance)</small><b>${rs(c.total_received)}</b></div><div class="stat dark"><small>Remaining balance</small><b>${rs(c.remaining)}</b></div><div class="stat"><small>Installments fully paid</small><b>${c.installments_paid_count} / ${c.months}</b></div></div>
  <div class="grid g2"><div class="card"><h2>Personal information</h2>${kv([['Father / Husband', c.father_name], ['CNIC', c.cnic], ['Phone', c.phone], ['Address', c.address]])}</div>
   <div class="card"><h2>Employment &amp; income</h2>${kv([['Occupation', e.occupation], ['Employer / Business', e.employer], ['Employer address', e.employer_address], ['Work phone', e.work_phone], ['Years', e.years], ['Salary / income', e.salary == null ? '' : rs(e.salary)], ['Other income', e.other_income == null ? '' : rs(e.other_income)], ['Total monthly income', e.total_income == null ? '' : rs(e.total_income)], ['Installment % of income', e.installment_pct == null ? '' : e.installment_pct + '%'], ['Income proof seen', e.income_proof_seen], ['Proof type', e.proof_type]])}</div>
   <div class="card"><h2>Item &amp; pricing</h2>${kv([['Item', c.item], ['Date of sale', dmy(c.sale_date)], ['Cash price', rs(c.cash_price)], ['Total price', rs(c.total_price)], ['Extra over cash', rs(c.extra_over_cash)], ['Advance paid', rs(c.advance)], ['Balance', rs(c.balance)], ['Plan', c.months + ' months'], ['Monthly installment', rs(c.monthly)], ['First due date', dmy(c.first_due)]])}</div>
   <div class="card"><h2>Guarantors</h2>${c.guarantors.map((g, i) => `<h3>Guarantor ${i + 1}</h3>${kv([['Name', g.name], ['Father', g.father_name], ['CNIC', g.cnic], ['Phone', g.phone], ['Address', g.address], ['Relation', g.relation], ['Occupation', g.occupation]])}`).join('')}</div></div>
  <div class="card"><h2>Installment schedule</h2><div class="tw"><table><thead><tr><th>#</th><th>Due date</th><th class="num">Installment</th><th class="num">Paid</th><th>Date paid</th><th>Receipt No.</th><th class="num">Balance remaining</th><th>Status</th><th>Remarks</th></tr></thead><tbody>
  ${c.installments.map(i => `<tr><td>${i.no}</td><td>${dmy(i.due_date)}</td><td class="num">${m(i.amount)}</td><td class="num">${m(i.paid)}</td><td>${dmy(i.date_paid)}</td><td>${i.receipts.map(esc).join('<br>')}</td><td class="num">${m(i.balance_after)}</td><td>${pill(i.status)}</td><td>${can && i.status !== 'Paid' ? `<a href="#/collect/${id}?no=${i.no}" class="noprint">Collect</a>` : ''}</td></tr>`).join('')}</tbody>
  <tfoot><tr><td colspan="2">TOTAL</td><td class="num">${m(c.installments.reduce((a, i) => a + i.amount, 0))}</td><td class="num">${m(c.total_paid)}</td><td colspan="5"></td></tr></tfoot></table></div></div>
  <div class="card"><h2>Payment history</h2>${pays.length ? `<div class="tw"><table><thead><tr><th>Date</th><th>Receipt</th><th>Inst.</th><th class="num">Amount</th><th>Remarks</th><th>By</th><th></th></tr></thead><tbody>${pays.map(p => `<tr style="${p.voided ? 'opacity:.55;text-decoration:line-through' : ''}"><td>${dmy(p.paid_date)}</td><td>${esc(p.receipt_no)}</td><td>${p.no}</td><td class="num">${m(p.amount)}</td><td>${esc(p.remarks || '')}${p.voided ? ` <b>(cancelled: ${esc(p.void_reason)})</b>` : ''}</td><td>${esc(p.created_by || '')}</td><td class="nowrap noprint"><button class="btn sm" data-rc="${p.id}">Receipt</button>${ME.role === 'admin' && !p.voided ? ` <button class="btn sm danger" data-void="${p.id}" data-rno="${esc(p.receipt_no)}">Cancel</button>` : ''}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">No installment payments yet.</div>'}</div>
  <div class="grid g2"><div class="card"><h2>Security cheques</h2>${c.cheques.length ? `<div class="tw"><table><thead><tr><th>From</th><th>Bank</th><th>No.</th><th class="num">Amount</th><th>Date</th><th>Rcvd</th><th>Remarks</th></tr></thead><tbody>${c.cheques.map(q => `<tr><td>${esc(q.taken_from)}</td><td>${esc(q.bank)}</td><td>${esc(q.cheque_no)}</td><td class="num">${m(q.amount)}</td><td>${dmy(q.cheque_date)}</td><td>${esc(q.received)}</td><td>${esc(q.remarks)}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">No cheques recorded.</div>'}</div>
  <div class="card"><h2>Document checklist</h2><table>${c.documents.map(d => `<tr><td>${d.label}</td><td>${can ? `<select data-doc="${d.key}" style="margin:0"><option value="pending" ${d.status === 'pending' ? 'selected' : ''}>Pending</option><option value="received" ${d.status === 'received' ? 'selected' : ''}>Received</option></select>` : pill(d.status)}</td><td class="noprint">${d.file_name ? `<a target="_blank" href="/api/customers/${id}/documents/${d.key}/file">${esc(d.file_name)}</a>` : ''}${can ? ` <label class="btn sm" style="display:inline-block;margin:0">Upload<input type="file" accept=".pdf,.jpg,.jpeg,.png" data-up="${d.key}" hidden></label>` : ''}</td></tr>`).join('')}</table></div></div>
  <div class="card"><h2>Agreement history</h2>${c.agreements.length ? c.agreements.map(a => `<div>${esc(a.agreement_no)} · printed ${esc(a.generated_at)} by ${esc(a.generated_by)}</div>`).join('') : '<span class="muted">No agreement printed yet.</span>'}</div>`;
  $$('[data-rc]').forEach(b => b.onclick = () => showReceipt(b.dataset.rc).catch(fail));
  $$('[data-void]').forEach(b => b.onclick = () => {
    const bg = modal(`<h2>Cancel payment ${esc(b.dataset.rno)}</h2><p class="muted">The payment stays in the history (crossed out) and a log entry is written. Totals will be recalculated.</p><form id="vf"><label>Type the receipt number to confirm<input name="confirm" required placeholder="${esc(b.dataset.rno)}"></label><br><label>Reason<input name="reason" required></label><button class="btn danger block">Cancel this payment</button></form>`);
    $('#vf', bg).onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target); try { await api(`/payments/${b.dataset.void}/void`, { method: 'POST', body: { confirm: f.get('confirm'), reason: f.get('reason') } }); toast('Payment cancelled.'); route(); } catch (x) { fail(x); } };
  });
  $$('[data-doc]').forEach(s => s.onchange = async () => { try { await api(`/customers/${id}/documents/${s.dataset.doc}`, { method: 'POST', body: { status: s.value } }); toast('Saved.'); } catch (x) { fail(x); } });
  $$('[data-up]').forEach(i => i.onchange = async () => { const fd = new FormData(); fd.append('file', i.files[0]); try { await api(`/customers/${id}/documents/${i.dataset.up}`, { method: 'POST', form: fd }); toast('Uploaded.'); route(); } catch (x) { fail(x); } });
  if ($('#delc')) $('#delc').onclick = () => {
    const bg = modal(`<h2>Delete customer</h2><p class="alert">The customer is hidden from all lists and totals. All payment records are kept in the database for audit. This is logged.</p><form id="df"><label>Type the customer's exact name: <b>${esc(c.name)}</b><input name="confirm" required></label><br><label>Reason<input name="reason" required></label><button class="btn danger block">Delete customer</button></form>`);
    $('#df', bg).onsubmit = async e => { e.preventDefault(); const f = new FormData(e.target); try { await api('/customers/' + id, { method: 'DELETE', body: { confirm: f.get('confirm'), reason: f.get('reason') } }); toast('Customer deleted.'); go('/customers'); } catch (x) { fail(x); } };
  };
};

/* ---------- payment collection ---------- */
routes.collect = async (id, q) => {
  title('Payment Collection');
  view().innerHTML = `<div class="card"><h2>1. Find customer</h2><label>Search by name, CNIC or phone<input id="cs" placeholder="Start typing…" autocomplete="off"></label><div id="sg"></div></div><div id="acct"></div>`;
  let tm; $('#cs').oninput = e => { clearTimeout(tm); tm = setTimeout(async () => { const v = e.target.value.trim(); if (!v) { $('#sg').innerHTML = ''; return; } const r = await api('/customers?per=8&q=' + encodeURIComponent(v)); $('#sg').innerHTML = `<div class="sugg">${r.rows.length ? r.rows.map(x => `<div data-id="${x.id}"><b>${esc(x.name)}</b> · Sr. ${x.sr_no} · ${esc(x.cnic || '')} · ${esc(x.phone || '')} · remaining ${rs(x.remaining)}</div>`).join('') : '<div>No match</div>'}</div>`; $$('#sg [data-id]').forEach(d => d.onclick = () => { $('#sg').innerHTML = ''; open(d.dataset.id); }); }, 250); };
  const open = async (cid, pre) => {
    const c = await api('/customers/' + cid); $('#cs').value = c.name;
    const first = pre ? c.installments.find(i => i.no == pre) : (c.installments.find(i => i.status !== 'Paid') || c.installments.at(-1)); let token = crypto.randomUUID();
    $('#acct').innerHTML = `<div class="card"><div class="card-h"><h2>2. Account - ${esc(c.name)} ${pill(c.status)}</h2><a href="#/customer/${cid}">Open full profile</a></div>
    <div class="grid g4"><div class="stat"><small>Monthly installment</small><b>${rs(c.monthly)}</b></div><div class="stat"><small>Total received</small><b>${rs(c.total_received)}</b></div><div class="stat dark"><small>Remaining balance</small><b>${rs(c.remaining)}</b></div><div class="stat"><small>Paid installments</small><b>${c.installments_paid_count}/${c.months}</b></div></div></div>
    <div class="card"><h2>3. Select the installment being paid</h2><div class="tw"><table><thead><tr><th></th><th>#</th><th>Due date</th><th class="num">Installment</th><th class="num">Paid so far</th><th class="num">Still due</th><th>Status</th><th>Receipts</th></tr></thead><tbody>${c.installments.map(i => `<tr><td><input type="radio" name="inst" value="${i.no}" data-left="${i.due_left}" ${i.status === 'Paid' ? 'disabled' : ''} ${first && first.no === i.no ? 'checked' : ''}></td><td>${i.no}</td><td>${dmy(i.due_date)}</td><td class="num">${m(i.amount)}</td><td class="num">${m(i.paid)}</td><td class="num">${m(i.due_left)}</td><td>${pill(i.status)}</td><td>${i.receipts.map(esc).join(', ')}</td></tr>`).join('')}</tbody></table></div></div>
    <form id="pf" class="card"><h2>4. Enter payment</h2><div class="fg"><label>Amount received (Rs.)<input name="amount" type="number" step="0.01" min="0.01" required></label><label>Payment date<input name="paid_date" type="date" max="${todayISO()}" value="${todayISO()}" required></label><label class="wide">Remarks (optional)<input name="remarks" maxlength="200"></label></div><div id="perr" class="alert hidden"></div>
    <div class="bar" style="margin-top:14px"><button class="btn primary" id="psave">Save payment &amp; generate receipt</button></div></form>`;
    const sync = () => { const r = $('input[name=inst]:checked'); if (r) $('#pf [name=amount]').value = Number(r.dataset.left) || ''; };
    $$('input[name=inst]').forEach(r => r.onchange = sync); sync();
    $('#pf').onsubmit = async e => {
      e.preventDefault(); const sel = $('input[name=inst]:checked'); if (!sel) { toast('Select an installment first.', true); return; }
      const f = new FormData(e.target), btn = $('#psave'); btn.disabled = true; $('#perr').classList.add('hidden');
      const send = extra => api(`/customers/${cid}/payments`, { method: 'POST', body: { installment_no: +sel.value, amount: f.get('amount'), paid_date: f.get('paid_date'), remarks: f.get('remarks'), token, ...extra } });
      try {
        let r; try { r = await send({}); } catch (x) { if (x.status === 409 && x.data.duplicate && confirm(x.message)) { token = crypto.randomUUID(); r = await send({ confirm_duplicate: true }); } else throw x; }
        toast('Payment saved: ' + r.receipt_no); await open(cid); showReceipt(r.payment_id).catch(fail);
      } catch (x) { if (x.message !== 'auth') { const a = $('#perr'); a.textContent = x.message; a.classList.remove('hidden'); } btn.disabled = false; }
    };
  };
  if (id) await open(id, q.no);
};

/* ---------- installment management ---------- */
routes.installments = async () => {
  title('Installment Management');
  const mo = todayISO().slice(0, 7);
  view().innerHTML = `<div class="card"><div class="bar"><label class="grow">Customer name / phone<input id="iq"></label><label>Due month<input type="month" id="im" value="${mo}"></label><label>Status<select id="is"><option value="">All</option><option>Pending</option><option>Partial</option><option>Paid</option><option>Overdue</option></select></label></div><div id="ires"></div></div>`;
  const load = async () => {
    const r = await api(`/installments?q=${encodeURIComponent($('#iq').value)}&month=${$('#im').value}&status=${$('#is').value}`);
    const tot = r.rows.reduce((a, x) => [a[0] + x.amount, a[1] + x.paid, a[2] + x.left], [0, 0, 0]);
    $('#ires').innerHTML = r.rows.length ? `<div class="tw"><table><thead><tr><th>Sr.</th><th>Customer</th><th>Phone</th><th>#</th><th>Due date</th><th class="num">Installment</th><th class="num">Paid</th><th class="num">Still due</th><th>Date paid</th><th>Status</th><th></th></tr></thead><tbody>${r.rows.map(x => `<tr><td>${x.sr_no}</td><td><a href="#/customer/${x.customer_id}">${esc(x.name)}</a></td><td>${esc(x.phone || '')}</td><td>${x.no}</td><td>${dmy(x.due_date)}</td><td class="num">${m(x.amount)}</td><td class="num">${m(x.paid)}</td><td class="num">${m(x.left)}</td><td>${dmy(x.date_paid)}</td><td>${pill(x.status)}</td><td>${x.status !== 'Paid' && ME.role !== 'readonly' ? `<a class="btn sm primary" href="#/collect/${x.customer_id}?no=${x.no}">Collect</a>` : ''}</td></tr>`).join('')}</tbody><tfoot><tr><td colspan="5">TOTAL (${r.total})</td><td class="num">${m(tot[0])}</td><td class="num">${m(tot[1])}</td><td class="num">${m(tot[2])}</td><td colspan="3"></td></tr></tfoot></table></div>${r.truncated ? '<p class="alert warn">Showing the first 1500 rows - narrow the filters.</p>' : ''}` : '<div class="empty">No installments match.</div>';
  };
  let tm; $('#iq').oninput = () => { clearTimeout(tm); tm = setTimeout(load, 250); }; $('#im').onchange = load; $('#is').onchange = load; await load();
};

/* ---------- overdue ---------- */
routes.overdue = async () => {
  title('Overdue Customers'); const r = await api('/overdue');
  view().innerHTML = `<div class="card"><div class="card-h"><h2>${r.rows.length} customer(s) with unpaid installments past their due date</h2><div><b>Total overdue: ${rs(r.total_amount)}</b> &nbsp; <a class="btn sm" href="/api/reports/overdue?format=xlsx">Excel</a> <a class="btn sm" href="/api/reports/overdue?format=pdf">PDF</a></div></div>
  <p class="muted">An installment is overdue when its due date is before today and it is not fully paid (partly-paid installments count for the unpaid part).</p>
  ${r.rows.length ? `<div class="tw"><table><thead><tr><th>Sr.</th><th>Customer</th><th>Phone</th><th class="num">Overdue installments</th><th>Oldest due</th><th class="num">Days overdue</th><th class="num">Overdue amount</th><th></th></tr></thead><tbody>${r.rows.map(x => `<tr><td>${x.sr_no}</td><td><a href="#/customer/${x.customer_id}">${esc(x.name)}</a></td><td>${x.phone ? `<a href="tel:${esc(x.phone)}">${esc(x.phone)}</a>` : ''}</td><td class="num">${x.count}</td><td>${dmy(x.oldest)}</td><td class="num"><span class="pill p-red">${x.days_overdue}</span></td><td class="num">${m(x.amount)}</td><td>${ME.role !== 'readonly' ? `<a class="btn sm primary" href="#/collect/${x.customer_id}">Collect</a>` : ''}</td></tr>`).join('')}</tbody></table></div>` : '<div class="empty">🎉 Nobody is overdue today.</div>'}</div>`;
};

/* ---------- agreements ---------- */
routes.agreements = async () => {
  title('Agreements'); const r = await api('/customers?per=500&sort=sr_no');
  view().innerHTML = `<div class="card"><div class="bar"><label class="grow">Search<input id="aq"></label></div><div class="tw"><table><thead><tr><th>Sr.</th><th>Customer</th><th>Item</th><th class="num">Monthly</th><th>First due</th><th></th></tr></thead><tbody id="ab"></tbody></table></div></div>`;
  const draw = q => { $('#ab').innerHTML = r.rows.filter(x => !q || (x.name + (x.cnic || '')).toLowerCase().includes(q)).map(x => `<tr><td>${x.sr_no}</td><td>${esc(x.name)}</td><td>${esc(x.item)}</td><td class="num">${m(x.monthly)}</td><td>${dmy(x.first_due)}</td><td class="nowrap"><a class="btn sm" href="#/agreement/${x.id}">View</a> ${ME.role !== 'readonly' ? `<a class="btn sm" href="#/agreement/${x.id}?print=1">Print</a> <a class="btn sm" href="#/agreement/${x.id}?print=1&dl=1">Download</a>` : ''}</td></tr>`).join(''); };
  $('#aq').oninput = e => draw(e.target.value.toLowerCase()); draw('');
};
const f0 = n => Math.round(n).toLocaleString('en-US');
function agreementHTML(c, T, no) {
  const B = T.blank, v = x => x == null || x === '' ? B : esc(x), e = c.employment;
  const vals = { saledate: c.sale_date ? dmy(c.sale_date) : B, name: c.name || B, father: c.father_name || B, cnic: c.cnic || B, address: c.address || B, phone: c.phone || B, total: f0(c.total_price), advance: f0(c.advance), balance: f0(c.balance), plan: c.months, monthly: f0(c.monthly), firstdue: dmy(c.first_due) || B };
  const sub = t => t.replace(/\{(\w+)\}/g, (_, k) => esc(vals[k]));
  const row = (a, b, c2, d) => `<tr><td class="l">${a}</td><td>${b}</td>${c2 ? `<td class="l">${c2}</td><td>${d}</td>` : ''}</tr>`, wide = (a, b) => `<tr><td class="l">${a}</td><td colspan="3">${b}</td></tr>`;
  const guar = (g, n) => `<div class="band">GUARANTOR ${n}</div><table>${row('Name', v(g.name), 'Father Name', v(g.father_name))}${row('CNIC No.', v(g.cnic), 'Phone No.', v(g.phone))}${wide('Address', v(g.address))}${row('Relation with Buyer', v(g.relation), 'Occupation / Workplace', v(g.occupation))}</table>`;
  const chq = c.cheques.length ? c.cheques : [{}, {}, {}];
  return `<div class="a4"><div class="hd"><div style="text-align:right;font-size:10px">${no ? 'Agreement No.: ' + esc(no) : ''}</div><h1>${esc(T.title)}</h1><h2>${esc(T.subtitle)}</h2><div>Date: ${vals.saledate}</div></div>
  <p>${sub(T.intro)}</p>
  <div class="band">BUYER DETAILS</div><table>${row('Name', v(c.name), 'Father / Husband Name', v(c.father_name))}${row('CNIC No.', v(c.cnic), 'Phone No.', v(c.phone))}${wide('Address', v(c.address))}${row('Occupation', v(e.occupation), 'Employer / Business', v(e.employer))}${row('Monthly Income (Rs.)', e.total_income == null ? B : f0(e.total_income), 'Work / Business Phone', v(e.work_phone))}</table>
  <div class="band">ITEM &amp; PRICE DETAILS</div><table>${wide('Item Purchased', v(c.item))}${row('Cash Price (Rs.)', c.cash_price == null ? B : f0(c.cash_price), 'Total Price on Installment (Rs.)', vals.total)}${row('Advance Paid (Rs.)', vals.advance, 'Balance (Rs.)', vals.balance)}${row('Plan Duration (months)', c.months, 'Monthly Installment (Rs.)', vals.monthly)}${wide('First Installment Due Date', vals.firstdue)}</table>
  ${guar(c.guarantors[0] || {}, 1)}${guar(c.guarantors[1] || {}, 2)}
  <div class="band">CHEQUE DETAILS (SECURITY)</div><table><tr><th>Bank Name</th><th>Cheque No.</th><th>Amount (Rs.)</th><th>Cheque Date</th></tr>${chq.map(q => `<tr><td>${esc(q.bank || '')}&nbsp;</td><td>${esc(q.cheque_no || '')}</td><td>${q.amount == null ? '' : f0(q.amount)}</td><td>${dmy(q.cheque_date)}</td></tr>`).join('')}</table>
  <div class="band">${esc(T.terms_heading)}</div><div class="urdu">${T.terms.map(t => `<p>${sub(t)}</p>`).join('')}</div>
  <div class="sig">${T.signatures.map(s => `<div>${esc(s)}</div>`).join('')}</div></div>`;
}
routes.agreement = async (id, q) => {
  title('Agreement'); const [c, T] = await Promise.all([api('/customers/' + id), api('/agreement-terms')]);
  let no = null; const printing = q.print === '1';
  if (printing && ME.role !== 'readonly') { try { no = (await api(`/customers/${id}/agreement`, { method: 'POST' })).agreement_no; } catch (x) { fail(x); } }
  view().innerHTML = `<div class="fullpage-actions noprint"><a class="btn" href="#/customer/${id}">← Back to customer</a><button class="btn primary" id="pr">Print / Save as A4 PDF</button></div><p class="muted noprint">To download a PDF: click the button, then choose <b>Save as PDF</b> as the printer (paper A4, margins default). Urdu text uses the Noto Nastaliq font when the internet is available, otherwise your computer's Urdu font.</p>${agreementHTML(c, T, no)}`;
  $('#pr').onclick = () => window.print();
  if (printing) { if (q.dl) toast('In the print window choose "Save as PDF" to download.'); try { await document.fonts.ready; } catch (e) { } setTimeout(() => window.print(), 500); }
};

/* ---------- reports ---------- */
const REPORTS = [['monthly_collection', 'Monthly collection report'], ['customer_wise', 'Customer-wise payment report'], ['outstanding', 'Outstanding balance report'], ['overdue', 'Overdue customer report'], ['completed', 'Completed installment report'], ['running', 'Running installment report'], ['expected', 'Expected collection report'], ['summary', 'Financial summary']];
routes.reports = async () => {
  title('Reports'); const cs = await api('/customers?per=500');
  view().innerHTML = `<div class="card"><div class="bar noprint"><label>Report<select id="rn">${REPORTS.map(r => `<option value="${r[0]}">${r[1]}</option>`).join('')}</select></label><label>Month<input type="month" id="rm" value="${todayISO().slice(0, 7)}"></label><label>Year<input type="number" id="ry" placeholder="e.g. 2026" min="2000" max="2100"></label><label>Customer<select id="rc"><option value="">All customers</option>${cs.rows.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join('')}</select></label><button class="btn primary" id="rg">Show</button><a class="btn" id="rx">Excel</a><a class="btn" id="rp">PDF</a><button class="btn" onclick="print()">Print</button></div><div id="rout"></div></div>`;
  const qs = fmt => { const p = new URLSearchParams(); if ($('#ry').value) p.set('year', $('#ry').value); else if ($('#rm').value) p.set('month', $('#rm').value); if ($('#rc').value) p.set('customer_id', $('#rc').value); if (fmt) p.set('format', fmt); return `/api/reports/${$('#rn').value}?` + p; };
  const run = async () => {
    $('#rx').href = qs('xlsx'); $('#rp').href = qs('pdf'); const r = await api(qs('').slice(4));
    const fmtc = (v, i) => r.money.includes(i) && typeof v === 'number' ? m(v) : esc(v);
    $('#rout').innerHTML = `<h2>${esc(r.title)}</h2><p class="muted">${esc(r.sub)}</p>` + (r.rows.length ? `<div class="tw"><table><thead><tr>${r.columns.map((c, i) => `<th class="${r.money.includes(i) ? 'num' : ''}">${esc(c)}</th>`).join('')}</tr></thead><tbody>${r.rows.map(row => `<tr>${row.map((v, i) => `<td class="${r.money.includes(i) ? 'num' : ''}">${fmtc(v, i)}</td>`).join('')}</tr>`).join('')}</tbody>${r.total ? `<tfoot><tr>${r.total.map((v, i) => `<td class="${r.money.includes(i) ? 'num' : ''}">${fmtc(v, i)}</td>`).join('')}</tr></tfoot>` : ''}</table></div>` : '<div class="empty">No records for this selection.</div>');
  };
  $('#rg').onclick = () => run().catch(fail); $('#rn').onchange = () => run().catch(fail); await run();
};

/* ---------- users ---------- */
routes.users = async () => {
  title('User Management'); const r = await api('/users');
  view().innerHTML = `<div class="card"><div class="card-h"><h2>Users</h2><button class="btn primary" id="nu">＋ Add user</button></div><div class="tw"><table><thead><tr><th>Username</th><th>Name</th><th>Role</th><th>Active</th><th>Last login</th><th></th></tr></thead><tbody>${r.rows.map(u => `<tr><td><b>${esc(u.username)}</b></td><td>${esc(u.full_name || '')}</td><td>${pill(u.role === 'admin' ? 'Running' : u.role === 'staff' ? 'On track' : 'Pending').replace(/>[^<]*</, '>' + u.role + '<')}</td><td>${u.active ? 'Yes' : '<b style="color:#c62828">Disabled</b>'}</td><td>${esc(u.last_login || '')}</td><td><button class="btn sm" data-u="${u.id}">Edit</button></td></tr>`).join('')}</tbody></table></div>
  <p class="muted"><b>admin</b>: everything. <b>staff</b>: register customers, collect payments, print agreements; cannot cancel payments, delete, change prices after payments, or manage users/backups. <b>readonly</b>: view only.</p></div>`;
  const form = (u = {}) => `<h2>${u.id ? 'Edit ' + esc(u.username) : 'Add user'}</h2><form id="uf">${u.id ? '' : '<label>Username<input name="username" required pattern="[A-Za-z0-9_.]{3,30}"></label><br>'}<label>Full name<input name="full_name" value="${esc(u.full_name || '')}"></label><br><label>Role<select name="role">${['staff', 'readonly', 'admin'].map(x => `<option ${u.role === x ? 'selected' : ''}>${x}</option>`).join('')}</select></label><br>${u.id ? `<label><input type="checkbox" name="active" ${u.active ? 'checked' : ''}> Active</label><br>` : ''}<label>${u.id ? 'New password (leave empty to keep)' : 'Password (8+ characters, letters and numbers)'}<input name="password" type="password" minlength="8" ${u.id ? '' : 'required'}></label><p class="muted">The user must change this password at first login.</p><button class="btn primary block">Save</button></form>`;
  const save = (u) => async e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); const body = u.id ? { full_name: f.full_name, role: f.role, active: !!f.active, ...(f.password ? { password: f.password } : {}) } : f; try { await api(u.id ? '/users/' + u.id : '/users', { method: u.id ? 'PUT' : 'POST', body }); toast('Saved.'); route(); } catch (x) { fail(x); } };
  $('#nu').onclick = () => { modal(form()); $('#uf').onsubmit = save({}); };
  $$('[data-u]').forEach(b => b.onclick = () => { const u = r.rows.find(x => x.id == b.dataset.u); modal(form(u)); $('#uf').onsubmit = save(u); });
};

/* ---------- backup, restore, import, settings, activity log ---------- */
routes.settings = async () => {
  title('Backup and Settings'); const [s, bk] = await Promise.all([api('/settings'), api('/backups')]);
  view().innerHTML = `<div class="grid g2"><div class="card"><h2>Business &amp; collection settings</h2><form id="sf"><label>Business name<input name="business_name" value="${esc(s.business_name)}"></label><br><label>Address (printed on receipts)<input name="business_address" value="${esc(s.business_address)}"></label><br><label>Phone (optional)<input name="business_phone" value="${esc(s.business_phone)}"></label><br><label>Grace day - dashboard stays yellow until this day of the month, then red (Excel Register cell L4)<input name="grace_day" type="number" min="1" max="28" value="${esc(s.grace_day)}"></label><br><label>Maximum plan months (your workbook allows 12)<input name="max_plan_months" type="number" min="1" max="60" value="${esc(s.max_plan_months)}"></label><button class="btn primary block">Save settings</button></form></div>
  <div class="card"><h2>Backups</h2><p class="muted">An automatic backup is made every 24 hours the program is running (last 30 kept). Download copies to a USB drive or cloud storage regularly.</p><div class="bar"><button class="btn primary" id="mb">Create backup now</button></div><div class="tw" style="max-height:230px;overflow:auto"><table><tbody>${bk.rows.map(b => `<tr><td>${esc(b.name)}<br><small class="muted">${esc(b.modified)} · ${(b.size / 1024).toFixed(0)} KB</small></td><td class="nowrap"><a class="btn sm" href="/api/backups/${encodeURIComponent(b.name)}">Download</a> <button class="btn sm danger" data-rs="${esc(b.name)}">Restore</button></td></tr>`).join('') || '<tr><td class="empty">No backups yet</td></tr>'}</tbody></table></div>
  <h3 style="margin-top:14px">Restore from a file</h3><form id="rf" class="bar"><input type="file" name="file" accept=".db" required class="grow"><input name="confirm" placeholder="Type RESTORE" required style="width:150px"><button class="btn danger">Restore</button></form></div></div>
  <div class="card"><h2>Import from Excel (Update 0.x .xlsm)</h2><p class="muted">Upload your workbook. You will see a preview with duplicates and problems before anything is saved. Existing customers are never overwritten.</p><form id="imf" class="bar"><input type="file" name="file" accept=".xlsm,.xlsx" required class="grow"><button class="btn primary">Preview import</button></form><div id="imres"></div></div>
  <div class="card"><div class="card-h"><h2>Activity log</h2><input id="lgq" placeholder="Filter (action, user, text)" style="max-width:260px"></div><div id="lg"></div></div>`;
  $('#sf').onsubmit = async e => { e.preventDefault(); try { await api('/settings', { method: 'PUT', body: Object.fromEntries(new FormData(e.target)) }); toast('Settings saved.'); } catch (x) { fail(x); } };
  $('#mb').onclick = async () => { try { const r = await api('/backups', { method: 'POST' }); toast('Backup created: ' + r.name); route(); } catch (x) { fail(x); } };
  const doRestore = async fd => { try { const r = await api('/restore', { method: 'POST', form: fd }); alert('Restored. A safety copy of the previous data was saved as ' + r.safety_backup + '. You may need to log in again.'); location.reload(); } catch (x) { fail(x); } };
  $$('[data-rs]').forEach(b => b.onclick = () => { const t = prompt(`Restore "${b.dataset.rs}"?\nThis REPLACES all current data with that backup.\nType RESTORE to continue:`); if (t) { const fd = new FormData(); fd.append('name', b.dataset.rs); fd.append('confirm', t); doRestore(fd); } });
  $('#rf').onsubmit = e => { e.preventDefault(); doRestore(new FormData(e.target)); };
  $('#imf').onsubmit = async e => {
    e.preventDefault(); const out = $('#imres'); out.innerHTML = '<p>Reading workbook…</p>';
    try {
      const r = await api('/import/preview', { method: 'POST', form: new FormData(e.target) });
      out.innerHTML = `<p><b>${r.rows.length}</b> customers found · <b>${r.importable}</b> ready to import</p><div class="tw"><table><thead><tr><th></th><th>Row</th><th>Customer</th><th>CNIC</th><th class="num">Total</th><th class="num">Advance</th><th>Plan</th><th>First due</th><th class="num">Payments</th><th>Problems</th></tr></thead><tbody>${r.rows.map(x => `<tr><td><input type="checkbox" class="ick" value="${x.row}" ${x.importable && !x.duplicate ? 'checked' : 'disabled'}></td><td>${x.row}</td><td>${esc(x.name)}</td><td>${esc(x.cnic || '')}</td><td class="num">${m(x.total)}</td><td class="num">${m(x.advance)}</td><td>${x.months}</td><td>${dmy(x.first_due)}</td><td class="num">${x.payments} (${m(x.paid)})</td><td>${x.issues.map(i => `<span class="pill p-red">${esc(i)}</span>`).join(' ')}${x.duplicate ? `<span class="pill p-amber">${esc(x.duplicate)}</span>` : ''}${x.warnings.map(i => `<div class="muted">⚠ ${esc(i)}</div>`).join('')}</td></tr>`).join('')}</tbody></table></div><div class="bar" style="margin-top:12px"><button class="btn primary" id="imgo">Import selected</button></div>`;
      $('#imgo').onclick = async () => {
        const rows = $$('.ick:checked').map(c => +c.value); if (!rows.length) { toast('Nothing selected.', true); return; }
        try { const d = await api('/import/commit', { method: 'POST', body: { token: r.token, rows } }); out.innerHTML = `<div class="alert ok">Imported ${d.imported.length} customer(s).</div>${d.skipped.length ? `<div class="alert warn">Skipped: ${d.skipped.map(s => `row ${s.row} (${esc(s.reason)})`).join('; ')}</div>` : ''}<a class="btn" href="#/customers">Open Customer Register</a>`; loadLog(); } catch (x) { fail(x); }
      };
    } catch (x) { out.innerHTML = `<div class="alert">${esc(x.message)}</div>`; }
  };
  const loadLog = async () => { const r = await api('/logs?limit=200&q=' + encodeURIComponent($('#lgq').value)); $('#lg').innerHTML = `<div class="tw" style="max-height:380px;overflow:auto"><table><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Details</th></tr></thead><tbody>${r.rows.map(l => `<tr><td class="nowrap">${esc(l.ts)}</td><td>${esc(l.username)}</td><td>${esc(l.action)}</td><td>${esc(l.details || '')}</td></tr>`).join('')}</tbody></table></div>`; };
  let tm; $('#lgq').oninput = () => { clearTimeout(tm); tm = setTimeout(() => loadLog().catch(fail), 300); }; await loadLog();
};

/* ---------- reminders (WhatsApp / SMS) ---------- */
routes.reminders = async () => {
  title('Reminders - WhatsApp / SMS');
  let lang = localStorage.getItem('kt_lang') || 'en', win = 3, kind = '', smsMode = localStorage.getItem('kt_sms') || 'phone'; const GMSG = 'https://messages.google.com/web/u/0/conversations';
  const copyText = async t => { try { await navigator.clipboard.writeText(t); return true; } catch (e) { try { const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a); a.select(); const ok = document.execCommand('copy'); a.remove(); return ok; } catch (e2) { return false; } } };
  view().innerHTML = `<div class="card"><div class="bar noprint"><label>Show installments due within<select id="rw"><option value="0">Today</option><option value="3" selected>3 days</option><option value="7">7 days</option><option value="14">14 days</option></select></label><label>Show<select id="rk"><option value="">Overdue + upcoming</option><option value="overdue">Overdue only</option><option value="upcoming">Upcoming only</option></select></label><label>SMS button opens<select id="rs"><option value="phone">Phone's messages app</option><option value="web">Google Messages for web</option></select></label><label>Message language<select id="rl"><option value="en">English</option><option value="ur">اردو (Urdu)</option></select></label>${ME.role === 'admin' ? '<button class="btn" id="rt">Edit messages</button>' : ''}</div>
  <p class="muted">Click <b>WhatsApp</b> or <b>SMS</b>: your WhatsApp / messages app opens with the reminder already typed - you press Send. Each click is saved in the activity log and in "Last reminder". Customers whose phone is not a Pakistani mobile number (for example a landline) cannot be messaged.</p><div id="rres"></div></div>`;
  $('#rl').value = lang; $('#rs').value = smsMode;
  const load = async () => {
    const r = await api(`/reminders?window=${win}&lang=${lang}`), rows = r.rows.filter(x => !kind || x.kind === kind);
    $('#rres').innerHTML = rows.length ? `<div class="tw"><table><thead><tr><th>Sr.</th><th>Customer</th><th>Mobile</th><th>Type</th><th>Inst.</th><th>Due</th><th class="num">Amount</th><th>Last reminder</th><th class="noprint">Send</th></tr></thead><tbody>${rows.map(x => `<tr><td>${x.sr_no}</td><td><a href="#/customer/${x.customer_id}">${esc(x.name)}</a><details><summary class="muted">Message</summary><div ${lang === 'ur' ? 'class="urdu"' : ''} style="max-width:420px">${esc(x.message)}</div></details></td><td>${x.phone_intl ? esc(x.phone_intl) : `<span class="pill p-red">no mobile</span><br><small>${esc(x.phone || '')}</small>`}</td><td>${x.kind === 'overdue' ? `<span class="pill p-red">overdue${x.count > 1 ? ' ×' + x.count : ''}</span>` : '<span class="pill p-blue">upcoming</span>'}</td><td>${x.inst_no}</td><td>${dmy(x.due_date)}<br><small class="muted">${x.days < 0 ? -x.days + ' days late' : x.days === 0 ? 'today' : 'in ' + x.days + ' days'}</small></td><td class="num">${m(x.amount)}</td><td class="last" data-c="${x.customer_id}">${esc(x.last_reminder || '—')}</td><td class="nowrap noprint">${x.phone_intl ? `<a class="btn sm primary" target="_blank" rel="noopener" href="${esc(x.wa_url)}" data-log="whatsapp" data-c="${x.customer_id}" data-n="${x.inst_no}">WhatsApp</a> <a class="btn sm" href="${smsMode === 'web' ? GMSG : esc(x.sms_url)}" ${smsMode === 'web' ? 'target="_blank" rel="noopener" data-gm="' + esc(x.message) + '" data-ph="' + esc(x.phone_intl) + '"' : ''} data-log="sms" data-c="${x.customer_id}" data-n="${x.inst_no}">SMS</a> <button class="btn sm" data-copy="${esc(x.message)}">Copy</button>` : ''}</td></tr>`).join('')}</tbody></table></div><p class="muted">${rows.length} customer(s)${r.no_mobile ? ` · ${r.no_mobile} without a usable mobile number` : ''}</p>` : '<div class="empty">No reminders needed for this selection. 🎉</div>';
    $$('[data-gm]').forEach(a => a.addEventListener('click', async () => { const ok = await copyText(a.dataset.gm); toast(ok ? `Message copied. In Google Messages: Start chat → type ${a.dataset.ph} → paste (Ctrl+V) → Send.` : 'Could not copy automatically - use the Copy button.', !ok); }));
    $$('[data-log]').forEach(a => a.addEventListener('click', () => { if (ME.role === 'readonly') return; api('/reminders/log', { method: 'POST', body: { customer_id: +a.dataset.c, installment_no: +a.dataset.n, channel: a.dataset.log } }).then(() => { const c = $(`.last[data-c="${a.dataset.c}"]`); if (c) c.textContent = todayISO() + ' (' + a.dataset.log + ')'; }).catch(fail); }));
    $$('[data-copy]').forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.copy); toast('Message copied.'); } catch (e) { toast('Could not copy - open the Message and copy it by hand.', true); } });
  };
  $('#rw').onchange = e => { win = +e.target.value; load().catch(fail); }; $('#rk').onchange = e => { kind = e.target.value; load().catch(fail); };
  $('#rs').onchange = e => { smsMode = e.target.value; localStorage.setItem('kt_sms', smsMode); load().catch(fail); };
  $('#rl').onchange = e => { lang = e.target.value; localStorage.setItem('kt_lang', lang); load().catch(fail); };
  if ($('#rt')) $('#rt').onclick = async () => {
    const t = await api('/reminders/templates'); const ta = (lg, k) => `<label>${k === 'upcoming' ? 'Upcoming installment' : 'Overdue'} - ${lg === 'en' ? 'English' : 'Urdu'}<textarea rows="3" data-tpl="${lg}.${k}" ${lg === 'ur' ? 'class="urdu"' : ''}>${esc(t.templates[lg][k])}</textarea></label><br>`;
    const bg = modal(`<h2>Reminder messages</h2><p class="muted">You can use: {name} {business} {item} {amount} {due_date} {inst_no} {count}. Keep messages short and polite. Have a native Urdu reader check the Urdu wording.</p><form id="tf">${ta('en', 'upcoming')}${ta('en', 'overdue')}${ta('ur', 'upcoming')}${ta('ur', 'overdue')}<button class="btn primary block">Save messages</button></form>`, true);
    $('#tf', bg).onsubmit = async e => { e.preventDefault(); const tp = { en: {}, ur: {} }; $$('[data-tpl]', bg).forEach(x => { const [lg, k] = x.dataset.tpl.split('.'); tp[lg][k] = x.value; }); try { await api('/reminders/templates', { method: 'PUT', body: { templates: tp } }); bg.remove(); toast('Messages saved.'); load(); } catch (x) { fail(x); } };
  };
  await load();
};

/* ---------- start ---------- */
(async () => { try { enterApp(await api('/me')); } catch (e) { if (e.message !== 'auth') showLogin(); } })();
