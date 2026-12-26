const ROOMS = [
  { id: 'room-a', name: 'Room A', key: 'a' },
  { id: 'room-b', name: 'Room B', key: 'b' },
];
const STALE_MS = 10000; // The simulator publishes at least every 5 seconds.
const GAP_MS = 15000; // Same limit as MAX_GAP_SECONDS in backend/server.py.

const $ = selector => document.querySelector(selector);
const watts = value => value == null ? '–' : Math.round(value).toLocaleString() + ' W';
const kwh = value => value.toFixed(value < 0.1 ? 4 : 2) + ' kWh';
const price = value => value < 1 ? (value * 100).toFixed(2) + ' sen' : 'RM ' + value.toFixed(2);
const occupancy = reading => reading ? (reading.occupied ? 'Occupied' : 'Empty') : '–';
const clock = time => new Date(time).toLocaleTimeString([], { hourCycle: 'h23' });

let rooms = []; // Latest history reply per room, with its name and key.
let lostReadings = 0;
let requestId = 0; // Lets a newer refresh discard an older reply.

function setState(element, text, level = '') {
  element.className = 'state ' + level;
  if (element.textContent !== text) element.textContent = text;
}

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(url + ' returned ' + response.status);
  return response.json();
}

// Load everything again, keeping the last values on screen if that fails.
async function refresh() {
  const id = ++requestId;
  const minutes = $('#period').value;
  try {
    const status = await getJson('/api/status');
    if (id !== requestId) return;
    if (status.backend !== 'up') setState($('#connection'), 'Backend offline', 'bad');
    else if (status.mqtt !== 'connected') setState($('#connection'), 'MQTT offline', 'bad');
    else setState($('#connection'), 'Connected', 'good');
    lostReadings = status.lostReadings;

    const replies = await Promise.all(ROOMS.map(room =>
      getJson('/api/history?room=' + room.id + '&minutes=' + minutes)));
    if (id !== requestId) return;
    rooms = ROOMS.map((room, i) => ({ ...room, ...replies[i] }));
  } catch (error) {
    if (id !== requestId) return;
    // A TypeError means Node-RED itself did not answer.
    setState($('#connection'), error instanceof TypeError ? 'Node-RED offline' : 'Backend offline', 'bad');
  }
  if (rooms.length) render();
}

function render() {
  const live = []; // Rooms with recent data.
  for (const room of rooms) {
    const card = $('#' + room.id);
    const latest = room.readings.at(-1);
    const fresh = latest && Date.now() - new Date(latest.recorded_at) < STALE_MS;
    if (fresh) live.push(room);

    card.querySelector('.power').textContent = watts(latest?.watts);
    setFields(card, {
      energy: kwh(room.energy_kwh), cost: price(room.cost), tariff: room.tariff,
      average: watts(room.average_watts), peak: watts(room.peak_watts), occupied: occupancy(latest),
    });
    // Show the saved limit, but never overwrite one that is being typed.
    const form = card.querySelector('.limit-form');
    const input = form.querySelector('input');
    if (!form.dataset.edited && input.value !== String(room.threshold)) input.value = room.threshold;
    const ongoing = room.alerts.filter(alert => !alert.ended_at).map(alert => alert.kind);
    const state = card.querySelector('.state');
    if (!fresh) setState(state, 'No recent data');
    else if (ongoing.length) setState(state, ongoing.join(', '), 'bad');
    else setState(state, 'Normal', 'good');
  }

  const sum = (items, value) => items.reduce((total, item) => total + value(item), 0);
  const merge = field => rooms.flatMap(room => room[field].map(item => ({ ...item, room })));
  const alerts = merge('alerts').sort((x, y) => y.started_at.localeCompare(x.started_at));
  const readings = merge('readings').sort((x, y) => y.recorded_at.localeCompare(x.recorded_at));
  const appliances = merge('appliances').sort((x, y) => y.energy_kwh - x.energy_kwh);
  const running = appliances.filter(item => live.includes(item.room) && item.watts > 0);

  $('#total .power').textContent = live.length ? watts(sum(live, room => room.readings.at(-1).watts)) : '–';
  setFields($('#total'), {
    energy: kwh(sum(rooms, room => room.energy_kwh)), cost: price(sum(rooms, room => room.cost)),
    alerts: alerts.length, lost: lostReadings,
    occupied: live.filter(room => room.readings.at(-1).occupied).length + ' of ' + rooms.length,
    on: running.length + ' of ' + appliances.length,
  });
  fillTable($('#alerts'), 'No alerts', 6, alerts.slice(0, 8).map(alert =>
    [alert.room.name, alert.kind, clock(alert.started_at), duration(alert),
      watts(alert.limit_watts), watts(alert.peak_watts)]), 2);
  fillTable($('#readings'), 'No readings', 4, readings.slice(0, 8).map(reading =>
    [reading.room.name, clock(reading.recorded_at), occupancy(reading), watts(reading.watts)]));
  drawAppliances(appliances);
  drawChart();
  drawOccupancy();
}

