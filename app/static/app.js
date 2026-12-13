import { Chessground } from '/static/vendor/chessground.js';
import { Chess } from '/static/vendor/chess.js';

const $ = id => document.getElementById(id);
const api = async (url, body) => {
  const r = await fetch(url, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  return r.json();
};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tcName = tc => ({ '120+1': 'bullet 2+1', '180+2': 'blitz 3+2', '60': 'bullet 1+0', '180': 'blitz 3+0', '600': 'rapid 10+0' }[tc] || tc || '');
const dateOf = t => t ? new Date(t * 1000).toLocaleDateString('pl-PL') : '';

function dests(ch) {
  const m = new Map();
  for (const mv of ch.moves({ verbose: true })) { if (!m.has(mv.from)) m.set(mv.from, []); m.get(mv.from).push(mv.to); }
  return m;
}
const colorName = c => c === 'w' ? 'white' : 'black';

/* ---------------- views ---------------- */
const views = ['dzis', 'zadania', 'grozby', 'plany', 'dogrywka', 'debiuty', 'samouczek', 'koncowki', 'rywal', 'postepy', 'ustawienia'];
function show() {
  const v = views.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'dzis';
  // chessground redraws arrows on a hidden (zero-size) board with NaN coordinates: take them off while away
  if (v !== 'grozby') TT.cg.setAutoShapes([]);
  if (v !== 'debiuty') O.cg.setAutoShapes([]);
  for (const x of views) $('v-' + x).hidden = x !== v;
  if (v === 'grozby') TT.cg.setAutoShapes(TT.shapes);
  // the board was measured while hidden: re-measure on the next frame before drawing arrows again
  if (v === 'debiuty') O.data ? requestAnimationFrame(() => { O.cg.redrawAll(); if (!D.on) O.cg.setAutoShapes(O.shapes); }) : loadOpening();
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('on', a.dataset.v === v));
  if (v === 'dzis') loadToday();
  if (v === 'zadania' && (!P.cur || P.openId)) { const id = P.openId; P.openId = null; nextPuzzle(id); }
  if (v === 'grozby' && !TT.cur) nextThreat();
  if (v === 'dogrywka' && !C.ch) nextConv();
  if (v === 'debiuty' && planMode && !D.on && planNext() === 'debiuty') dueNext(true);  // C.ch is set by any started game, incl. free play from a puzzle
  if (v === 'postepy') loadStats();
  if (v === 'plany') { if (!PL.cur) nextPlan(); else requestAnimationFrame(() => { PL.cg.redrawAll(); PL.cg.setAutoShapes(PL.shapes); }); }
  else if (typeof PL !== 'undefined') PL.cg.setAutoShapes([]);
  if (v === 'koncowki') loadEndgames();
  if (v === 'rywal') rivalOpen();
  if (v === 'ustawienia') loadSettings();
  if (v === 'samouczek' && L.pendingId) { const id = L.pendingId; L.pendingId = null; loadLessons().then(() => openLesson(id)); }
  else if (v === 'samouczek') { if (!L.data) loadLessons(); else requestAnimationFrame(() => { L.cg.redrawAll(); L.cg.setAutoShapes(L.shapes); }); }
  else L.cg.setAutoShapes([]);
}
window.addEventListener('hashchange', show);

/* ---------------- today ---------------- */
let T = null;
async function loadToday() {
  T = await api('/api/today');
  const g = T.goal, d = T.done;
  $('gP').textContent = `${Math.min(d.puzzles, g.puzzles)} / ${g.puzzles}`;
  $('gPb').style.width = Math.min(100, 100 * d.puzzles / g.puzzles) + '%';
  $('gC').textContent = g.conversions ? `${Math.min(d.conversions, g.conversions)} / ${g.conversions}` : '–';
  $('gCb').style.width = g.conversions ? Math.min(100, 100 * d.conversions / g.conversions) + '%' : '0';
  $('gTrow').hidden = !g.threats;
  $('gT').textContent = `${Math.min(d.threats, g.threats)} / ${g.threats}`;
  $('gTb').style.width = g.threats ? Math.min(100, 100 * d.threats / g.threats) + '%' : '0';
  $('gOrow').hidden = !g.openings;
  $('gO').textContent = `${Math.min(d.openings, g.openings)} / ${g.openings}`;
  $('gOb').style.width = g.openings ? Math.min(100, 100 * d.openings / g.openings) + '%' : '0';
  const met = d.puzzles >= g.puzzles && d.conversions >= g.conversions && d.threats >= g.threats && d.openings >= g.openings;
  $('heroTitle').textContent = met ? 'Plan na dziś wykonany' : 'Plan na dziś';
  $('heroLead').textContent = met ? 'Seria utrzymana. Możesz trenować dalej, każde zadanie się liczy.' :
    `Ok. ${g.minutes} minut: najpierw zadania z twoich błędów, ${g.threats ? 'potem „Co grozi rywal?”, ' : ''}${g.openings ? 'kilka pozycji z debiutów, ' : ''}a na koniec dogranie jednej pozycji, którą przegrałeś z wygranej.`;
  $('startPlan').textContent = met ? 'Trenuj dalej' : (d.puzzles + d.conversions + d.threats + d.openings ? 'Kontynuuj' : 'Zacznij trening');
  $('streakN').textContent = T.streak;
  $('streakTop').textContent = `Seria: ${T.streak} ${T.streak === 1 ? 'dzień' : 'dni'}`;
  $('bestStreak').textContent = `Rekord: ${T.best_streak}`;
  $('week').innerHTML = T.week.map(w => `<span class="${w.met ? 'met' : ''}" title="${esc(w.day)}: ${w.count}">${'PWŚCPSN'[(new Date(w.day).getDay() + 6) % 7]}</span>`).join('');
  $('dueP').textContent = T.due.puzzles; $('dueT').textContent = T.due.threats; $('dueC').textContent = T.due.conversions; $('dueO').textContent = T.due.openings;
  $('learned').textContent = T.puzzles_learned; $('ptotal').textContent = T.puzzles_total;
  syncText(T.sync, T.last_sync);
}
function syncText(s, last) {
  let t = s.msg || '';
  if (['analyse', 'lines', 'mine', 'openings', 'threats', 'clock'].includes(s.state)) t = `${s.msg} (w tle)`;
  if (s.state === 'idle') t = last ? `Ostatnio: ${last.replace('T', ' ')}` : 'Jeszcze nie synchronizowano.';
  $('syncMsg').textContent = t;
}
$('syncBtn').onclick = async () => { await api('/api/sync', {}); pollSync(); };
async function pollSync() {
  const t = await api('/api/today'); syncText(t.sync, t.last_sync);
  if (t.sync.state !== 'idle' && t.sync.state !== 'error') setTimeout(pollSync, 3000);
}
let planMode = false;
// daily plan order: puzzles -> threats -> one conversion; returns the first unfinished step (view name) or null
function planNext() {
  if (!T) return 'zadania';
  const g = T.goal, d = T.done;
  if (d.puzzles < g.puzzles) return 'zadania';
  if (d.threats < g.threats) return 'grozby';
  if (d.openings < g.openings) return 'debiuty';
  if (d.conversions < g.conversions) return 'dogrywka';
  return null;
}
const PLAN_NAME = { zadania: 'zadania', grozby: '„Co grozi rywal?”', debiuty: 'debiuty', dogrywka: 'dogrywkę' };
const planDoneMsg = what => { const n = planNext(); return ` <br>Cel ${what} na dziś zrobiony. ` + (n ? `Czas na ${PLAN_NAME[n]} →` : 'Cały plan na dziś wykonany!'); };
$('startPlan').onclick = () => { planMode = true; location.hash = planNext() || 'zadania'; };

/* ---------------- opening tree ---------------- */
const O = { color: 'w', speed: '', path: [], data: null, shapes: [], rare: false, cg: null, seq: 0 };
O.cg = Chessground($('oBoard'), { movable: { free: false, showDests: true }, draggable: { showGhost: true }, animation: { duration: 150 } });
const RARE = 2;  // moves played fewer times than this are folded away
const fmtEval = cp => cp == null ? '–' : Math.abs(cp) >= 1000 ? (cp > 0 ? '+10+' : '−10+') : (cp > 0 ? '+' : cp < 0 ? '−' : '') + (Math.abs(cp) / 100).toFixed(2);
const gamesWord = n => n === 1 ? 'partia' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'partie' : 'partii';
async function loadOpening() {
  const seq = ++O.seq;  // fast clicking: only the latest answer may draw
  if (!O.data) $('oMsg').textContent = 'Buduję drzewo z Twoich partii…';
  const d = await api(`/api/openings?color=${O.color}&speed=${O.speed}&path=${encodeURIComponent(O.path.join(' '))}`);
  if (seq !== O.seq) return;
  if (!d.node && O.path.length) { O.path.pop(); return loadOpening(); }  // e.g. the speed filter has no such line
  O.data = d; drawOpening();
}
function drawOpening() {
  const d = O.data, n = d.node, ch = new Chess(d.fen);
  $('oW').classList.toggle('on', O.color === 'w'); $('oB').classList.toggle('on', O.color === 'b');
  // breadcrumb: every move jumps back to that position
  const parts = d.sans.map((s, i) => (i % 2 === 0 ? `<span class="mn">${i / 2 + 1}.</span>` : '') + `<a href="#" data-i="${i + 1}">${esc(s)}</a>`);
  $('oCrumbs').innerHTML = `<a href="#" data-i="0">Start</a> ` + parts.join(' ');
  $('oBack').disabled = !O.path.length;
  const last = O.path.length ? O.path[O.path.length - 1] : null;
  const kids = d.children, shown = O.rare ? kids : kids.filter(k => k.games >= RARE);
  const total = kids.reduce((a, k) => a + k.games, 0);
  O.cg.set({ fen: d.fen, orientation: colorName(O.color), turnColor: colorName(ch.turn()), lastMove: last ? [last.slice(0, 2), last.slice(2, 4)] : undefined,
    check: ch.inCheck(), movable: { color: colorName(ch.turn()), dests: dests(ch), events: { after: onOpeningMove } } });
  // arrows for the moves from the tree, thicker = played more often
  O.shapes = shown.slice(0, 6).map(k => { const u = k.path.split(' ').pop(); return { orig: u.slice(0, 2), dest: u.slice(2, 4), brush: d.my_turn ? 'blue' : 'paleGrey', modifiers: { lineWidth: 4 + Math.round(10 * k.games / total) } }; });
  O.cg.setAutoShapes(O.shapes);
  if (!n) { $('oSum').textContent = ''; $('oRows').innerHTML = ''; $('oMsg').textContent = 'Brak partii w tym tempie.'; $('oRare').hidden = true; return; }
  const best = n.best_san ? ` · Stockfish: <b>${esc(n.best_san)}</b>` : '';
  $('oSum').innerHTML = `<b>${n.games}</b> ${gamesWord(n.games)} · wynik <b>${n.score}%</b> (+${n.wins} =${n.draws} −${n.losses}) · ocena <b>${fmtEval(n.eval_cp)}</b>${best}`;
  let msg = '';
  if (!kids.length) msg = d.sans.length >= d.max_ply ? 'Drzewo kończy się na 12. ruchu.' : 'Tu kończą się Twoje partie w tym wariancie.';
  else if (d.my_turn) msg = 'Twój ruch: tak grałeś w tej pozycji.';
  else msg = 'Ruch rywala: tak odpowiadali Twoi przeciwnicy.';
  if (d.my_turn && n.best_san && !kids.some(k => k.best)) msg += ` Ruchu polecanego przez Stockfisha (${esc(n.best_san)}) nie grałeś ani razu.`;
  $('oMsg').innerHTML = msg;
  $('oRows').innerHTML = shown.map(k => {
    const w = 100 * k.wins / k.games, dr = 100 * k.draws / k.games;
    let note = '';
    if (k.best) note = '<span class="pill" style="background:var(--ok)">Stockfish</span>';
    else if (d.my_turn && k.delta != null && k.delta <= -50) note = `<span class="pill" style="background:var(--bad)" title="Ocena spada o ${(-k.delta / 100).toFixed(2)}">${fmtEval(k.delta)}</span>`;
    else if (!d.my_turn && k.delta != null && k.delta >= 50) note = `<span class="pill" style="background:#3b82c4" title="Ten ruch rywala oddaje ${(k.delta / 100).toFixed(2)}">błąd rywala</span>`;
    const u = k.path.split(' ').pop();
    if (d.my_turn) note = `<button class="star${d.choice === u ? ' on' : ''}" data-star="${u}" title="${d.choice === u ? 'Twój wybór w tej pozycji (kliknij, żeby cofnąć)' : 'Ustaw jako mój ruch w tej pozycji (trening będzie go wymagał)'}">${d.choice === u ? '★' : '☆'}</button> ` + note;
    if (k.games >= 5 && k.score < 40 && k.eval_cp != null && k.eval_cp >= 0) note += ' <span class="pill" style="background:#8a5a00" title="Pozycja w porządku, ale wynik słaby: punkty uciekają później">tracisz punkty</span>';
    return `<tr class="click" data-u="${k.path.split(' ').pop()}"><td><b>${esc(k.san)}</b></td><td class="n">${k.games}</td><td class="n li" data-u="${k.path.split(' ').pop()}"></td>
      <td><div class="wdl" title="+${k.wins} =${k.draws} −${k.losses}"><i class="w" style="width:${w}%"></i><i class="d" style="width:${dr}%"></i><i class="l"></i></div> ${k.score}%</td>
      <td class="n">${fmtEval(k.eval_cp)}</td><td>${note}</td></tr>`;
  }).join('');
  loadLichess(d);
  loadDue();
  if ($('oGames').open) loadGames();
  const hidden = kids.length - shown.length;
  $('oRare').hidden = !hidden && !O.rare;
  $('oRare').textContent = O.rare ? 'Ukryj rzadkie ruchy' : `Pokaż rzadkie ruchy (${hidden}, po 1 partii)`;
}
function onOpeningMove(orig, dest) {
  const u = O.data.children.map(k => k.path.split(' ').pop()).find(x => x.slice(0, 4) === orig + dest);
  if (u) { O.path.push(u); loadOpening(); return; }
  const ch = new Chess(O.data.fen), mv = ch.move({ from: orig, to: dest, promotion: 'q' });
  $('oMsg').textContent = `${mv ? mv.san : 'Tego ruchu'} nie było w Twoich partiach w tej pozycji.`;
  setTimeout(() => drawOpening(), 900);  // put the piece back (and restore turnColor, see chessground pitfall)
}
// Lichess column + moves the tree does not have, fetched after the tree so a slow network never blocks it
async function loadLichess(d) {
  const seq = O.seq, li = await api(`/api/explorer?color=${O.color}&path=${encodeURIComponent(d.path)}`);
  if (seq !== O.seq || O.data !== d) return;
  if (!li.available) {
    $('oLi').innerHTML = li.reason === 'no_token' ? '<span class="muted">Statystyki Lichess: dodaj token w <a href="#ustawienia">Ustawieniach</a>.</span>' : `<span class="muted">${esc(li.reason)}</span>`;
    return;
  }
  const by = Object.fromEntries(li.moves.map(m => [m.uci, m]));
  document.querySelectorAll('#oRows td.li').forEach(td => { const m = by[td.dataset.u]; td.textContent = m ? Math.round(100 * m.share) + '%' : '–'; });
  const mine = new Set(d.children.map(k => k.path.split(' ').pop()));
  const other = li.moves.filter(m => !mine.has(m.uci) && m.share >= 0.03);
  const name = li.opening ? `<b>${esc(li.eco || '')} ${esc(li.opening)}</b> · ` : '';
  $('oLi').innerHTML = `${name}<span class="muted">${esc(li.label)}: ${li.total.toLocaleString('pl-PL')} partii.</span>` +
    (other.length ? `<br>${d.my_turn ? 'Grają tu też' : 'Rywale grają też'} (nie było w Twoich partiach): ` +
      other.map(m => `<b>${esc(m.san)}</b> ${Math.round(100 * m.share)}%`).join(', ') : '');
}
async function loadDue() {
  const all = await api('/api/drill/due');
  $('oDueBtn').hidden = !all.due; $('oDueBtn').textContent = `Powtórz zaległe (${all.due})`;
  const s = await api(`/api/drill/stats?color=${O.color}`);
  $('oDue').textContent = s.n ? `Trening ${O.color === 'w' ? 'białymi' : 'czarnymi'}: ${s.n} pozycji ćwiczonych, ${s.solid} pewnych, ${s.due} do powtórki dziś.` : '';
}
$('oRows').onclick = async e => {
  const star = e.target.closest('[data-star]');
  if (star) {  // pick / unpick Max's own move for this position
    const u = O.data.choice === star.dataset.star ? null : star.dataset.star;
    await api('/api/openings/choice', { color: O.color, path: O.path.join(' '), uci: u });
    return loadOpening();
  }
  const tr = e.target.closest('tr[data-u]'); if (tr) { O.path.push(tr.dataset.u); loadOpening(); }
};
// Max's games that reached the position on the board
async function loadGames() {
  const seq = O.seq, r = await api(`/api/openings/games?color=${O.color}&speed=${O.speed}&path=${encodeURIComponent(O.path.join(' '))}`);
  if (seq !== O.seq) return;
  const res = { win: ['wygrana', 'var(--ok)'], loss: ['porażka', 'var(--bad)'], draw: ['remis', '#9aa39d'] };
  $('oGamesN').textContent = `(${r.total})`;
  $('oGamesList').innerHTML = r.games.length ? '<table class="small"><tbody>' + r.games.map(g => `<tr><td>${dateOf(g.end_time)}</td><td>${esc(tcName(g.tc))}</td><td>${esc(g.opp_name || '?')} (${g.opp_rating || '?'})</td>
    <td><span class="pill" style="background:${res[g.result][1]}">${res[g.result][0]}</span></td><td>${g.link ? `<a href="${esc(g.link)}" target="_blank" rel="noopener">chess.com ↗</a>` : ''}</td></tr>`).join('') + '</tbody></table>'
    + (r.total > r.games.length ? `<p class="muted small">Pokazuję ${r.games.length} najnowszych z ${r.total}.</p>` : '') : '<p class="muted small">Brak partii.</p>';
}
$('oGames').ontoggle = () => { if ($('oGames').open) loadGames(); };

