(collect, alerts) => {
  'use strict';
  // 同一标签页会轮流显示不同课程和分页。仅标记仍在本页且有空位的精确匹配。
  const key = item => item.code + ' ' + item.section;
  const wanted = new Set(alerts.map(key));
  const present = new Set();
  const matches = [];
  const data = collect((row, tr) => {
    if (!wanted.has(key(row))) return;
    present.add(key(row));
    if (row.seats > 0) matches.push(tr);
  });
  if (data.problem || !document.body) return false;

  const duration = 30000;
  const marks = [];
  const other = alerts.filter(item => !present.has(key(item)));
  if (!matches.length && !other.length) return false;
  let panel, timer;
  function clear() {
    clearTimeout(timer);
    panel?.remove();
    for (const mark of marks) mark.cancel();
    document.removeEventListener('keydown', escape);
    document.removeEventListener('submit', clear, true);
    window.removeEventListener('pagehide', clear);
  }
  function escape(event) {
    if (event.key === 'Escape') clear();
  }
  document.addEventListener('keydown', escape);
  document.addEventListener('submit', clear, true);
  window.addEventListener('pagehide', clear);
  timer = setTimeout(clear, duration);

  // 动画结束时浏览器自动恢复原样，不改写表内文字、控件或原来的行样式。
  for (const tr of matches) {
    const frame = {outline: '3px solid #008573', outlineOffset: '-3px'};
    marks.push(tr.animate([frame, frame], duration));
    for (const cell of tr.cells) {
      const tint = {boxShadow: 'inset 0 0 0 200px rgba(35, 200, 151, .17)'};
      marks.push(cell.animate([tint, tint], duration));
    }
  }
  matches[0]?.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
  if (!other.length) return true;

  // 其他页的名额用本轮快照展示，不额外请求学校页面或替换原表格。
  panel = document.createElement('div');
  panel.id = 'bjtu-watch-alert';
  const shadow = panel.attachShadow({mode: 'open'});
  shadow.innerHTML = `
    <style>
      :host { all: initial; position: fixed; top: 16px; right: 16px; z-index: 2147483647; }
      aside { width: min(315px, 88vw); background: white; color: #15334a;
              font: 14px/1.5 "Microsoft YaHei UI", sans-serif; border: 1px solid #c4d7dd;
              border-top: 4px solid #007265; border-radius: 10px;
              box-shadow: 0 6px 24px #15334a29; padding: 12px 16px; box-sizing: border-box; }
      header, li { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
      header { font-size: 15px; font-weight: bold; }
      button { background: transparent; color: #496477; border: 0; font-size: 20px; cursor: pointer; }
      ul { margin: 8px 0; padding: 0; max-height: 35vh; overflow: auto; }
      li { border-top: 1px solid #e6eef3; padding: 6px 0; overflow-wrap: anywhere; }
      strong { color: #006b61; white-space: nowrap; }
      small { color: #496477; }
    </style>
    <aside role="status">
      <header>其他查询页的新空位<button type="button" aria-label="关闭提醒">×</button></header>
      <ul></ul>
      <small>BJTU-Watch · 本轮记录，请手动确认</small>
    </aside>`;
  const list = shadow.querySelector('ul');
  for (const item of other) {
    const li = document.createElement('li');
    const seats = document.createElement('strong');
    li.textContent = key(item) + ' 班';
    seats.textContent = '余 ' + item.seats + ' 人';
    li.append(seats);
    list.append(li);
  }
  shadow.querySelector('button').addEventListener('click', clear);
  document.body.append(panel);
  return true;
}