function setFields(card, values) {
  for (const field in values) card.querySelector('[data-field=' + field + ']').textContent = values[field];
}

// Bar length compares energy. The table cells beside it give the exact values.
function drawAppliances(appliances) {
  const most = appliances[0].energy_kwh || 1;
  $('#appliances tbody').replaceChildren(...appliances.map(item => {
    const row = document.createElement('tr');
    const cells = [item.name, item.room.name, watts(item.watts), '', kwh(item.energy_kwh), price(item.cost)]
      .map(text => Object.assign(row.insertCell(), { textContent: text }));
    for (const i of [2, 4, 5]) cells[i].className = 'number';
    const bar = document.createElement('i');
    bar.className = 'bar ' + item.room.key;
    bar.style.width = item.energy_kwh / most * 100 + '%';
    cells[3].append(bar);
    return row;
  }));
}

function duration(alert) {
  if (!alert.ended_at) return 'Ongoing';
  const seconds = Math.round((new Date(alert.ended_at) - new Date(alert.started_at)) / 1000);
  return seconds < 60 ? seconds + ' s' : Math.floor(seconds / 60) + ' min ' + seconds % 60 + ' s';
}

function fillTable(body, emptyText, columns, rows, numbers = 1) { // Numbers are the last columns.
  body.replaceChildren(...(rows.length ? rows : [[emptyText]]).map(cells => {
    const row = document.createElement('tr');
    cells.forEach((text, i) => {
      const cell = row.insertCell();
      cell.textContent = text;
      if (i >= columns - numbers) cell.className = 'number';
      if (cells.length === 1) cell.colSpan = columns;
    });
    return row;
  }));
}

// Scales shared by the drawing code and the hover readout.
const margin = { top: 10, right: 16, bottom: 24, left: 52 };
let scale;

function add(svg, tag, attributes, text = '') {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const name in attributes) element.setAttribute(name, attributes[name]);
  element.textContent = text;
  svg.append(element);
}

function drawChart() {
  const svg = $('#chart');
  const right = svg.clientWidth - margin.right;
  const bottom = svg.clientHeight - margin.bottom;
  const step = [100, 200, 500, 800, 1000, 2000, 5000].find(size =>
    Math.max(...rooms.flatMap(room => [room.threshold, room.peak_watts])) * 1.1 <= size * 5) ?? 5000;
  const end = Date.now();
  const span = $('#period').value * 60000;
  const x = time => margin.left + (time - end + span) / span * (right - margin.left);
  const y = value => bottom - value / (step * 5) * (bottom - margin.top);
  scale = { x, right, bottom };

  svg.replaceChildren();
  for (let value = 0; value <= step * 5; value += step) {
    add(svg, 'line', { x1: margin.left, x2: right, y1: y(value), y2: y(value) });
    add(svg, 'text', { x: margin.left - 8, y: y(value) + 4, 'text-anchor': 'end' }, value.toLocaleString());
  }
  const tick = span / 5; // 1, 3 or 12 minutes, so labels fall on whole minutes.
  for (let time = Math.ceil((end - span) / tick) * tick; time <= end; time += tick) {
    add(svg, 'text', { x: x(time), y: bottom + 18, 'text-anchor': 'middle' }, clock(time).slice(0, 5));
  }
  // Offset dashes, so both colours stay visible when the two limits are equal.
  for (const room of rooms) {
    add(svg, 'line', { class: 'threshold ' + room.key, x1: margin.left, x2: right, y1: y(room.threshold), y2: y(room.threshold) });
  }

  for (const room of rooms) {
    let path = '';
    let previous = -Infinity;
    for (const reading of room.readings) {
      const time = +new Date(reading.recorded_at);
      // Start a new segment after an outage instead of drawing across it.
      path += (time - previous > GAP_MS ? 'M' : 'L') + x(time).toFixed(1) + ' ' + y(reading.watts).toFixed(1);
      previous = time;
    }
    if (path) add(svg, 'path', { class: room.key, d: path });
  }
  add(svg, 'line', { id: 'cursor', y1: margin.top, y2: bottom, visibility: 'hidden' });
  if (hoverX != null) showTooltip();
}