/* ---------------- weak spots ---------------- */
let weakPoll = null;
const moveNo = (path, san) => { const ply = path ? path.split(' ').length : 0; return `${Math.floor(ply / 2) + 1}${ply % 2 ? '…' : '.'}${san}`; };
async function loadWeak() {
  clearTimeout(weakPoll);
  const color = O.color, w = await api(`/api/openings/weak?color=${color}`);
  if ($('wPanel').hidden || color !== O.color) return;
  $('wTitle').textContent = `Słabe punkty ${color === 'w' ? 'białymi' : 'czarnymi'}`;
  const btn = (act, path, extra = '', label = '') => `<button data-act="${act}" data-path="${esc(path)}" ${extra}>${label}</button>`;
  $('wRepairs').innerHTML = w.repairs.length ? w.repairs.map(r => `<div class="wk"><div><span class="wl">${esc(r.line)}</span>: grasz <b>${esc(moveNo(r.path, r.san))}</b> (${r.games}×), Stockfish: <b>${esc(r.best_san || '?')}</b>, ocena ${fmtEval(r.drop)}.</div>
      <div class="row wrap">${btn('drill', r.path, '', 'Trenuj poprawkę')}${btn('show', r.path, '', 'Pokaż w drzewie')}${btn('keep', r.path, `data-uci="${r.uci}"`, `Zostaję przy ${esc(r.san)}`)}</div></div>`).join('')
    : '<p class="muted">Nie ma tu Twoich częstych ruchów, które Stockfish uznaje za wyraźnie gorsze.</p>';
  $('wKept').innerHTML = w.kept.length ? 'Zostajesz przy swoim: ' + w.kept.map(r => `<b>${esc(moveNo(r.path, r.san))}</b> po ${esc(r.line)} <button class="linkish" data-act="unkeep" data-path="${esc(r.path)}">przywróć poprawkę</button>`).join('; ') : '';
  let cov = '';
  if (!w.has_token) cov = '<p class="muted">Potrzebny token Lichess (<a href="#ustawienia">Ustawienia</a>).</p>';
  else {
    if (w.lichess_error) cov += `<p class="muted">${esc(w.lichess_error)}</p>`;
    if (w.progress.state === 'running' || w.coverage_missing) cov += `<p class="muted">Sprawdzam pozycje w Lichess: ${w.progress.done}/${w.progress.total || w.coverage_missing}… Lista uzupełnia się sama.</p>`;
    cov += w.coverage.length ? w.coverage.map(c => `<div class="wk"><div><span class="wl">${esc(c.line)}</span>: tak gra <b>${c.share}%</b> rywali na Lichess, Ty masz ${c.own ? c.own + ' partię' : '0 partii'} (pozycja z ${c.reach_games} Twoich partii).</div>
        <div class="row wrap">${btn('drill', c.path + ' ' + c.move_uci, '', 'Przygotuj odpowiedź')}${btn('show', c.path, '', 'Pokaż w drzewie')}</div></div>`).join('')
      : (w.progress.state === 'running' || w.coverage_missing ? '' : '<p class="muted">Na popularne ruchy rywali masz już teorię.</p>');
  }
  $('wCover').innerHTML = cov;
  $('wResults').innerHTML = w.results.length ? w.results.map(r => `<div class="wk"><div><span class="wl">${esc(r.line)}</span>: ocena ${fmtEval(r.eval_cp)}, a wynik ${r.score}% w ${r.games} partiach (${r.lost.toFixed(1)} pkt mniej, niż daje ocena).</div>
      <div class="row wrap">${btn('games', r.path, '', 'Zobacz partie')}${btn('drill', r.path, '', 'Trenuj dalej')}</div></div>`).join('')
    : '<p class="muted">Brak linii z dobrą oceną i słabym wynikiem.</p>';
  if (w.has_token && (w.progress.state === 'running' || w.coverage_missing) && !w.lichess_error) weakPoll = setTimeout(loadWeak, 4000);
}
function showWeak(on) {
  $('wPanel').hidden = !on; $('oPanel').hidden = on;
  $('wW').classList.toggle('on', O.color === 'w'); $('wB').classList.toggle('on', O.color === 'b');
  if (on) { $('wRepairs').innerHTML = $('wCover').innerHTML = $('wResults').innerHTML = '<p class="muted">Liczę…</p>'; loadWeak(); }
  else clearTimeout(weakPoll);
}
$('oWeak').onclick = () => showWeak(true);
$('wBack').onclick = () => showWeak(false);
$('wPanel').onclick = async e => {
  const b = e.target.closest('[data-act]'); if (!b) return;
  const path = b.dataset.path ? b.dataset.path.split(' ').filter(Boolean) : [];
  if (b.dataset.act === 'keep' || b.dataset.act === 'unkeep') {
    await api('/api/openings/choice', { color: O.color, path: path.join(' '), uci: b.dataset.act === 'keep' ? b.dataset.uci : null });
    return loadWeak();
  }
  showWeak(false);
  O.path = path;
  if (b.dataset.act === 'drill') return drillStart(path);
  await loadOpening();
  if (b.dataset.act === 'games') { $('oGames').open = true; loadGames(); $('oGames').scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
};
$('oCrumbs').onclick = e => { const a = e.target.closest('a[data-i]'); if (!a) return; e.preventDefault(); O.path = O.path.slice(0, +a.dataset.i); loadOpening(); };
$('oBack').onclick = () => { if (O.path.length) { O.path.pop(); loadOpening(); } };
$('oStart').onclick = () => { O.path = []; loadOpening(); };
const colorChanged = () => { if ($('oDevBox').open) loadDeviations(); if ($('oGapBox').open) loadGaps(); };
$('oW').onclick = () => { if (O.color !== 'w') { O.color = 'w'; O.path = []; loadOpening(); colorChanged(); } };
$('oB').onclick = () => { if (O.color !== 'b') { O.color = 'b'; O.path = []; loadOpening(); colorChanged(); } };
$('wW').onclick = () => { O.color = 'w'; O.path = []; $('wW').classList.add('on'); $('wB').classList.remove('on'); loadWeak(); };
$('wB').onclick = () => { O.color = 'b'; O.path = []; $('wB').classList.add('on'); $('wW').classList.remove('on'); loadWeak(); };
$('oSpeed').onchange = () => { O.speed = $('oSpeed').value; loadOpening(); };
$('oRare').onclick = () => { O.rare = !O.rare; drawOpening(); };
// deviations from theory in recent games, and the positions that cost the most points (loaded when opened)
const sansLine = (sans, from = 0) => sans.map((s, i) => ((from + i) % 2 === 0 ? `${(from + i) / 2 + 1}.` : (i === 0 ? `${Math.ceil((from + i) / 2)}…` : '')) + s).join(' ');
function openPath(path, color) { O.color = color; O.path = path ? path.split(' ') : []; loadOpening(); $('oBoard').scrollIntoView({ behavior: 'smooth', block: 'center' }); }
function openLessonFrom(id) { L.pendingId = id; location.hash = 'samouczek'; }
async function loadDeviations() {
  $('oDev').innerHTML = '<p class="muted">Sprawdzam ostatnie partie…</p>';
  const r = await api(`/api/repertoire/deviations?color=${O.color}&limit=30`);
  const rows = r.games.filter(g => g.dev);
  $('oDev').innerHTML = `<p class="muted">${r.n} ostatnich partii ${O.color === 'w' ? 'białymi' : 'czarnymi'}: w ${r.n_dev} zszedłeś z teorii (linii z samouczka albo swojego repertuaru), w ${r.n_costly} kosztowało to ≥0,5 pionka` +
    (r.avg_cost != null ? `, średnio ${(r.avg_cost / 100).toFixed(2)}.` : '.') + ' Kliknij wiersz, żeby zobaczyć pozycję w drzewie.</p>' +
    (rows.length ? '<table class="otree"><tr><th>Partia</th><th>Ruch</th><th>Teoria</th><th class="n">koszt</th><th></th></tr>' + rows.map(g => {
      const d = g.dev, bad = d.cost >= 50;
      return `<tr class="click" data-path="${esc(d.path)}"><td>${dateOf(g.end_time)} · ${esc(g.opp_name || '')}</td><td>${d.move_no}${d.ply % 2 ? '…' : '.'} <b>${esc(d.played_san)}</b></td>
        <td>${esc(d.expected_san)} <span class="muted">(${d.source === 'lesson' ? 'samouczek' : 'repertuar'})</span></td>
        <td class="n ${bad ? 'worse' : ''}">${d.cost ? '−' + (d.cost / 100).toFixed(2) : '0'}</td>
        <td>${d.lesson_id ? `<button class="linkish" data-les="${esc(d.lesson_id)}" title="${esc(d.lesson_name)}">lekcja</button>` : ''}</td></tr>`;
    }).join('') + '</table>' : '<p>Wszystkie sprawdzone partie szły zgodnie z teorią. 👍</p>');
  $('oDev').querySelectorAll('tr.click').forEach(tr => tr.onclick = e => { if (e.target.dataset.les) return openLessonFrom(e.target.dataset.les); openPath(tr.dataset.path, O.color); });
}
async function loadGaps() {
  $('oGap').innerHTML = '<p class="muted">Liczę (Stockfish sprawdza każdą pozycję, za pierwszym razem do pół minuty)…</p>';
  const r = await api(`/api/repertoire/gaps?color=${O.color}`);
  $('oGap').innerHTML = r.gaps.length ? '<p class="muted">Pozycje (twój ruch), w których tracisz najwięcej punktów względem 50%. Stockfish mówi, czy winny jest twój zwykły ruch.</p>' + r.gaps.map(g => `
    <div class="gap click" data-path="${esc(g.path)}">
      <div class="row between"><b>${esc(sansLine(g.sans)) || 'Pozycja startowa'}</b><span class="worse">−${g.lost} pkt</span></div>
      <div class="muted">${g.games} ${gamesWord(g.games)}, wynik ${g.score}%. Grasz zwykle <b>${esc(g.main_san)}</b> (${g.main_games}×).</div>
      <div>${g.repair ? `<span class="pill" style="background:var(--bad)">poprawka</span> Stockfish: <b>${esc(g.best_san)}</b> zamiast ${esc(g.main_san)}, różnica ${(g.loss / 100).toFixed(2)}.`
        : `<span class="pill" style="background:var(--ok)">ruch OK</span> ${esc(g.main_san)} jest w porządku (ocena ${fmtEval(g.main_cp)}). Punkty uciekają później, w grze środkowej.`}
      ${g.lesson_id ? ` <button class="linkish" data-les="${esc(g.lesson_id)}">lekcja: ${esc(g.lesson_name)}</button>` : ''}</div>
    </div>`).join('') : '<p class="muted">Brak pozycji z wyraźną stratą punktów (min. 4 partie).</p>';
  $('oGap').querySelectorAll('.gap').forEach(el => el.onclick = e => { if (e.target.dataset.les) return openLessonFrom(e.target.dataset.les); openPath(el.dataset.path, O.color); });
}
$('oDevBox').ontoggle = () => { if ($('oDevBox').open) loadDeviations(); };
$('oGapBox').ontoggle = () => { if ($('oGapBox').open) loadGaps(); };
document.addEventListener('keydown', e => {
  if (location.hash !== '#debiuty' || D.on || e.target.closest('input,select,textarea')) return;
  if (e.key === 'ArrowLeft') $('oBack').click();
});

/* ---------------- opening drill ---------------- */
const D = { on: false, start: [], path: [], first: true, busy: false, clean: 0, moves: 0, seq: 0, due: false, card: null };
// "due only": jump straight to positions whose opening card is due; one answer per card, then the next card
async function dueNext(fromPlan) {
  const r = await api(`/api/drill/due?skip=${encodeURIComponent(D.card ? D.card.id : '')}`);
  if (!r.card) {
    D.due = false; D.card = null;
    if (fromPlan || D.on) {  // nothing (more) due: carry on with a normal drill from the start position
      drillStart([]);
      $('dMsg').innerHTML = '<span class="muted small">Nic więcej nie czeka na powtórkę. Zwykły trening od pozycji startowej.</span>';
    }
    return;
  }
  D.due = true; D.card = r.card;
  if (O.color !== r.card.color) { O.color = r.card.color; O.path = []; }
  drillStart(r.card.path.split(' ').filter(Boolean));
  $('dMsg').innerHTML = `<span class="muted small">Do powtórki: ${r.due}. Pozycja z linii ${esc(r.card.san || '')}</span>`;
}
const chessAt = path => { const ch = new Chess(); for (const u of path) ch.move(moveObj(u)); return ch; };
const myColor = () => O.color;
function drillBoard(lastUci, movable) {
  const ch = chessAt(D.path);
  O.cg.set({ fen: ch.fen(), orientation: colorName(O.color), turnColor: colorName(ch.turn()), lastMove: lastUci ? sqs(lastUci) : undefined, check: ch.inCheck(),
    movable: movable ? { color: colorName(ch.turn()), dests: dests(ch), events: { after: onDrillMove } } : { color: undefined, dests: new Map() } });
  O.cg.setAutoShapes([]);
}
function drillLine() {
  const ch = new Chess(), sans = [];
  for (const u of D.path) sans.push(ch.move(moveObj(u)).san);
  $('dLine').textContent = sans.map((s, i) => (i % 2 === 0 ? `${i / 2 + 1}. ` : '') + s).join(' ') || 'Pozycja startowa';
}
function drillStart(from) {
  $('dTag').textContent = D.due ? 'Powtórka debiutu' : 'Trening debiutu';
  D.on = true; D.start = [...from]; D.path = [...from]; D.clean = 0; D.moves = 0; D.seq++;
  $('dMsg').textContent = ''; $('dStage').textContent = '…';
  $('oPanel').hidden = true; $('dPanel').hidden = false;
  drillStep();
}
function drillExit() {
  D.on = false; D.seq++; D.due = false; D.card = null;
  $('oPanel').hidden = false; $('dPanel').hidden = true;
  loadOpening();
}
async function drillStep() {
  const seq = D.seq, ch = chessAt(D.path), q = `color=${O.color}&path=${encodeURIComponent(D.path.join(' '))}`;
  drillLine();
  $('dShow').hidden = true;
  if (ch.turn() === myColor()) {
    const r = await api(`/api/drill/rep?${q}`);
    if (seq !== D.seq) return;
    if (!r.rep) return drillEnd('Tu kończy się przygotowanie: brak Twoich partii, a ruchów Stockfisha było już dość.');
    return drillWait(r.source);
  }
  $('dStage').textContent = 'Ruch rywala…'; drillBoard(D.path[D.path.length - 1], false);
  const [o] = await Promise.all([api(`/api/drill/opp?${q}`), new Promise(r => setTimeout(r, 450))]);
  if (seq !== D.seq) return;
  if (o.uci) {
    D.path.push(o.uci); drillBoard(o.uci, false); drillLine();
    $('dMsg').innerHTML = `Rywal: <b>${esc(o.san)}</b> <span class="muted small">(${esc(o.source)})</span>` + (o.opening ? `<br><span class="muted small">${esc(o.opening)}</span>` : '');
  }
  if (o.end) return drillEnd(o.end + (o.suggest_san ? ` Stockfish poleca tu <b>${esc(o.suggest_san)}</b>.` : ''), true);
  drillWait(o.rep_source);
}
function drillWait(source) {
  D.first = true; D.busy = false;
  $('dStage').textContent = source === 'engine' ? 'Twój ruch (nowa teoria)' : 'Twój ruch'; $('dShow').hidden = false;
  if (source === 'engine') $('dMsg').innerHTML += '<br><span class="small">Tu kończą się Twoje partie: znajdź ruch Stockfisha albo kliknij „Pokaż ruch” i zapamiętaj go.</span>';
  drillBoard(D.path[D.path.length - 1], true);
}
async function drillAnswer(uci) {
  const seq = D.seq;
  D.busy = true;
  const r = await api('/api/drill/answer', { color: O.color, path: D.path.join(' '), uci, first: D.first });
  if (seq !== D.seq) return null;
  return r;
}
async function onDrillMove(orig, dest) {
  if (D.busy) return;
  const ch = chessAt(D.path), uci = orig + dest + promoFor(ch, orig, dest);
  $('dMsg').textContent = 'Sprawdzam…';
  const counted = D.first;
  const r = await drillAnswer(uci);
  if (!r) return;
  let planMsg = '';
  if (counted && r.result !== 'invalid' && planMode && T) { T.done.openings++; if (T.done.openings === T.goal.openings) planMsg = planDoneMsg('debiutów'); }
  const at = D.path.join(' ');
  const fix = r.fix ? `<br><span class="small">Uwaga: w partiach grałeś tu <b>${esc(r.was_san)}</b> (ocena ${fmtEval(r.was_delta)}). To poprawka Stockfisha.</span> ${keepBtn(at, r)}` : '';
  if (r.result === 'ok') {
    D.moves++; if (D.first) D.clean++;
    D.path.push(uci);
    $('dStage').textContent = 'Dobrze!'; $('dShow').hidden = true;
    $('dMsg').innerHTML = `<b class="ok">✓ ${esc(r.san)}</b>` + (r.source === 'engine' ? ' <span class="small muted">(ruch Stockfisha, nowa teoria)</span>' : '') + fix + planMsg;
    drillBoard(uci, false); drillLine();
    const seq = D.seq;
    if (planMsg && planNext() !== 'debiuty') return drillEnd('', true);  // plan step done: stop here, Max moves on
    setTimeout(() => { if (seq === D.seq) (D.due ? dueNext() : drillStep()); }, r.fix ? 2500 : D.due ? 900 : 500);
    return;
  }
  D.first = false; D.busy = false;
  if (r.result === 'alt') $('dMsg').innerHTML = `<b>${esc(r.san)}</b> też jest dobre, ale to nie Twój ruch w tej pozycji. Spróbuj swojego.`;
  else if (r.result === 'wrong') $('dMsg').innerHTML = `<b class="bad">✗ ${esc(r.san)}</b>: ocena spada o ${(r.loss / 100).toFixed(1)}` + (r.punish_san ? `, rywal odpowiada <b>${esc(r.punish_san)}</b>` : '') + '. Spróbuj jeszcze raz.';
  else $('dMsg').textContent = 'Nie udało się sprawdzić ruchu.';
  if (planMsg) $('dMsg').innerHTML += planMsg;
  drillBoard(D.path[D.path.length - 1], true);
}
$('dShow').onclick = async () => {
  if (D.busy) return;
  const r = await drillAnswer('');
  if (!r || !r.expected_uci) return;
  D.first = false; D.busy = false;
  const fix = r.fix ? ` W partiach grałeś <b>${esc(r.was_san)}</b> (${fmtEval(r.was_delta)}), to poprawka Stockfisha. ${keepBtn(D.path.join(' '), r)}` : '';
  $('dMsg').innerHTML = `Twój ruch: <b>${esc(r.expected_san)}</b>. Zagraj go.${r.source === 'engine' ? ' <span class="small muted">(ruch Stockfisha, nowa teoria)</span>' : ''}${fix}`;
  O.cg.setAutoShapes([{ orig: r.expected_uci.slice(0, 2), dest: r.expected_uci.slice(2, 4), brush: 'green' }]);
};
function drillEnd(text, keepMsg) {
  D.busy = true; $('dShow').hidden = true;
  drillBoard(D.path[D.path.length - 1], false);
  $('dStage').textContent = 'Koniec linii';
  const score = D.moves ? `<br><b>${D.clean}/${D.moves}</b> ruchów bez błędu.` : '';
  $('dMsg').innerHTML = (keepMsg ? $('dMsg').innerHTML + '<br>' : '') + text + score;
}
// "I keep my move": Max's choice beats Stockfish's repair in this position from now on
const keepBtn = (path, r) => `<button class="linkish" data-keep="${esc(path)}" data-uci="${esc(r.was_uci || '')}">Zostaję przy ${esc(r.was_san)}</button>`;
$('dMsg').onclick = async e => {
  const b = e.target.closest('[data-keep]'); if (!b || !b.dataset.uci) return;
  await api('/api/openings/choice', { color: O.color, path: b.dataset.keep, uci: b.dataset.uci });
  b.outerHTML = `<b>Zapisane: tu trenujesz ${esc(b.textContent.replace('Zostaję przy ', ''))}.</b>`;
  if (D.path.join(' ') === b.dataset.keep && !D.busy) drillStep();  // still on that position: ask for the kept move
};
$('oDrill').onclick = () => { D.due = false; D.card = null; drillStart(O.path); };
$('oDueBtn').onclick = () => dueNext();
$('dAgain').onclick = () => D.due ? dueNext() : drillStart(D.start);
$('dExit').onclick = drillExit;

/* ---------------- puzzles ---------------- */
const P = { cur: null, ch: null, tries: 0, done: false, cg: null, idx: 0, live: false, expected: null, busy: false };
P.cg = Chessground($('pBoard'), { movable: { free: false, showDests: true }, draggable: { showGhost: true }, animation: { duration: 200 } });
const userMoves = p => Math.ceil(p.line.length / 2);
async function nextPuzzle(forceId) {
  const skip = P.cur ? P.cur.id : '';
  const kind = $('pKind').value;
  const p = forceId ? await api(`/api/puzzle/${encodeURIComponent(forceId)}`) : await api(`/api/puzzle/next?skip=${encodeURIComponent(skip)}&kind=${kind}`);
  if (!p) { $('pTurn').textContent = 'Brak zadań'; return; }
  p.line = p.line && p.line.length ? p.line : [p.best_uci];
  P.t0 = Date.now();
  P.cur = p; P.ch = new Chess(p.fen); P.tries = 0; P.done = false; P.idx = 0; P.live = false; P.expected = p.line[0]; P.busy = false;
  const side = P.ch.turn();
  P.cg.set({ fen: p.fen, orientation: colorName(side), turnColor: colorName(side), lastMove: undefined, check: P.ch.inCheck(),
    movable: { color: colorName(side), dests: dests(P.ch), events: { after: onPuzzleMove } }, highlight: { custom: new Map() } });
  P.cg.setAutoShapes([]);
  $('pTag').textContent = p.kind === 'punish' ? 'Ukarz błąd rywala' : 'Nie podstaw';
  $('pTurn').textContent = (side === 'w' ? 'Białe' : 'Czarne') + ' grają';
  const g = p.game || {};
  $('pMeta').textContent = `${tcName(g.tc)} · ${dateOf(g.end_time)} · vs ${g.opp_name || '?'} (${g.opp_rating || '?'})` + (p.extra ? ' · dodatkowe (nic nie czeka na powtórkę)' : '');
  $('pMsg').textContent = 'Znajdź najlepszy ruch.';  // never reveal how long the combination is
  $('pEx').hidden = true; $('pPlay').hidden = true;
  $('pBox').textContent = p.seen ? `Widziane ${p.seen}×, poprawnie ${p.correct}×.` : 'Nowe zadanie.';
}
function applyMove(uci) {
  const mv = P.ch.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] || 'q' });
  P.cg.set({ fen: P.ch.fen(), lastMove: [uci.slice(0, 2), uci.slice(2, 4)], check: P.ch.inCheck(), turnColor: colorName(P.ch.turn()) });
  return mv;
}
function userTurn() {
  P.busy = false;
  // turnColor must be reset too: after a rejected move chessground still thinks it is the opponent's turn
  P.cg.set({ turnColor: colorName(P.ch.turn()), movable: { color: colorName(P.ch.turn()), dests: dests(P.ch) }, highlight: { custom: new Map() } });
}
async function onPuzzleMove(orig, dest) {
  if (P.done || P.busy) return;
  P.busy = true;
  P.cg.set({ movable: { color: undefined } });
  const piece = P.ch.get(orig);
  const promo = piece && piece.type === 'p' && (dest[1] === '8' || dest[1] === '1') ? 'q' : '';
  const uci = orig + dest + promo;
  const step = Math.floor(P.idx / 2) + 1, total = userMoves(P.cur);
  let reply = null, next = null, ok = uci.slice(0, 4) === P.expected.slice(0, 4);
  if (ok && !P.live) {
    reply = P.cur.line[P.idx + 1] || null; next = P.cur.line[P.idx + 2] || null;
  } else {
    $('pMsg').textContent = 'Sprawdzam ruch…';
    const r = await api('/api/puzzle/check', { fen: P.ch.fen(), uci, expected: P.expected });
    if (r.ok) { ok = true; P.live = true; reply = r.reply || null; next = r.next || null; }
  }
  if (!ok) {
    P.tries++;
    $('pMsg').innerHTML = '<b class="bad">Nie ten ruch.</b> Spróbuj jeszcze raz.';
    P.cg.set({ highlight: { custom: new Map([[orig, 'wrong'], [dest, 'wrong']]) } });
    setTimeout(() => { if (!P.done) { P.cg.set({ fen: P.ch.fen() }); userTurn(); } }, 450);
    return;
  }
  applyMove(uci.slice(0, 4) + (P.expected.length === 5 && uci.slice(0, 4) === P.expected.slice(0, 4) ? P.expected[4] : promo));
  P.cg.set({ movable: { color: undefined }, highlight: { custom: new Map([[dest, 'good']]) } });
  const finished = step >= total || !reply || P.ch.isGameOver();
  if (finished) {
    $('pMsg').innerHTML = '<b class="ok">Dobrze!</b> Zadanie rozwiązane.' + (P.tries ? ` (z ${P.tries} ${P.tries === 1 ? 'błędem' : 'błędami'})` : '');
    return finishPuzzle(P.tries === 0);
  }
  $('pMsg').innerHTML = `<b class="ok">Dobrze!</b> Rywal odpowiada…`;
  setTimeout(() => {
    applyMove(reply);
    P.idx += 2; P.expected = next || P.expected;
    if (!next) { $('pMsg').innerHTML = '<b class="ok">Dobrze!</b>'; return finishPuzzle(P.tries === 0); }
    $('pMsg').textContent = 'Dobrze. Twój ruch.';
    userTurn();
  }, 500);
}
async function finishPuzzle(ok) {
  P.done = true; P.busy = false;
  P.cg.set({ movable: { color: undefined } });
  const r = await api(`/api/puzzle/${encodeURIComponent(P.cur.id)}/answer`, { ok, ms: Date.now() - P.t0 });
  const ex = $('pEx'); ex.innerHTML = '';
  for (const t of P.cur.ex) { const q = document.createElement('p'); q.textContent = t; ex.appendChild(q); }
  if (P.cur.line.length > 1) { const q = document.createElement('p'); q.innerHTML = 'Cała kombinacja: <code></code>'; q.querySelector('code').textContent = P.cur.line_san; ex.appendChild(q); }
  const l = document.createElement('p'); l.innerHTML = 'Linia silnika: <code></code>'; l.querySelector('code').textContent = P.cur.pv; ex.appendChild(l);
  if (P.cur.game && /^https:\/\//.test(P.cur.game.link || '')) {
    const a = document.createElement('a'); a.href = P.cur.game.link; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'Otwórz partię na chess.com'; ex.appendChild(a);
  }
  ex.hidden = false; $('pPlay').hidden = false;
  $('pBox').textContent = ok ? `Następna powtórka: ${r.due}.` : 'Wróci jeszcze dziś, a potem w kolejnych dniach.';
  const h = await api(`/api/puzzle/${encodeURIComponent(P.cur.id)}/history`);
  if (h.length) $('pBox').textContent += ' Historia: ' + h.map(x => (x.ok ? '✓' : '✗') + (x.ms ? ` ${Math.round(x.ms / 1000)}s` : '')).join(' · ');
  if (planMode && T) { T.done.puzzles++; if (T.done.puzzles === T.goal.puzzles) $('pMsg').innerHTML += planDoneMsg('zadań'); }
}
$('pHint').onclick = () => {
  if (P.done || !P.cur) return;
  const h = P.cur.ex.filter(x => !x.startsWith('Rozwiązanie') && !x.startsWith('W partii'));
  $('pMsg').textContent = h.length ? h.join(' ') : 'Sprawdź wszystkie szachy, bicia i ataki.';
  const from = P.expected.slice(0, 2);
  P.cg.set({ highlight: { custom: new Map([[from, 'good']]) } });
  P.tries = Math.max(P.tries, 1); // a hint means it no longer counts as solved cleanly
};
$('pShow').onclick = async () => {
  if (P.done || !P.cur || P.busy) return;
  P.busy = true; P.cg.set({ movable: { color: undefined } });
  const rest = P.live ? [P.expected] : P.cur.line.slice(P.idx);
  $('pMsg').textContent = 'Rozwiązanie:';
  for (const m of rest) { applyMove(m); await new Promise(r => setTimeout(r, 550)); }
  finishPuzzle(false);
};
$('pNext').onclick = () => {
  if (planMode) { const n = planNext(); if (n && n !== 'zadania') { location.hash = n; return; } }
  nextPuzzle();
};
$('pKind').onchange = () => { P.cur = null; nextPuzzle(); };
$('pPlay').onclick = () => { startGame({ fen: P.cur.fen, free: true, title: 'Trening z pozycji zadania', meta: 'Grasz dalej z pozycji zadania przeciw Stockfishowi. Wynik się nie zapisuje.' }); location.hash = 'dogrywka'; };

