(onRow) => {
  'use strict';
  // 默认仅读取布局及表格文字。提醒时可在页面内保留与解析结果对应的行。
  const visible = el => el.getClientRects().length > 0 &&
    (el.checkVisibility
      ? el.checkVisibility({ checkVisibilityCSS: true, checkOpacity: true })
      : getComputedStyle(el).visibility === 'visible');
  const clean = text => text.normalize('NFKC').toUpperCase().trim();
  const stop = problem => ({ recognized: false, rows: [], problem });
  if (/\/(?:client\/)?login(?:\/|$)/i.test(location.pathname) ||
      [...document.querySelectorAll('input[type=password]')].some(visible)) {
    return stop('请在教务系统重新登录');
  }
  if (!document.body) return stop('');
  const maintenance = /(?:系统|平台|网站)(?:正在|正处于|处于|已进入)?(?:关闭)?维护(?:中|状态|期间)|(?:系统|平台|网站)正在(?:进行)?维护|^(?:正在维护|维护中|暂停服务|系统维护)[！!。….\s]*$/;
  const headings = [document.title, ...[...document.querySelectorAll('h1,h2,[role=alert]')]
    .filter(visible).map(el => el.innerText)];
  if (headings.some(s => maintenance.test(s.trim())) ||
      (!document.querySelector('table') && maintenance.test(document.body.innerText.trim()))) {
    return stop('教务系统正在维护或暂停服务');
  }

  const codeLabels = ['课程号', '课程编号', '课程代码', '课程编码', '课号'];
  const sectionLabels = ['课序号', '课堂号', '课堂编号', '教学班号', '教学班编号', '班序号'];
  const undergrad = ['本科生课余量', '本科课余量', '本科生余量', '本科余量', '本科生剩余名额', '本科剩余名额'];
  const general = ['课余量', '余量', '剩余名额', '剩余人数', '剩余容量', '课堂余量', '课程余量'];
  function parseHeader(values) {
    // 排序链接可能在课余量标签后留下 Font Awesome 的私用区字形。
    const labels = values.map(s => s.replace(/[\s↑↓▲▼↕\uE000-\uF8FF]/g, '').replace(/\(人\)$/, ''));
    const indices = names => labels.flatMap((s, i) => names.includes(s) ? [i] : []);
    const specific = indices(undergrad);
    // 本科生列即使为空也不回退到全体余量。若同级余量列有多列，拒绝猜测。
    const quota = specific.length ? specific : indices(general);
    if (quota.length !== 1) return null;
    const codes = indices(codeLabels), sections = indices(sectionLabels);
    if (codes.length === 1 && sections.length === 1)
      return [codes[0], sections[0], quota[0]];
    const combined = indices(['课堂', '课程', '课程信息']);
    if (!codes.length && !sections.length && combined.length === 1)
      return [combined[0], -1, quota[0]];
    return null;
  }
  function splitCourse(text) {
    // 余量查询页为“[本] A101022B 机器人技术及应用 01 智能学院”，
    // 选课页为“A121063B:游泳 01”。相邻标签之间未必保留空格。
    const value = text.replace(/^(?:\[\s*本(?:科(?:生)?)?\s*\]|【本(?:科(?:生)?)?】)\s*/, '');
    const match = value.match(/^(?:【([A-Z0-9._-]+)】|\[([A-Z0-9._-]+)\]|([A-Z0-9._-]+)(?=[\s:【\[\p{Script=Han}]))\s*:?\s*(.+)$/su);
    if (!match) return [];
    const code = match[1] || match[2] || match[3];
    // 拒绝存在多个可能课序号的记录，不从较长数字中截取课序号。
    const groups = [...match[4].matchAll(/\[(\d{2,3})\]|【(\d{2,3})】|(?:^|[\s)\p{Script=Han}])(\d{2,3})(?=[\s\p{Script=Han}]|$)/gu)];
    if (groups.length !== 1) return [];
    const [, a, b, c] = groups[0];
    return [code, a || b || c];
  }
  const rows = [];
  let recognized = false;
  for (const table of document.querySelectorAll('table')) {
    if (!visible(table)) continue;
    let layout = null;
    for (const tr of table.rows) {
      if (!visible(tr)) continue;
      const cells = [...tr.cells];
      if (cells.some(c => c.rowSpan !== 1)) {
        layout = null;
        continue;
      }
      if (cells.some(c => c.colSpan !== 1 || c.querySelector('table'))) continue;
      const values = cells.map(c => visible(c) ? clean(c.innerText) : '');
      const header = parseHeader(values);
      if (header) {
        layout = { indices: header, width: values.length };
        recognized = true;
        continue;
      }
      if (cells.length && cells.every(c => c.tagName === 'TH')) layout = null;
      if (!layout || layout.width !== values.length) continue;
      const [i, j, q] = layout.indices;
      const [code, section] = j < 0 ? splitCourse(values[i]) : [values[i], values[j]];
      if (!code || !section || !/^[A-Z0-9._-]+$/.test(code) || !/^[A-Z0-9._-]+$/.test(section)) continue;
      const raw = values[q];
      const seats = /^\d{1,6}(?:\s*人)?$/.test(raw) ? parseInt(raw, 10) : null;
      const row = { code, section, seats };
      rows.push(row);
      if (typeof onRow === 'function') onRow(row, tr);
    }
  }
  return { recognized, rows, problem: '' };
}