// One strip per room on the same time axis as the power chart.
function drawOccupancy() {
  const svg = $('#occupancy');
  svg.replaceChildren();
  rooms.forEach((room, i) => {
    const top = i * 28;
    const block = (from, to, type, text) => {
      const start = Math.max(scale.x(new Date(from)), margin.left);
      add(svg, 'rect', { x: start, y: top + 4, height: 16, class: type,
        width: Math.max(scale.x(new Date(to)) - start, 0) });
      const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
      title.textContent = room.name + '  ' + text + '\n' + clock(from) + ' to ' + clock(to);
      svg.lastChild.append(title);
    };
    add(svg, 'text', { x: margin.left - 8, y: top + 16, 'text-anchor': 'end' }, room.name);

    let first = room.readings[0];
    room.readings.forEach((reading, n) => {
      const next = room.readings[n + 1];
      const gap = !next || new Date(next.recorded_at) - new Date(reading.recorded_at) > GAP_MS;
      if (!gap && next.occupied === first.occupied) return;
      block(first.recorded_at, gap ? reading.recorded_at : next.recorded_at,
        first.occupied ? room.key : 'empty', occupancy(first));
      first = next;
    });
    for (const alert of room.alerts.filter(item => item.kind === 'Left on')) {
      block(alert.started_at, alert.ended_at ?? room.readings.at(-1)?.recorded_at ?? alert.started_at, 'left-on', 'Left on');
    }
  });
}

let hoverX = null;

function showTooltip() {
  if (!scale) return;
  const nearest = rooms.map(room => ({ room, reading: room.readings.reduce((best, reading) => {
    const distance = Math.abs(scale.x(new Date(reading.recorded_at)) - hoverX);
    return !best || distance <= best.distance ? { ...reading, distance } : best;
  }, null) })).filter(item => item.reading && item.reading.distance < 20);
  $('#tooltip').hidden = !nearest.length;
  $('#cursor').setAttribute('visibility', nearest.length ? 'visible' : 'hidden');
  if (!nearest.length) return;

  const position = scale.x(new Date(nearest[0].reading.recorded_at));
  $('#cursor').setAttribute('x1', position);
  $('#cursor').setAttribute('x2', position);
  $('#tooltip').textContent = [clock(nearest[0].reading.recorded_at),
    ...nearest.map(({ room, reading }) => room.name + '  ' + watts(reading.watts) + '  ' + occupancy(reading))].join('\n');
  const flip = position > scale.right / 2;
  $('#tooltip').style.left = flip ? 'auto' : position + 10 + 'px';
  $('#tooltip').style.right = flip ? $('#plot').clientWidth - position + 10 + 'px' : 'auto';
}

$('#plot').addEventListener('pointermove', event => {
  hoverX = event.clientX - $('#plot').getBoundingClientRect().left;
  showTooltip();
});
$('#plot').addEventListener('pointerleave', () => {
  hoverX = null;
  $('#tooltip').hidden = true;
  $('#cursor')?.setAttribute('visibility', 'hidden');
});
$('#period').addEventListener('change', refresh);
window.addEventListener('resize', () => { if (rooms.length) { drawChart(); drawOccupancy(); } });

for (const room of ROOMS) {
  const form = $('#' + room.id + ' .limit-form');
  const input = form.querySelector('input');
  const result = form.querySelector('.result');
  let timer;
  const show = (text, level = '') => {
    clearTimeout(timer);
    result.textContent = text;
    result.className = 'result ' + level;
  };
  input.addEventListener('input', () => { form.dataset.edited = 'true'; show(''); });
  form.addEventListener('submit', async event => {
    event.preventDefault(); // Do not reload the page.
    const response = await fetch('/api/threshold', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ room: room.id, watts: Number(input.value) }),
    }).catch(() => null);
    if (!response?.ok) return show('Not saved', 'bad');
    delete form.dataset.edited;
    show('Saved');
    timer = setTimeout(show, 3000, '');
    refresh();
  });
}

// Node-RED sends a message for each saved reading. Reconnect if it restarts.
function listen() {
  const socket = new WebSocket(location.origin.replace('http', 'ws') + '/ws/readings');
  socket.onmessage = refresh;
  socket.onclose = () => setTimeout(listen, 2000);
}
listen();
refresh();
setInterval(refresh, 5000); // Notices outages, when no readings arrive.