/* ---------------- middlegame plans ---------------- */
const PL = { cur: null, done: false, busy: false, shapes: [], seq: 0 };
PL.cg = Chessground($('plBoard'), { movable: { free: false, showDests: true }, draggable: { showGhost: true }, animation: { duration: 250 } });
const evalTxt = cp => Math.abs(cp) >= 9000 ? (cp > 0 ? 'mat' : 'mat dla rywala') : (cp >= 0 ? '+' : '−') + (Math.abs(cp) / 100).toFixed(2);
async function nextPlan() {
  const p = await api(`/api/plan/next?skip=${encodeURIComponent(PL.cur ? PL.cur.id : '')}`);
  PL.seq++; PL.shapes = []; PL.cg.setAutoShapes([]);
  if (!p || p.empty) {
    PL.cur = null; $('plStage').textContent = 'Brak pozycji';
    $('plMsg').textContent = p && p.games ? `Pozycje do planowania powstają w tle podczas synchronizacji (sprawdzone ${p.mined} z ${p.games} partii).` : 'Najpierw zsynchronizuj partie z chess.com.';
    return;
  }
  PL.cur = p; PL.done = false; PL.busy = false; PL.ch = new Chess(p.fen);
  const side = PL.ch.turn(), g = p.game || {};
  PL.cg.set({ fen: p.fen, orientation: colorName(side), turnColor: colorName(side), lastMove: undefined, check: false,
    movable: { color: colorName(side), dests: dests(PL.ch), events: { after: onPlanMove } } });
  $('plStage').textContent = `${side === 'w' ? 'Białe' : 'Czarne'} grają: jaki jest dobry plan?`;
  $('plMeta').textContent = `${tcName(g.tc)} · ${dateOf(g.end_time)} · vs ${g.opp_name || '?'} · ruch ${Math.floor(p.ply / 2) + 1}` + (p.extra ? ' · dodatkowa (nic nie czeka na powtórkę)' : '');
  $('plMsg').textContent = 'Pozycja jest spokojna. Pomyśl o planie i zagraj ruch.';
  $('plEx').hidden = true; $('plPlan').hidden = true;
  $('plBox').textContent = p.seen ? `Widziana ${p.seen}×, dobrze ${p.correct}×.` : 'Nowa pozycja.';
}
async function onPlanMove(orig, dest) {
  if (PL.done || PL.busy || !PL.cur) return;
  PL.busy = true; PL.cg.set({ movable: { color: undefined } });
  const uci = orig + dest + promoFor(PL.ch, orig, dest), seq = PL.seq;
  $('plMsg').textContent = 'Stockfish sprawdza…';
  const r = await api(`/api/plan/${encodeURIComponent(PL.cur.id)}/check`, { uci });
  if (seq !== PL.seq) return;
  if (r.result === 'invalid') { PL.busy = false; PL.cg.set({ fen: PL.ch.fen(), turnColor: colorName(PL.ch.turn()), movable: { color: colorName(PL.ch.turn()), dests: dests(PL.ch) } }); return; }
  PL.done = true; PL.busy = false;
  const ok = r.result === 'good', p = PL.cur, best = p.cands[0];
  $('plMsg').innerHTML = ok ? `<b class="ok">Dobry ruch: ${esc(r.san)}</b> (${evalTxt(r.cp)}, najlepszy ${evalTxt(best.cp)}).`
    : `<b class="bad">${esc(r.san)} jest słabszy</b>: ${evalTxt(r.cp)}, czyli ok. ${(r.loss / 100).toFixed(2)} gorzej niż najlepszy ruch.` + (r.game_move ? ' To ten sam ruch co w partii.' : '');
  const a = await api(`/api/plan/${encodeURIComponent(p.id)}/answer`, { ok });
  const rows = p.cands.map((c, i) => `<tr><td>${i + 1}.</td><td><b>${esc(c.san)}</b></td><td class="n">${evalTxt(c.cp)}</td></tr>`).join('');
  $('plEx').innerHTML = `<p>Najlepsze ruchy według Stockfisha:</p><table>${rows}<tr><td></td><td>W partii: ${esc(p.played_san)}</td><td class="n">${evalTxt(p.played_cp)}</td></tr></table>
    <p class="small">Plan silnika (główny wariant): <code>${esc(best.pv_san)}</code></p>` + (p.game && /^https:\/\//.test(p.game.link || '') ? `<a href="${esc(p.game.link)}" target="_blank" rel="noopener">Partia na chess.com</a>` : '');
  $('plEx').hidden = false; $('plPlan').hidden = false;
  $('plBox').textContent = ok ? `Następna powtórka: ${a.due}.` : 'Wróci jeszcze dziś.';
  // arrows: the best move (green) and the game move if different (red)
  PL.shapes = [{ orig: best.uci.slice(0, 2), dest: best.uci.slice(2, 4), brush: 'green' }];
  if (p.played_uci !== best.uci) PL.shapes.push({ orig: p.played_uci.slice(0, 2), dest: p.played_uci.slice(2, 4), brush: 'red' });
  PL.cg.set({ fen: p.fen, lastMove: undefined }); PL.cg.setAutoShapes(PL.shapes);
}
// play the engine's main line on the board; your moves get green arrows, the opponent's grey
$('plPlan').onclick = async () => {
  const p = PL.cur; if (!p) return;
  const seq = ++PL.seq, ch = new Chess(p.fen), line = p.cands[0].pv, me = ch.turn();
  PL.cg.set({ fen: p.fen, lastMove: undefined }); PL.cg.setAutoShapes([]);
  for (const u of line) {
    await new Promise(r => setTimeout(r, 900));
    if (seq !== PL.seq) return;
    const mover = ch.turn(), mv = ch.move(moveObj(u));
    if (!mv) break;
    PL.cg.set({ fen: ch.fen(), lastMove: sqs(u), check: ch.inCheck() });
    PL.shapes = [{ orig: u.slice(0, 2), dest: u.slice(2, 4), brush: mover === me ? 'green' : 'paleGrey' }];
    PL.cg.setAutoShapes(PL.shapes);
  }
};
$('plNext').onclick = () => nextPlan();

/* ---------------- threats: "Co grozi rywal?" ---------------- */
// Step 1: show the opponent's threat by moving his piece. Step 2: play a move that deals with it.
const TT = { cur: null, stage: null, threat: null, shapes: [], spotTries: 0, defTries: 0, shownThreat: false, busy: false, t0: 0, me: 'w' };
TT.cg = Chessground($('tBoard'), { movable: { free: false, showDests: true }, draggable: { showGhost: true }, animation: { duration: 200 } });
// the same position with the opponent to move, as if you passed: his legal moves are what he can threaten
const passFen = fen => { const f = fen.split(' '); f[1] = f[1] === 'w' ? 'b' : 'w'; f[3] = '-'; return f.join(' '); };
const sqs = uci => [uci.slice(0, 2), uci.slice(2, 4)];
const promoFor = (ch, orig, dest) => { const p = ch.get(orig); return p && p.type === 'p' && (dest[1] === '8' || dest[1] === '1') ? 'q' : ''; };
const moveObj = uci => ({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] || undefined });
const arrow = (uci, brush) => ({ orig: uci.slice(0, 2), dest: uci.slice(2, 4), brush });
const setShapes = shapes => { TT.shapes = shapes; TT.cg.setAutoShapes(shapes); };

async function nextThreat(forceId) {
  const t = forceId ? await api(`/api/threat/${encodeURIComponent(forceId)}`)
    : await api(`/api/threat/next?skip=${encodeURIComponent(TT.cur ? TT.cur.id : '')}`);
  if (!t) { threatWait(); return; }
  Object.assign(TT, { cur: t, threat: null, spotTries: 0, defTries: 0, shownThreat: false, busy: false, t0: Date.now() });
  TT.me = new Chess(t.fen).turn();
  const g = t.game || {};
  $('tMeta').textContent = `${tcName(g.tc)} · ${dateOf(g.end_time)} · vs ${g.opp_name || '?'} (${g.opp_rating || '?'})` + (t.extra ? ' · dodatkowe (nic nie czeka na powtórkę)' : '');
  $('tEx').hidden = true;
  $('tBox').textContent = t.seen ? `Widziane ${t.seen}×, poprawnie ${t.correct}×.` : 'Nowe zadanie.';
  spotStage();
}
// no other task yet: show how far the background mining is and load a task as soon as one appears
let threatPoll = null;
async function threatWait() {
  clearTimeout(threatPoll); threatPoll = null;
  if (location.hash.slice(1) !== 'grozby') return;  // re-entering the tab starts it again
  const s = await api('/api/threat/progress');
  if (s.found > (TT.cur ? 1 : 0)) { nextThreat(); return; }  // the current task is skipped, so it needs another one
  const busy = !['idle', 'error'].includes(s.state);
  if (!TT.cur) { $('tStage').textContent = busy ? 'Szukam zadań…' : 'Brak zadań'; $('tShow').hidden = true; $('tEx').hidden = true; $('tMeta').textContent = ''; $('tBox').textContent = ''; }
  $('tMsg').textContent = (TT.cur ? 'To było jedyne zadanie. ' : '') + (busy
    ? `Przeglądam Twoje partie w poszukiwaniu przeoczonych groźb: ${s.mined}/${s.games}. Nowe zadanie pojawi się tu samo.`
    : s.mined < s.games
      ? `Przejrzano ${s.mined}/${s.games} partii. Resztę przejrzę przy następnej synchronizacji (Dziś → Pobierz nowe partie).`
      : 'Nowe zadania pojawią się po kolejnych partiach.');
  if (busy) threatPoll = setTimeout(threatWait, 4000);
}
function spotStage() {
  const t = TT.cur; TT.stage = 'spot'; TT.busy = false;
  const opp = new Chess(passFen(t.fen));
  // turnColor = opponent, otherwise chessground would treat his moves as premoves
  TT.cg.set({ fen: t.fen, orientation: colorName(TT.me), turnColor: colorName(opp.turn()), lastMove: t.prev_uci ? sqs(t.prev_uci) : undefined, check: false,
    movable: { color: colorName(opp.turn()), dests: dests(opp), events: { after: onThreatMove } }, highlight: { custom: new Map() } });
  setShapes([]);
  $('tStage').textContent = 'Krok 1: co grozi rywal?';
  $('tMsg').textContent = (t.prev_san ? `Rywal zagrał ${t.prev_san}. ` : '') + 'Pokaż ruch, który chce teraz wykonać: przesuń jego bierkę.';
  $('tShow').textContent = 'Pokaż groźbę'; $('tShow').hidden = false;
}
function defendStage(praise) {
  const t = TT.cur; TT.stage = 'defend'; TT.busy = false;
  const ch = new Chess(t.fen);
  TT.cg.set({ fen: t.fen, turnColor: colorName(TT.me), lastMove: t.prev_uci ? sqs(t.prev_uci) : undefined, check: ch.inCheck(),
    movable: { color: colorName(TT.me), dests: dests(ch), events: { after: onThreatMove } }, highlight: { custom: new Map() } });
  setShapes([arrow(TT.threat.uci, 'red')]);
  $('tStage').textContent = 'Krok 2: twój ruch';
  $('tMsg').innerHTML = (praise ? '<b class="ok">Tak!</b> ' : '') + `Rywal grozi <b>${esc(TT.threat.san)}</b>. Teraz zagraj ruch, po którym ta groźba nie działa.`;
  $('tShow').textContent = 'Pokaż dobry ruch';
}
async function onThreatMove(orig, dest) {
  if (TT.busy || TT.stage === 'done') return;
  TT.busy = true; TT.cg.set({ movable: { color: undefined } });
  const t = TT.cur;
  if (TT.stage === 'spot') {
    const opp = new Chess(passFen(t.fen));
    const uci = orig + dest + promoFor(opp, orig, dest);
    let ok = t.threats.some(m => m.slice(0, 4) === uci.slice(0, 4));
    if (!ok) { $('tMsg').textContent = 'Sprawdzam…'; ok = (await api('/api/threat/check', { stage: 'spot', fen: t.fen, uci, expected: t.threat_uci })).ok; }
    if (!ok) {
      TT.spotTries++;
      $('tMsg').innerHTML = '<b class="bad">To nie jest groźba.</b> Ten ruch nic rywalowi nie daje. Sprawdź jego bicia, szachy i ataki na twoje bierki.';
      TT.cg.set({ highlight: { custom: new Map([[orig, 'wrong'], [dest, 'wrong']]) } });
      setTimeout(() => { if (TT.cur === t && TT.stage === 'spot') { const m = $('tMsg').innerHTML; spotStage(); $('tMsg').innerHTML = m; } }, 700);
      return;
    }
    TT.threat = { uci, san: opp.move(moveObj(uci)).san };
    return defendStage(true);
  }
  // defend
  const ch = new Chess(t.fen);
  const uci = orig + dest + promoFor(ch, orig, dest);
  let ok = t.defenses.some(m => m.slice(0, 4) === uci.slice(0, 4)), r = null;
  if (!ok) { $('tMsg').textContent = 'Sprawdzam…'; r = await api('/api/threat/check', { stage: 'defend', fen: t.fen, uci, expected: t.best_uci }); ok = r.ok; }
  ch.move(moveObj(uci));
  if (!ok) {
    TT.defTries++;
    let msg = '<b class="bad">Ten ruch nie wystarczy.</b>';
    if (r && r.reply) {
      msg += ` Rywal odpowiada <b>${esc(r.reply_san)}</b> (ocena: ${esc(r.eval)}).`;
      ch.move(moveObj(r.reply));
      setTimeout(() => { if (TT.cur === t && TT.stage === 'defend') TT.cg.set({ fen: ch.fen(), lastMove: sqs(r.reply), check: ch.inCheck() }); }, 450);
    }
    $('tMsg').innerHTML = msg + ' Spróbuj jeszcze raz.';
    setTimeout(() => { if (TT.cur === t && TT.stage === 'defend') { defendStage(false); $('tMsg').innerHTML = msg + ' Spróbuj jeszcze raz.'; } }, 2400);
    return;
  }
  TT.cg.set({ fen: ch.fen(), lastMove: [orig, dest], check: ch.inCheck(), highlight: { custom: new Map([[dest, 'good']]) } });
  const clean = !TT.spotTries && !TT.defTries && !TT.shownThreat;
  $('tMsg').innerHTML = '<b class="ok">Dobrze!</b> ' + (clean ? 'Groźba zauważona i odparta.' : 'Zadanie rozwiązane, ale nie za pierwszym razem.');
  finishThreat(clean);
}
async function finishThreat(ok) {
  const t = TT.cur;
  TT.stage = 'done'; TT.busy = false;
  TT.cg.set({ movable: { color: undefined } });
  $('tShow').hidden = true;
  const r = await api(`/api/threat/${encodeURIComponent(t.id)}/answer`,
    { ok, ms: Date.now() - TT.t0, detail: { spot_tries: TT.spotTries, def_tries: TT.defTries, shown_threat: TT.shownThreat } });
  const ex = $('tEx'); ex.innerHTML = '';
  for (const s of t.ex) { const q = document.createElement('p'); q.textContent = s; ex.appendChild(q); }
  if (t.game && /^https:\/\//.test(t.game.link || '')) {
    const a = document.createElement('a'); a.href = t.game.link; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'Otwórz partię na chess.com'; ex.appendChild(a);
  }
  ex.hidden = false;
  $('tBox').textContent = ok ? `Następna powtórka: ${r.due}.` : 'Wróci jeszcze dziś, a potem w kolejnych dniach.';
  const h = await api(`/api/threat/${encodeURIComponent(t.id)}/history`);
  if (h.length) $('tBox').textContent += ' Historia: ' + h.map(x => (x.ok ? '✓' : '✗') + (x.ms ? ` ${Math.round(x.ms / 1000)}s` : '')).join(' · ');
  if (planMode && T) { T.done.threats++; if (T.done.threats === T.goal.threats) $('tMsg').innerHTML += planDoneMsg('„Co grozi rywal?”'); }
}
$('tShow').onclick = () => {
  if (!TT.cur || TT.busy || TT.stage === 'done') return;
  const t = TT.cur;
  if (TT.stage === 'spot') {  // reveal the threat, then still practise the answer
    TT.shownThreat = true; TT.threat = { uci: t.threat_uci, san: t.threat_san };
    return defendStage(false);
  }
  TT.busy = true; TT.cg.set({ movable: { color: undefined } });
  const ch = new Chess(t.fen); ch.move(moveObj(t.best_uci));
  setShapes([arrow(t.best_uci, 'green')]);
  TT.cg.set({ fen: ch.fen(), lastMove: sqs(t.best_uci), check: ch.inCheck() });
  $('tMsg').innerHTML = `Dobry ruch: <b>${esc(t.best_san)}</b>.`;
  finishThreat(false);
};
$('tNext').onclick = () => {
  if (planMode) { const n = planNext(); if (n && n !== 'grozby') { location.hash = n; return; } }
  nextThreat();
};

/* ---------------- conversion (play vs engine) ---------------- */
const C = { cur: null, ch: null, me: 'w', over: false, good: 0, prevFen: null, clock: null, timer: null, free: false, startFen: null };
C.cg = Chessground($('cBoard'), { movable: { free: false, showDests: true }, animation: { duration: 200 } });
async function nextConv() {
  const c = await api(`/api/conversion/next?skip=${encodeURIComponent(C.cur ? C.cur.id : '')}`);
  if (!c) { $('cTitle').textContent = 'Brak pozycji do dogrania'; return; }
  const g = c.game || {};
  const how = { 'na czas': 'przegrałeś na czas', 'remis': 'skończyło się remisem', 'błąd': 'przegrałeś po błędzie' }[c.how_lost] || 'nie wygrałeś';
  startGame({ fen: c.fen, conv: c, title: `Dograj do wygranej (+${(c.eval_cp / 100).toFixed(1)})`,
    meta: `${tcName(g.tc)} · ${dateOf(g.end_time)} · vs ${g.opp_name || '?'}: w partii ${how}.` + (c.extra ? ' Dodatkowa pozycja.' : '') });
}
function startGame({ fen, conv = null, free = false, title, meta, eg = null }) {
  clearInterval(C.timer);
  C.cur = conv || C.cur; C.free = free; C.conv = conv; C.startFen = fen; C.eg = eg; C.myMoves = 0; C.seq = (C.seq || 0) + 1;
  C.ch = new Chess(fen); C.me = C.ch.turn(); C.over = false; C.good = 0; C.prevFen = null; C.moves = [];
  $('cTitle').textContent = title; $('cMeta').textContent = meta; $('cTag').textContent = eg ? `Końcówka · ${eg.goal_pl}` : free ? 'Trening swobodny' : 'Dograj wygraną';
  C.startDiff = matDiff(C.ch, C.ch.turn());
  $('cMsg').textContent = 'Twój ruch.'; $('cBest').hidden = true; $('cMoves').innerHTML = '';
  C.cg.set({ fen, orientation: colorName(C.me), turnColor: colorName(C.me), lastMove: undefined, check: C.ch.inCheck(),
    movable: { color: colorName(C.me), dests: dests(C.ch), events: { after: onConvMove } }, highlight: { custom: new Map() } });
  const tc = $('cTime').value;
  if (tc !== '0') { const [b, i] = tc.split('+').map(Number); C.clock = { left: b * 1000, inc: i * 1000, last: Date.now() }; $('cClock').hidden = false; tick(); C.timer = setInterval(tick, 200); }
  else { C.clock = null; $('cClock').hidden = true; }
  evalNow();
}
const PV = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
function matDiff(ch, me) { let d = 0; for (const row of ch.board()) for (const s of row) if (s) d += (s.color === me ? 1 : -1) * PV[s.type]; return d; }
// endgame tasks: Stockfish's eval (Max's view) decides; returns [won, message] when the task is over, else null
function egVerdict(e) {
  const cp = e.mate != null ? (e.mate > 0 ? 10000 : -10000) : e.cp, g = C.eg.goal;
  C.myMoves++;
  if (g === 'draw') {
    if (cp < -300) return [false, 'Pozycja jest już przegrana: remis przepadł.'];
    if (C.myMoves >= 15) return [true, 'Remis utrzymany przez 15 ruchów. Stockfish nie znalazł wygranej.'];
  } else if (g === 'win') {
    if (cp < 150) return [false, 'Wygrana przepadła po tym ruchu.'];
    if (cp >= 800 && matDiff(C.ch, C.me) - C.startDiff >= 5) return [true, 'Materiał wygrany i ocena ponad +8: końcówka wygrana!'];
  } else {
    if (cp < 500) return [false, 'Przewaga przepadła (np. stracona figura albo pat w drodze).'];
    if (C.myMoves > 50) return [false, 'Minęło 50 ruchów bez mata: remis według przepisów.'];
  }
  return null;
}
function tick() {
  if (!C.clock || C.over) return;
  const mine = C.ch.turn() === C.me; const now = Date.now();
  if (mine) C.clock.left -= now - C.clock.last;
  C.clock.last = now;
  const s = Math.max(0, C.clock.left) / 1000;
  $('cClock').textContent = `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}${s < 10 ? '.' + Math.floor((s * 10) % 10) : ''}`;
  $('cClock').classList.toggle('low', s < 10);
  if (C.clock.left <= 0) endGame(false, 'Skończył się czas.');
}
async function evalNow() {
  const e = await api('/api/engine/eval', { fen: C.ch.fen(), pov: C.me });
  showEval(e); return e;
}
function showEval(e) {
  const cp = e.mate != null ? (e.mate > 0 ? 2000 : -2000) : e.cp;
  const pct = 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * Math.max(-1000, Math.min(1000, cp)))) - 1);
  $('cEvalBar').style.width = pct + '%';
  $('cEval').textContent = e.mate != null ? (e.mate > 0 ? `mat w ${e.mate}` : `mat w ${-e.mate} dla rywala`) : (e.cp / 100 >= 0 ? '+' : '') + (e.cp / 100).toFixed(1);
}
function addMove(san) { const li = document.createElement('li'); li.textContent = san; $('cMoves').appendChild(li); }
async function onConvMove(orig, dest) {
  if (C.over) return;
  const piece = C.ch.get(orig);
  const promo = piece && piece.type === 'p' && (dest[1] === '8' || dest[1] === '1') ? 'q' : undefined;
  C.prevFen = C.ch.fen();
  const mv = C.ch.move({ from: orig, to: dest, promotion: promo });
  if (C.clock) C.clock.left += C.clock.inc;
  addMove(mv.san);
  C.cg.set({ fen: C.ch.fen(), turnColor: colorName(C.ch.turn()), movable: { color: undefined }, check: C.ch.inCheck() });
  if (C.ch.isCheckmate()) return endGame(true, 'Mat! Wygrana dograna.');
  if (C.ch.isDraw() || C.ch.isStalemate()) return C.eg && C.eg.goal === 'draw' ? endGame(true, 'Remis! Zadanie wykonane.') : endGame(false, 'Remis. Przewaga przepadła.');
  const seq = C.seq;
  const e = await evalNow();
  if (seq !== C.seq) return;  // a new game was started meanwhile
  if (C.eg) {
    const v = egVerdict(e);
    if (v) { if (!v[0]) $('cBest').hidden = false; return endGame(v[0], v[1]); }
  } else if (!C.free) {
    const cp = e.mate != null ? (e.mate > 0 ? 10000 : -10000) : e.cp;
    if (cp < 150) { $('cBest').hidden = false; return endGame(false, 'Przewaga przepadła po tym ruchu.'); }
    C.good = cp >= 800 ? C.good + 1 : 0;
    if (C.good >= 3) return endGame(true, 'Przewaga ponad +8 utrzymana. Silnik by się poddał, wygrana dograna!');
  }
  const elo = +$('cElo').value;
  const r = await api('/api/engine/move', { fen: C.ch.fen(), elo: C.eg ? null : elo || null, movetime: 0.4 });
  if (C.over || r.gameover || seq !== C.seq) return;
  C.ch.move({ from: r.uci.slice(0, 2), to: r.uci.slice(2, 4), promotion: r.uci[4] });
  addMove(r.san);
  if (C.clock) C.clock.last = Date.now();
  C.cg.set({ fen: C.ch.fen(), lastMove: [r.uci.slice(0, 2), r.uci.slice(2, 4)], turnColor: colorName(C.ch.turn()), check: C.ch.inCheck(),
    movable: { color: colorName(C.me), dests: dests(C.ch) } });
  if (C.ch.isCheckmate()) return endGame(false, 'Dostałeś mata.');
  if (C.ch.isDraw() || C.ch.isStalemate()) return endGame(!!(C.eg && C.eg.goal === 'draw'), 'Remis.');
  $('cMsg').textContent = 'Twój ruch.';
}
async function endGame(won, msg) {
  if (C.over) return; C.over = true; clearInterval(C.timer);
  C.cg.set({ movable: { color: undefined } });
  $('cMsg').innerHTML = `<b class="${won ? 'ok' : 'bad'}">${won ? 'Wygrana!' : 'Nie tym razem.'}</b> ${esc(msg)}`;
  if (C.eg) {
    const r = await api(`/api/endgames/${encodeURIComponent(C.eg.id)}/result`, { won });
    $('cMsg').innerHTML += won ? `<br><span class="muted small">Wróci ${esc(r.due)}.</span>` : `<br><span class="muted small">Wskazówka: ${esc(C.eg.hint)}</span>`;
  } else if (!C.free && C.conv) {
    const r = await api(`/api/conversion/${encodeURIComponent(C.conv.id)}/result`, { won, detail: { moves: C.ch.history().length, elo: +$('cElo').value, clock: $('cTime').value } });
    $('cMsg').innerHTML += won ? `<br><span class="muted small">Pozycja wróci ${esc(r.due)}.</span>` : '<br><span class="muted small">Wróci jutro. Spróbuj od nowa albo sprawdź lepszy ruch.</span>';
  }
}
$('cBest').onclick = async () => {
  if (!C.prevFen) return;
  const e = await api('/api/engine/eval', { fen: C.prevFen, pov: C.me, nodes: 400000 });
  if (e.best) {
    C.cg.setAutoShapes([{ orig: e.best.slice(0, 2), dest: e.best.slice(2, 4), brush: 'green' }]);
    $('cMsg').innerHTML += `<br>Lepiej było zagrać <b>${esc(e.best_san)}</b> (strzałka na planszy, w pozycji przed twoim ruchem).`;
    C.cg.set({ fen: C.prevFen });
  }
};
$('cRestart').onclick = () => startGame({ fen: C.startFen, conv: C.conv, free: C.free, eg: C.eg, title: $('cTitle').textContent, meta: $('cMeta').textContent });
$('cNext').onclick = () => C.eg ? (location.hash = 'koncowki') : nextConv();

/* ---------------- endgames ---------------- */
let EG = null;
const EGST = { new: ['Nowa', '#c9c2b2'], learning: ['W nauce', '#e8a317'], solid: ['Utrwalona', '#5fa777'], mastered: ['Opanowana', '#1f4d36'] };
async function loadEndgames() {
  EG = await api('/api/endgames');
  $('egLevels').innerHTML = Object.entries(EG.levels).map(([lv, name]) => `<h2 class="sec">Poziom ${lv}: ${esc(name)}</h2><div class="motifs">` +
    EG.positions.filter(p => String(p.level) === lv).map(p => `<div class="motif eg" data-id="${esc(p.id)}"><h3><span>${esc(p.name)}</span>
      <span class="pill" style="background:${EGST[p.status][1]}">${p.due ? 'do powtórki' : EGST[p.status][0]}</span></h3>
      <p class="muted small">${esc(p.goal_pl)} ${p.fen.split(' ')[1] === 'w' ? 'białymi' : 'czarnymi'}${p.seen ? ` · udane ${p.correct}/${p.seen}` : ''}</p></div>`).join('') + '</div>').join('');
  document.querySelectorAll('.motif.eg').forEach(el => el.onclick = () => {
    const p = EG.positions.find(x => x.id === el.dataset.id);
    startGame({ fen: p.fen, eg: p, title: p.name, meta: `${p.goal_pl}. Stockfish broni się na pełnej sile.` + (p.only ? ' Uwaga: tu ważny jest już pierwszy ruch.' : '') });
    location.hash = 'dogrywka';
  });
  $('egOwn').innerHTML = EG.own.length ? '<tr><th>Partia</th><th>Przewaga</th><th>Jak przegrałeś</th><th class="n">próby</th><th class="n">wygrane</th></tr>' + EG.own.map(c =>
    `<tr class="click" data-id="${esc(c.id)}"><td>${esc(tcName(c.tc))} · ${dateOf(c.end_time)} · ${esc(c.opp_name || '')}</td><td>+${(c.eval_cp / 100).toFixed(1)}</td><td>${esc(c.how_lost)}</td><td class="n">${c.attempts}</td><td class="n">${c.wins}</td></tr>`).join('')
    : '<tr><td class="muted">Brak takich pozycji (jeszcze).</td></tr>';
  document.querySelectorAll('#egOwn tr.click').forEach(tr => tr.onclick = () => {
    const c = EG.own.find(x => x.id === tr.dataset.id);
    startGame({ fen: c.fen, conv: c, title: `Dograj końcówkę (+${(c.eval_cp / 100).toFixed(1)})`, meta: `${tcName(c.tc)} · ${dateOf(c.end_time)} · vs ${c.opp_name || '?'}` });
    location.hash = 'dogrywka';
  });
}

/* ---------------- progress ---------------- */
function line(el, series, opts = {}) {
  const draw = () => {
    const W = el.clientWidth, H = el.clientHeight, pad = { l: 36, r: 10, t: 10, b: 24 };
    const all = series.flatMap(s => s.values.filter(v => v != null));
    if (!all.length) { el.innerHTML = '<p class="muted">Brak danych.</p>'; return; }
    let lo = opts.min ?? Math.min(...all), hi = Math.max(...all); if (hi === lo) hi = lo + 1;
    const n = series[0].values.length, x = i => pad.l + (W - pad.l - pad.r) * (n > 1 ? i / (n - 1) : 0.5), y = v => pad.t + (H - pad.t - pad.b) * (1 - (v - lo) / (hi - lo));
    let s = `<svg viewBox="0 0 ${W} ${H}">`;
    for (const t of [lo, (lo + hi) / 2, hi]) s += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${pad.l - 6}" y="${y(t) + 4}" text-anchor="end" font-size="11" fill="var(--mute)">${Math.round(t * 100) / 100}${opts.unit || ''}</text>`;
    const labels = opts.labels || [];
    [0, n - 1].forEach(i => labels[i] && (s += `<text x="${x(i)}" y="${H - 6}" text-anchor="${i ? 'end' : 'start'}" font-size="11" fill="var(--mute)">${esc(labels[i])}</text>`));
    for (const se of series) {
      let d = '', pen = false;
      se.values.forEach((v, i) => { if (v == null) { pen = false; return; } d += (pen ? 'L' : 'M') + x(i) + ' ' + y(v) + ' '; pen = true; });
      s += `<path d="${d}" fill="none" stroke="${se.color}" stroke-width="2.5" stroke-linejoin="round"/>`;
      se.values.forEach((v, i) => v != null && (s += `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${se.color}"/>`));
    }
    el.innerHTML = s + '</svg>';
  };
  draw(); new ResizeObserver(draw).observe(el);
}
const STC = { new: '#c9c2b2', learning: '#e8a317', solid: '#5fa777', mastered: '#1f4d36' };
const SPL = { new: 'Nowe', learning: 'W nauce', solid: 'Utrwalone', mastered: 'Opanowane' };
const ORDER = ['new', 'learning', 'solid', 'mastered'];
let TR = null;
function stackHTML(c) {
  const tot = ORDER.reduce((a, k) => a + (c[k] || 0), 0) || 1;
  return ORDER.map(k => c[k] ? `<i class="st-${k}" style="width:${100 * c[k] / tot}%" title="${SPL[k]}: ${c[k]}"></i>` : '').join('');
}
async function loadTracker() {
  TR = await api('/api/tracker');
  const t = TR.totals, tot = ORDER.reduce((a, k) => a + t[k], 0);
  $('mStack').innerHTML = stackHTML(t);
  $('mLegend').innerHTML = ORDER.map(k => `<span style="--c:${STC[k]}">${SPL[k]}: <b>${t[k]}</b></span>`).join('') + `<span class="muted">· razem ${tot}</span>`;
  $('motifs').innerHTML = TR.motifs.map(m => `<div class="motif" data-m="${esc(m.motif)}"><h3><span>${esc(m.motif)}</span><span class="muted">${m.solid + m.mastered}/${m.total}</span></h3><div class="stack">${stackHTML(m)}</div><p class="muted small">utrwalone lub opanowane · ${m.learning} w nauce · ${m.new} nowych</p></div>`).join('');
  document.querySelectorAll('#motifs .motif').forEach(el => el.onclick = () => { $('fMotif').value = el.dataset.m; renderPList(); $('pTable').scrollIntoView({ behavior: 'smooth', block: 'center' }); });
  const fm = $('fMotif'), cur = fm.value;
  fm.innerHTML = '<option value="">Wszystkie motywy</option>' + TR.motifs.map(m => `<option>${esc(m.motif)}</option>`).join(''); fm.value = cur;
  renderThreatStats(TR.threats);
  // games before / after
  const g = TR.games, keys = ['Podstawiona figura', 'Przeoczony podwójny atak', 'Dopuszczony mat', 'Nieukarany błąd rywala', 'Inny błąd'];
  $('gaIntro').textContent = g.training_start ? `Błędy na 10 partii: ${g.before.games} ostatnich partii przed treningiem (start ${g.training_start}) vs ${g.after.games} partii od rozpoczęcia treningu. Im mniej, tym lepiej.${g.after.games < 30 ? ' Na razie mało partii po starcie treningu, więc liczby będą się jeszcze wahać.' : ''}` : 'Zacznij trening, a tu pojawi się porównanie błędów w partiach przed i po.';
  $('gaTable').innerHTML = '<tr><th>Rodzaj błędu w partii</th><th class="n">przed</th><th class="n">po</th><th></th></tr>' + keys.map(k => {
    const b = g.before.per10[k] || 0, a = g.after.per10[k]; const has = g.after.games > 0;
    const cls = !has ? '' : a == null || a < b ? 'better' : a > b ? 'worse' : '';
    return `<tr><td>${k}</td><td class="n">${b.toFixed(2)}</td><td class="n">${has ? (a || 0).toFixed(2) : '–'}</td><td class="${cls}">${!has ? '' : (a || 0) < b ? '↓ lepiej' : (a || 0) > b ? '↑ gorzej' : '='}</td></tr>`;
  }).join('');
  // calendar
  const byDay = Object.fromEntries(TR.calendar.map(d => [d.day, d.n]));
  const start = new Date(); start.setDate(start.getDate() - 364); start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
  let html = '', days = 0, total = 0;
  for (let d = new Date(start); d <= new Date(); d.setDate(d.getDate() + 1)) {
    const k = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`, n = byDay[k] || 0;
    if (n) { days++; total += n; }
    html += `<i class="${n ? 'l' + Math.min(4, Math.ceil(n / 5)) : ''}" title="${k}: ${n}"></i>`;
  }
  $('cal').innerHTML = html;
  const sec = TR.avg_ms_7d ? ` · średni czas rozwiązania (7 dni): ${(TR.avg_ms_7d / 1000).toFixed(1)} s` + (TR.avg_ms_before ? ` (wcześniej ${(TR.avg_ms_before / 1000).toFixed(1)} s)` : '') : '';
  $('calInfo').textContent = `${days} dni treningu, ${total} prób w ostatnim roku${sec}.`;
  renderPList();
  $('cTable').innerHTML = TR.conversions.length ? '<tr><th>Partia</th><th>Przewaga</th><th>Jak przegrałeś</th><th class="n">próby</th><th class="n">wygrane</th><th>Status</th></tr>' + TR.conversions.map(c =>
    `<tr><td>${esc(tcName(c.tc))} · ${dateOf(c.end_time)} · ${esc(c.opp_name || '')}</td><td>+${(c.eval_cp / 100).toFixed(1)}</td><td>${esc(c.how_lost)}</td><td class="n">${c.attempts}</td><td class="n">${c.wins}</td><td>${c.box >= 3 ? '<span class="pill" style="background:#1f4d36">pewnie</span>' : c.wins ? '<span class="pill" style="background:#5fa777">udało się</span>' : '<span class="pill" style="background:#c2412d">jeszcze nie</span>'}</td></tr>`).join('')
    : '<tr><td class="muted">Jeszcze nie grałeś dogrywek.</td></tr>';
}
function renderThreatStats(th) {
  const tot = ORDER.reduce((a, k) => a + th.totals[k], 0);
  if (!tot) {
    $('tKpis').innerHTML = '<div class="card"><p class="muted">Zadania „Co grozi rywal?” pojawią się po synchronizacji (analiza w tle).</p></div>';
    $('tStack').innerHTML = ''; $('tLegend').innerHTML = ''; $('tKinds').innerHTML = ''; return;
  }
  const pct = v => v == null ? '–' : v + '%';
  $('tKpis').innerHTML = `
    <div class="card"><h3>Groźba zauważona od razu</h3><p class="num">${pct(th.spot_7d)}</p><p class="muted small">ostatnie 7 dni, ${th.attempts_7d} prób` + (th.spot_before != null ? ` · wcześniej ${th.spot_before}%` : '') + `</p></div>
    <div class="card"><h3>Opanowane groźby</h3><p class="num">${th.totals.solid + th.totals.mastered}</p><p class="muted small">z ${tot} pozycji z twoich partii</p></div>`;
  $('tStack').innerHTML = stackHTML(th.totals);
  $('tLegend').innerHTML = ORDER.map(k => `<span style="--c:${STC[k]}">${SPL[k]}: <b>${th.totals[k]}</b></span>`).join('') + `<span class="muted">· razem ${tot}</span>`;
  $('tKinds').innerHTML = th.kinds.map(m => `<div class="motif tk"><h3><span>${esc(m.motif)}</span><span class="muted">${m.solid + m.mastered}/${m.total}</span></h3><div class="stack">${stackHTML(m)}</div><p class="muted small">utrwalone lub opanowane · ${m.learning} w nauce · ${m.new} nowych</p></div>`).join('');
}
function renderPList() {
  if (!TR) return;
  const fs = $('fStatus').value, fm = $('fMotif').value;
  const list = TR.puzzles.filter(p => (!fs || p.status === fs) && (!fm || p.motif === fm))
    .sort((a, b) => ORDER.indexOf(b.status) - ORDER.indexOf(a.status) || (b.last_ts || '').localeCompare(a.last_ts || ''));
  $('pTable').innerHTML = '<tr><th>Motyw</th><th>Rodzaj</th><th>Status</th><th class="n">próby</th><th class="n">dobrze</th><th>Ostatnio</th></tr>' + list.slice(0, 400).map(p =>
    `<tr class="click" data-id="${esc(p.id)}"><td>${esc(p.motif)}</td><td>${p.kind === 'punish' ? 'ukarz błąd' : 'nie podstaw'}</td><td><span class="pill" style="background:${STC[p.status]}">${SPL[p.status]}</span></td><td class="n">${p.seen}</td><td class="n">${p.correct}</td><td>${p.last_ts ? esc(p.last_ts.slice(0, 10)) : '–'}</td></tr>`).join('');
  document.querySelectorAll('#pTable tr.click').forEach(tr => tr.onclick = () => { P.openId = tr.dataset.id; location.hash = 'zadania'; });
}
$('fStatus').onchange = renderPList; $('fMotif').onchange = renderPList;
/* clock insights */
let CL = null, clSpeed = null;
const SPEED_PL = { bullet: 'Bullet', blitz: 'Blitz', rapid: 'Rapid' };
async function loadClock() {
  CL = await api('/api/clock');
  const sp = CL.speeds;
  if (!sp.length) {
    $('clIntro').textContent = CL.pending ? `Analiza zegara trwa w tle (zostało ${CL.pending} partii). Wróć tu za chwilę.` : 'Brak partii z zapisanym zegarem.';
    $('clSpeed').innerHTML = $('clKpis').innerHTML = $('clBuckets').innerHTML = $('clMoments').innerHTML = ''; return;
  }
  if (!sp.find(s => s.speed === clSpeed)) clSpeed = sp.reduce((a, b) => b.games > a.games ? b : a).speed;
  $('clSpeed').innerHTML = sp.map(s => `<button data-s="${s.speed}" class="${s.speed === clSpeed ? 'on' : ''}">${SPEED_PL[s.speed]}</button>`).join('');
  $('clSpeed').querySelectorAll('button').forEach(b => b.onclick = () => { clSpeed = b.dataset.s; loadClockRender(); });
  loadClockRender();
}
function loadClockRender() {
  const s = CL.speeds.find(x => x.speed === clSpeed), L = CL.limits;
  $('clSpeed').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.s === clSpeed));
  $('clIntro').textContent = `${s.games} partii z zegarem.` + (CL.pending ? ` Jeszcze ${CL.pending} w analizie.` : '') +
    ` Krytyczna pozycja: najlepszy ruch daje o ≥${L.critical} pkt proc. więcej niż drugi. Prosta: kilka ruchów jest prawie równie dobrych.`;
  const pc = v => v == null ? '–' : `${Math.round(v)}%`;
  const fastTxt = s.crit_fast_n + s.crit_slow_n ? `Błąd w ${pc(s.crit_fast_err)} szybkich ruchów, a gdy pomyślałeś dłużej, w ${pc(s.crit_slow_err)}.` : 'Za mało danych.';
  $('clKpis').innerHTML = `
    <div class="card"><h3>Szybko w krytycznej pozycji</h3><p class="num">${pc(s.crit_fast_share)}</p><p class="muted small">ruchów w pozycjach z jednym dobrym ruchem zagranych bez namysłu, mimo że miałeś ≥15 s. ${fastTxt}</p></div>
    <div class="card"><h3>Długi namysł w prostej pozycji</h3><p class="num">${s.long_per10}</p><p class="muted small">razy na 10 partii · średnio ${s.long_sec_per_game} s na partię spalone tam, gdzie wiele ruchów było dobrych</p></div>
    <div class="card"><h3>Przegrane na czas z wygranej</h3><p class="num">${s.lost_time_winning}/${s.losses_time}</p><p class="muted small">przegranych na czas, w których miałeś ≥80% szans` + (s.lw_clock != null ? `. Gdy zdobyłeś przewagę, miałeś zwykle ${s.lw_clock} s, a rywal ${s.lw_opp_clock} s` : '') + `.</p></div>
    <div class="card"><h3>Wymiany figur przy przewadze</h3><p class="num">${s.trades_won ?? '–'} / ${s.trades_lost ?? '–'}</p><p class="muted small">średnio w 10 ruchach po zdobyciu przewagi: partie wygrane (${s.n_won}) / niewygrane (${s.n_lost}). Gdy wygrywasz, wymieniaj figury: mniej materiału to mniej okazji do błędu przy braku czasu.</p></div>`;
  $('clBuckets').innerHTML = '<tr><th>Czas na zegarze</th><th class="n">ruchy</th><th class="n">blundery</th><th class="n">odsetek</th></tr>' +
    s.buckets.map(b => `<tr><td>${b.label}</td><td class="n">${b.moves}</td><td class="n">${b.blunders}</td><td class="n">${b.rate == null ? '–' : b.rate.toFixed(1) + '%'}</td></tr>`).join('');
  const ms = CL.moments.filter(m => tcSpeed(m.tc) === clSpeed);
  $('clMoments').innerHTML = ms.length ? '<tr><th>Partia</th><th>Ruch</th><th>Co się stało</th><th class="n">namysł</th><th class="n">zegar</th></tr>' + ms.map((m, i) =>
    `<tr class="click" data-i="${CL.moments.indexOf(m)}"><td>${dateOf(m.end_time)} · ${esc(m.opp_name || '')}</td><td>${m.move_no}. ${esc(m.played_san)}</td><td>${m.kind === 'fast'
      ? `<span class="pill" style="background:var(--bad)">za szybko</span> jedyny dobry ruch: ${esc(m.best_san || '?')}, spadek o ${Math.round(m.drop)} pkt proc.`
      : `<span class="pill" style="background:#e8a317">za długo</span> prosta pozycja, wiele ruchów było dobrych`}</td><td class="n">${m.spent.toFixed(1)} s</td><td class="n">${m.left} s</td></tr>`).join('')
    : '<tr><td class="muted">Brak takich momentów w tym tempie.</td></tr>';
  document.querySelectorAll('#clMoments tr.click').forEach(tr => tr.onclick = () => {
    const m = CL.moments[+tr.dataset.i];
    startGame({ fen: m.fen, free: true, title: `Ruch ${m.move_no} z partii z ${m.opp_name || 'rywalem'}`,
      meta: (m.kind === 'fast' ? `W partii zagrałeś ${m.played_san} w ${m.spent.toFixed(1)} s. Tym razem pomyśl: tu jest tylko jeden dobry ruch.` : `W partii myślałeś tu ${m.spent.toFixed(1)} s. Spróbuj zagrać szybciej: kilka ruchów jest prawie równie dobrych.`) + ' Wynik się nie zapisuje.' });
    location.hash = 'dogrywka';
  });
}
const tcSpeed = tc => { const [b, i] = String(tc || '').split('+').map(Number); const t = (b || 0) + 40 * (i || 0); return t < 180 ? 'bullet' : t < 600 ? 'blitz' : 'rapid'; };
async function loadStats() {
  loadTracker(); loadClock();
  const s = await api('/api/stats'); const w = s.weeks;
  const labels = w.map(x => x.week.slice(5));
  const last4 = w.slice(-4), prev4 = w.slice(-8, -4);
  const avg = (a, k) => { const v = a.map(x => x[k]).filter(x => x != null); return v.length ? v.reduce((p, c) => p + c, 0) / v.length : null; };
  const b1 = avg(last4, 'bpg'), b0 = avg(prev4, 'bpg'), l1 = avg(last4, 'lw_share'), l0 = avg(prev4, 'lw_share');
  const diff = (a, b, unit, dec = 2) => a == null || b == null ? '' : `<p class="muted small">${a <= b ? '↓' : '↑'} vs poprzednie 4 tyg.: ${b.toFixed(dec)}${unit}</p>`;
  $('kpis').innerHTML = `
    <div class="card"><h3>Blundery na partię</h3><p class="num">${b1 != null ? b1.toFixed(2) : '–'}</p>${diff(b1, b0, '')}</div>
    <div class="card"><h3>Porażki z wygranej</h3><p class="num">${l1 != null ? Math.round(l1) + '%' : '–'}</p>${diff(l1, l0, '%', 0)}</div>
    <div class="card"><h3>Zadania (7 dni)</h3><p class="num">${s.puzzles7.n ? Math.round(100 * s.puzzles7.ok / s.puzzles7.n) + '%' : '–'}</p><p class="muted small">${s.puzzles7.n} prób, od razu dobrze</p></div>
    <div class="card"><h3>Dogrywki (7 dni)</h3><p class="num">${s.conv7.ok}/${s.conv7.n}</p><p class="muted small">wygranych prób</p></div>`;
  line($('ch1'), [{ values: w.map(x => x.bpg), color: 'var(--acc)' }], { labels, min: 0 });
  line($('ch2'), [{ values: w.map(x => x.lw_share), color: 'var(--bad)' }], { labels, min: 0, unit: '%' });
  line($('ch3'), [{ values: w.map(x => x.bullet), color: 'var(--acc)' }, { values: w.map(x => x.blitz), color: '#3b82c4' }], { labels });
}

/* ---------------- opening tutorial ---------------- */
// Learn mode: step through the line with notes. Practice mode: the app plays the opponent, Max plays his side from memory.
const L = { data: null, open: null, line: null, ply: 0, mode: 'learn', mistakes: 0, busy: false, shapes: [] };
L.cg = Chessground($('lBoard'), { movable: { free: false, showDests: true }, animation: { duration: 220 } });
const LST = { new: ['Nowa', '#c9c2b2'], learning: ['W nauce', '#e8a317'], solid: ['Utrwalona', '#5fa777'], mastered: ['Opanowana', '#1f4d36'] };
async function loadLessons() {
  L.data = await api('/api/lessons');
  const group = (c, title) => `<h3 class="lgrp">${title}</h3>` + L.data.filter(o => o.color === c).map(o => `
    <div class="lop"><h3>${esc(o.name)}</h3><p class="muted small">${esc(o.intro)}</p>
      <div class="llines">${o.lines.map(l => `<button class="lline" data-id="${esc(l.id)}"><span>${l.trap ? '⚠ ' : ''}${esc(l.name)}</span><span class="pill" style="background:${LST[l.status][1]}">${l.due ? 'do powtórki' : LST[l.status][0]}</span></button>`).join('')}</div>
      ${o.sources.length ? `<p class="small src">Do poczytania: ${o.sources.map(s => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>`).join(' · ')}</p>` : ''}
    </div>`).join('');
  $('lOpenings').innerHTML = group('b', 'Czarnymi') + group('w', 'Białymi');
  document.querySelectorAll('.lline').forEach(b => b.onclick = () => openLesson(b.dataset.id));
  if (!L.line) L.cg.set({ fen: 'start', orientation: 'white', movable: { color: undefined } });
}
function openLesson(id) {
  for (const o of L.data) for (const l of o.lines) if (l.id === id) { L.open = o; L.line = l; }
  $('lList').hidden = true; $('lLesson').hidden = false;
  $('lTag').textContent = (L.line.trap ? 'Pułapka · ' : '') + `${L.open.name} · ${L.open.color === 'w' ? 'białymi' : 'czarnymi'}`;
  $('lTitle').textContent = L.line.name;
  $('lStatus').textContent = L.line.seen ? `Przećwiczona ${L.line.seen}×` + (L.line.next ? `, następna powtórka: ${L.line.next}.` : '.') : '';
  learnMode(0);
}
const lMine = i => (i % 2 === 0) === (L.open.color === 'w');  // ply index i (0-based) is the learner's move
function lBoardAt(n) { const ch = new Chess(); for (const s of L.line.moves.slice(0, n)) ch.move(s); return ch; }
function lShowEval(n) {
  const ev = L.line.ev; let cp = n && ev ? ev[n - 1] : 30;
  if (cp == null) { $('lEval').textContent = ''; return; }
  if (L.open.color === 'b') cp = -cp;
  const c = Math.max(-1000, Math.min(1000, cp)), pct = 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * c)) - 1);
  $('lEvalBar').style.width = pct + '%';
  $('lEval').textContent = Math.abs(cp) >= 9000 ? (cp > 0 ? 'mat' : 'mat dla rywala') : (cp >= 0 ? '+' : '') + (cp / 100).toFixed(1);
}
function lCrumbs(upto, cur) {
  $('lMoves').innerHTML = L.line.moves.slice(0, upto).map((s, i) => (i % 2 === 0 ? `<span class="mn">${i / 2 + 1}.</span>` : '') +
    `<a href="#" data-i="${i + 1}" class="${i + 1 === cur ? 'cur' : ''}">${esc(s)}</a>`).join(' ');
  if (L.mode === 'learn') document.querySelectorAll('#lMoves a').forEach(a => a.onclick = e => { e.preventDefault(); learnMode(+a.dataset.i); });
}
function lDraw(ch, lastSan) {
  const h = ch.history({ verbose: true }), last = h[h.length - 1];
  L.cg.set({ fen: ch.fen(), orientation: L.open.color === 'w' ? 'white' : 'black', turnColor: colorName(ch.turn()), check: ch.inCheck(),
    lastMove: last ? [last.from, last.to] : undefined, movable: { color: undefined } });
  $('lLichess').href = 'https://lichess.org/analysis/standard/' + ch.fen().replace(/ /g, '_');
}
function learnMode(n) {
  L.mode = 'learn'; L.ply = Math.max(0, Math.min(n, L.line.moves.length));
  $('lLearnBtns').hidden = false; $('lPracBtns').hidden = true;
  const ch = lBoardAt(L.ply); lDraw(ch);
  // arrow: the next move of the line, green for your move, red-ish for the opponent's
  const nx = L.line.moves[L.ply];
  L.shapes = [];
  if (nx) { const m = new Chess(ch.fen()).move(nx); L.shapes = [{ orig: m.from, dest: m.to, brush: lMine(L.ply) ? 'green' : 'red' }]; }
  L.cg.setAutoShapes(L.shapes);
  lCrumbs(L.line.moves.length, L.ply); lShowEval(L.ply);
  const note = L.line.notes[String(L.ply)];
  $('lNote').innerHTML = L.ply === 0 ? `Pozycja startowa. ${esc(L.open.intro)}<br><span class="muted small">Strzałka pokazuje następny ruch: zielona = twój, czerwona = rywala.</span>`
    : `<b>${Math.ceil(L.ply / 2)}${L.ply % 2 ? '.' : '…'} ${esc(L.line.moves[L.ply - 1])}</b> ${note ? esc(note) : ''}` + (L.ply === L.line.moves.length ? '<br><span class="muted small">Koniec linii. Teraz przećwicz ją z pamięci.</span>' : '');
}
$('lPrev').onclick = () => learnMode(L.ply - 1);
$('lNext').onclick = () => learnMode(L.ply + 1);
$('lBack').onclick = () => { $('lLesson').hidden = true; $('lList').hidden = false; L.cg.setAutoShapes(L.shapes = []); loadLessons(); };
$('lLearn').onclick = () => learnMode(0);
document.addEventListener('keydown', e => {
  if (location.hash !== '#samouczek' || L.mode !== 'learn' || $('lLesson').hidden || /input|select|textarea/i.test(e.target.tagName)) return;
  if (e.key === 'ArrowLeft') learnMode(L.ply - 1); if (e.key === 'ArrowRight') learnMode(L.ply + 1);
});
function practice() {
  L.mode = 'practice'; L.ply = 0; L.mistakes = 0; L.busy = false; L.ch = new Chess();
  $('lLearnBtns').hidden = true; $('lPracBtns').hidden = false;
  L.cg.setAutoShapes(L.shapes = []); lDraw(L.ch); lCrumbs(0); lShowEval(0);
  $('lNote').textContent = lMine(0) ? 'Twój ruch. Graj linię z pamięci.' : 'Rywal zaczyna…';
  pracStep();
}
$('lPractice').onclick = practice; $('lAgain').onclick = practice;
function pracStep() {
  if (L.ply >= L.line.moves.length) return pracEnd();
  if (!lMine(L.ply)) {  // the app plays the opponent's line move
    L.busy = true;
    setTimeout(() => {
      if (L.mode !== 'practice') return;
      L.ch.move(L.line.moves[L.ply]); L.ply++; lDraw(L.ch); lCrumbs(L.ply, L.ply); lShowEval(L.ply);
      const note = L.line.notes[String(L.ply)];
      if (note) $('lNote').innerHTML = `<span class="muted">${esc(L.line.moves[L.ply - 1])}: ${esc(note)}</span>`;
      L.busy = false; pracStep();
    }, 550);
    return;
  }
  L.cg.set({ turnColor: colorName(L.ch.turn()), movable: { color: colorName(L.ch.turn()), dests: dests(L.ch), events: { after: onLessonMove } } });
}
async function onLessonMove(orig, dest) {
  if (L.mode !== 'practice' || L.busy) return;
  L.busy = true; L.cg.set({ movable: { color: undefined } });
  const piece = L.ch.get(orig), promo = piece && piece.type === 'p' && (dest[1] === '8' || dest[1] === '1') ? 'q' : '';
  const want = new Chess(L.ch.fen()).move(L.line.moves[L.ply]);
  const play = () => { L.ch.move(L.line.moves[L.ply]); L.ply++; lDraw(L.ch); lCrumbs(L.ply, L.ply); lShowEval(L.ply); L.busy = false; pracStep(); };
  if (want.from === orig && want.to === dest) {
    $('lNote').innerHTML = '<b class="ok">Dobrze.</b> ' + esc(L.line.notes[String(L.ply + 1)] || '');
    return play();
  }
  $('lNote').textContent = 'Sprawdzam ruch…';
  const r = await api(`/api/lessons/${encodeURIComponent(L.line.id)}/check`, { ply: L.ply, uci: orig + dest + promo });
  if (r.result === 'alt') {
    $('lNote').innerHTML = `<b class="ok">${esc(r.san)} też jest dobre</b> (Stockfish), ale w tej linii gramy <b>${esc(want.san)}</b>.`;
    L.cg.set({ fen: L.ch.fen() }); setTimeout(play, 1400); return;
  }
  L.mistakes++;
  $('lNote').innerHTML = `<b class="bad">Nie ten ruch.</b> W tej linii: <b>${esc(want.san)}</b>` + (r.punish_san ? `. Po ${esc(r.san)} rywal gra ${esc(r.punish_san)} ${r.loss >= 5000 ? 'i to mat albo przegrana' : `i tracisz ok. ${(r.loss / 100).toFixed(1)} pionka`}.` : '.');
  L.cg.set({ fen: L.ch.fen() }); L.cg.setAutoShapes([{ orig: want.from, dest: want.to, brush: 'green' }]);
  setTimeout(() => { L.cg.setAutoShapes([]); play(); }, 1800);
}
$('lShow').onclick = () => {
  if (L.mode !== 'practice' || L.busy || L.ply >= L.line.moves.length || !lMine(L.ply)) return;
  const m = new Chess(L.ch.fen()).move(L.line.moves[L.ply]); L.mistakes++;
  L.cg.setAutoShapes([{ orig: m.from, dest: m.to, brush: 'green' }]);
  $('lNote').innerHTML = `Ruch w tej linii: <b>${esc(m.san)}</b>. Zagraj go.`;
};
async function pracEnd() {
  L.cg.set({ movable: { color: undefined } });
  const ok = L.mistakes === 0;
  const r = await api(`/api/lessons/${encodeURIComponent(L.line.id)}/result`, { ok });
  $('lNote').innerHTML += '<br>' + (ok ? `<b class="ok">Linia zagrana bez błędu!</b> Następna powtórka: ${esc(r.due)}.`
    : `<b class="bad">Koniec linii, błędy: ${L.mistakes}.</b> Wróci jeszcze dziś. Kliknij „Jeszcze raz”.`);
  L.line.seen++; L.line.next = r.due;
  $('lStatus').textContent = `Przećwiczona ${L.line.seen}×, następna powtórka: ${r.due}.`;
}

/* ---------------- opponent preparation ---------------- */
const R = { user: '', color: 'w', path: [], sum: null };
const plural = (n, one, few, many) => `${n} ${n === 1 ? one : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? few : many}`;
R.cg = Chessground($('rBoard'), { viewOnly: true, animation: { duration: 150 } });
async function rivalOpen() {
  if (R.user) return;
  const l = await api('/api/opponent/last');
  if (l.user) { $('rUser').value = l.user; R.user = l.user.toLowerCase(); rivalSummary(); }
}
$('rForm').onsubmit = async e => {
  e.preventDefault();
  const user = $('rUser').value.trim(); if (!user) return;
  $('rMsg').textContent = 'Pobieram partie z chess.com…';
  const r = await api('/api/opponent/fetch', { user });
  if (r.error) { $('rMsg').textContent = r.error; return; }
  $('rMsg').textContent = `Pobrano ${r.games} partii.`;
  R.user = user.toLowerCase(); R.path = []; rivalSummary();
};
async function rivalSummary() {
  const s = R.sum = await api(`/api/opponent/summary?user=${encodeURIComponent(R.user)}`);
  if (!s.games) { $('rSum').innerHTML = '<p class="muted">Brak partii. Kliknij „Pobierz partie”.</p>'; $('rTree').hidden = true; return; }
  const hs = s.h2h_score, pc = c => s.by_color[c].games ? `${s.by_color[c].games} partii, wynik ${s.by_color[c].score}%` : 'brak partii';
  const likely = c => { const L = s.by_color[c].likely; if (!L.moves.length) return '<span class="muted">za mało danych</span>';
    return `<a href="#" class="rl" data-c="${c}">` + L.moves.map((m, i) => (i % 2 === 0 ? `${i / 2 + 1}.` : '') + `<span class="${m.who === 'on' ? 'his' : 'mine'}" title="${esc(m.note)}">${esc(m.san)}</span>`).join(' ') + '</a>'; };
  $('rSum').innerHTML = `<p><b>${esc(s.user)}</b>: ${s.games} partii (${esc(s.fetched || '')}). Białymi: ${pc('w')}. Czarnymi: ${pc('b')}.</p>
    <p><b>Wasze partie:</b> ${s.h2h.length ? `${plural(hs.win, 'wygrana', 'wygrane', 'wygranych')}, ${plural(hs.draw, 'remis', 'remisy', 'remisów')}, ${plural(hs.loss, 'porażka', 'porażki', 'porażek')} (z twojej strony).` : 'brak wspólnych partii online w tym okresie.'}</p>
    ${s.h2h.length ? '<table class="h2h">' + s.h2h.slice(0, 8).map(h => `<tr><td>${dateOf(h.end_time)}</td><td>${h.my_color === 'w' ? 'ty białymi' : 'ty czarnymi'}</td><td class="${h.result === 'win' ? 'better' : h.result === 'loss' ? 'worse' : ''}">${{ win: 'wygrana', draw: 'remis', loss: 'porażka' }[h.result]}</td><td class="small">${esc(h.opening)}</td></tr>`).join('') + '</table>' : ''}
    <h3 style="margin-top:14px">Najbardziej prawdopodobna linia przeciw tobie</h3>
    <p class="small">Gdy on gra białymi: ${likely('w')}</p><p class="small">Gdy on gra czarnymi: ${likely('b')}</p>
    <p class="muted small">Pogrubione ruchy rywala to jego najczęstszy wybór, twoje ruchy pochodzą z twojego repertuaru (Debiuty). Kliknij linię, żeby zobaczyć pozycję.</p>`;
  document.querySelectorAll('.rl').forEach(a => a.onclick = e => { e.preventDefault(); R.color = a.dataset.c; R.path = s.by_color[a.dataset.c].likely.moves.map(m => m.san); rivalTree(); });
  $('rTree').hidden = false; rivalTree();
}
async function rivalTree() {
  const t = await api(`/api/opponent/tree?user=${encodeURIComponent(R.user)}&color=${R.color}&path=${encodeURIComponent(R.path.join(' '))}`);
  $('rW').classList.toggle('on', R.color === 'w'); $('rB').classList.toggle('on', R.color === 'b');
  R.cg.set({ fen: t.fen, orientation: R.color === 'w' ? 'black' : 'white' });  // you sit on the other side
  $('rCrumbs').innerHTML = `<a href="#" data-i="0">Start</a> ` + R.path.map((s, i) => (i % 2 === 0 ? `<span class="mn">${i / 2 + 1}.</span>` : '') + `<a href="#" data-i="${i + 1}">${esc(s)}</a>`).join(' ');
  $('rInfo').innerHTML = `${t.games} ${gamesWord(t.games)} rywala w tej pozycji. ` + (t.his_turn ? '<b>Jego ruch</b>: tak gra.' : 'Ruch jego przeciwników: tak mu odpowiadano.');
  $('rRows').innerHTML = t.children.map(k => `<tr class="click" data-s="${esc(k.san)}"><td><b>${esc(k.san)}</b></td><td class="n">${k.games}</td><td class="n">${k.share}%</td><td class="n">${k.score}%</td></tr>`).join('') || '<tr><td class="muted">Koniec danych w tym wariancie.</td></tr>';
  R.cg.setAutoShapes(t.children.slice(0, 4).map(k => { const m = new Chess(t.fen).move(k.san); return { orig: m.from, dest: m.to, brush: t.his_turn ? 'red' : 'paleGrey' }; }));
}
$('rRows').onclick = e => { const tr = e.target.closest('tr[data-s]'); if (tr) { R.path.push(tr.dataset.s); rivalTree(); } };
$('rCrumbs').onclick = e => { const a = e.target.closest('a[data-i]'); if (!a) return; e.preventDefault(); R.path = R.path.slice(0, +a.dataset.i); rivalTree(); };
$('rBack').onclick = () => { if (R.path.length) { R.path.pop(); rivalTree(); } };
$('rW').onclick = () => { R.color = 'w'; R.path = []; rivalTree(); };
$('rB').onclick = () => { R.color = 'b'; R.path = []; rivalTree(); };

/* ---------------- settings ---------------- */
async function loadSettings() {
  const s = await api('/api/settings'); $('sMin').value = s.daily_minutes; $('sUser').value = s.username;
  $('sLi').value = ''; $('sLi').placeholder = s.lichess_token_set ? 'zapisany (wpisz nowy, żeby zmienić)' : 'lip_…';
}
$('setForm').onsubmit = async e => {
  e.preventDefault();
  const body = { daily_minutes: $('sMin').value, username: $('sUser').value.trim() };
  if ($('sLi').value.trim()) body.lichess_token = $('sLi').value.trim();
  $('sMsg').textContent = body.lichess_token ? 'Sprawdzam token w Lichess…' : '';
  const r = await api('/api/settings', body);
  $('sMsg').textContent = r.error ? r.error : 'Zapisano.' + (body.lichess_token ? ' Token Lichess działa.' : '');
  if (!r.error) loadSettings();
};

show();
if (!location.hash) loadToday();
