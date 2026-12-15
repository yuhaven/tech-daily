(() => {
  'use strict';
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const {groups, avatars, labels, periods} = JSON.parse($('#data').textContent);
  const finder = $('#finder');
  const detail = $('#detail');
  const content = $('#content');
  const filter = $('#filter');
  const lang = $('#lang');
  const order = $('#order');
  const query = $('#query');
  const number = new Intl.NumberFormat('en-US');
  const time = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  });
  const items = new WeakMap();
  const sources = new Map([
    ['Hacker News', 'ycombinator'], ['TechCrunch', 'techcrunch'], ['Ars Technica', 'arstechnica']
  ]);
  let page = 'overview';
  let period = 'daily';
  const lists = {
    ...groups,
    news: interleave(groups.hn, groups.media),
    tools: interleave(groups.showhn, groups.hot)
  };
  const selected = {news: 'news', tools: 'tools'};
  let current;
  let toastTimer;

  function read(key) {
    try { return localStorage.getItem('pulse.' + key); } catch { return null; }
  }

  function persist(key, value) {
    try {
      localStorage.setItem('pulse.' + key, value);
      return true;
    } catch {
      return false;
    }
  }

  function safeLink(url) {
    try { return ['https:', 'http:'].includes(new URL(url).protocol); }
    catch { return false; }
  }

  function readSaved() {
    const saved = new Map();
    const today = Object.values(groups).flat();
    try {
      for (const item of JSON.parse(read('saved') || '[]')) {
        if (!item || !Object.hasOwn(groups, item.group) || typeof item.title !== 'string'
            || typeof item.url !== 'string' || !safeLink(item.url)) continue;
        // Keep the historical stats and only refresh copy for an identical original.
        const match = today.find(row => row.url === item.url && row.title === item.title
          && row.description === item.description && row.excerpt === item.excerpt);
        if (match) {
          item.zh = match.zh;
          item.excerptZh = match.excerptZh;
        }
        saved.set(item.url, item);
      }
    } catch { /* Storage can be disabled or contain an older format. */ }
    return saved;
  }

  let saved = readSaved();
  let mode = read('mode');
  if (!['zh', 'original', 'both'].includes(mode)) mode = 'zh';

  function node(tag, className, text) {
    const el = document.createElement(tag);
    el.className = className;
    if (text != null) el.textContent = text;
    return el;
  }

  function icon(name) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    const use = document.createElementNS(ns, 'use');
    svg.setAttribute('class', 'icon ' + name);
    svg.setAttribute('aria-hidden', 'true');
    use.setAttribute('href', '#i-' + name);
    svg.append(use);
    return svg;
  }

  function external(url, title) {
    const link = node('a', 'external');
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.href = url;
    link.title = title;
    link.setAttribute('aria-label', title);
    return link;
  }

  function message(text) {
    clearTimeout(toastTimer);
    const target = detail.open ? $('.feedback', detail) : finder.open ? $('#results-status') : $('#notice');
    target.textContent = text;
    toastTimer = setTimeout(() => {
      if (target === $('#results-status')) updateSearchCount();
      else target.textContent = '';
    }, 2300);
  }

  function when(date, full = false) {
    if (!date) return '';
    const now = Date.now() / 1000;
    const mins = Math.floor((now - date) / 60);
    if (full || mins < 0 || mins >= 7 * 1440) {
      return time.format(date * 1000);
    }
    if (mins < 1) return '刚刚';
    if (mins < 60) return mins + ' 分钟前';
    if (mins < 1440) return Math.floor(mins / 60) + ' 小时前';
    return Math.floor(mins / 1440) + ' 天前';
  }

  function isRepo(item) { return Object.hasOwn(periods, item.group); }

  function textPair(item) {
    const original = isRepo(item) ? item.description : item.title;
    const translated = item.zh && item.zh !== original;
    if (mode === 'original' || !translated) return [original];
    return mode === 'both' ? [item.zh, original] : [item.zh];
  }

  function metric(name, label, title) {
    const el = node('span', 'metric ' + name + '-metric');
    el.title = title;
    el.append(icon(name), label);
    return el;
  }

  function meta(item) {
    const bar = node('div', 'meta');
    if (isRepo(item)) {
      if (item.language) {
        const language = node('span', 'metric');
        const dot = node('i', 'dot');
        dot.style.backgroundColor = item.color;
        language.append(dot, item.language);
        bar.append(language);
      }
      if (item.stars != null) bar.append(metric('star', number.format(item.stars), '累计 Star'));
      if (item.growth != null) {
        const range = periods[item.group];
        const growth = metric('trending-up', '+' + number.format(item.growth), range + '新增 Star');
        growth.append(node('span', 'range', range));
        bar.append(growth);
      }
    } else {
      const source = node('span', 'metric source');
      const brand = sources.get(item.source);
      source.append(icon(brand || 'newspaper'), item.group === 'showhn' ? 'Show HN' : item.source);
      bar.append(source);
      if (item.time) {
        const date = node('time', '', when(item.time));
        date.dateTime = new Date(item.time * 1000).toISOString();
        date.title = when(item.time, true);
        bar.append(date);
      }
      if (item.points != null) bar.append(metric('triangle', number.format(item.points), 'Hacker News 得分'));
      if (item.comments != null) {
        const comments = metric('message-square', number.format(item.comments), '评论数');
        if (Number.isSafeInteger(item.id)) {
          const link = external('https://news.ycombinator.com/item?id=' + item.id,
            '查看 Hacker News 讨论，' + item.comments + ' 条评论');
          link.append(comments);
          bar.append(link);
        } else bar.append(comments);
      }
    }
    return bar;
  }

  function saveState(button, item) {
    const active = saved.has(item.url);
    const title = active ? '取消收藏' : '收藏';
    button.title = title;
    button.setAttribute('aria-label', title + ' ' + item.title);
    button.setAttribute('aria-pressed', active);
    if (button.id === 'save-detail') $('span', button).textContent = active ? '已收藏' : '收藏';
  }

  function entry(item, index) {
    const repo = isRepo(item);
    const row = node('article', 'entry ' + (repo ? 'repo' : 'story'));
    items.set(row, item);
    const body = node('div', 'body');
    const heading = node('h3', 'headline');
    const title = node('button', 'title');
    const [primary, secondary] = textPair(item);
    if (repo) {
      if (index != null) row.append(node('span', 'rank', String(index + 1).padStart(2, '0')));
      const [owner, name] = item.title.split('/');
      const avatar = avatars[owner];
      if (typeof avatar === 'string' && /^data:image\/(png|jpeg);base64,/.test(avatar)) {
        const img = node('img', 'avatar');
        img.alt = '';
        img.width = img.height = 26;
        img.src = avatar;
        heading.append(img);
      } else heading.append(icon('github'));
      title.append(node('span', 'owner', owner + ' / '), node('strong', '', name));
    } else title.textContent = primary;
    const open = external(item.url, '打开原文 ' + item.title);
    open.append(icon('arrow-up-right'));
    heading.append(title, open);
    body.append(heading);
    if (repo && primary) body.append(node('p', 'description', primary));
    if (secondary) body.append(node('p', 'translation', secondary));
    body.append(meta(item));
    const save = node('button', 'save square');
    save.append(icon('bookmark'));
    saveState(save, item);
    row.append(body, save);
    return row;
  }

  function fill(panel, list, empty, ranked = false) {
    const container = $('.entries', panel);
    container.replaceChildren(...list.map((item, i) => entry(item, ranked ? i : null)));
    if (!list.length) container.append(node('p', 'empty', empty || '当前来源暂无内容'));
  }

  function languages() {
    const names = new Set(groups[period].map(item => item.language).filter(Boolean));
    lang.replaceChildren(new Option('全部语言', ''));
    for (const name of [...names].sort()) lang.add(new Option(name, name));
    order.options[1].disabled = !groups[period].some(item => item.growth != null);
    if (order.options[1].disabled && order.value === 'growth') order.value = 'source';
  }

  function renderRepos() {
    const repos = groups[period].filter(item => !lang.value || item.language === lang.value);
    const sort = order.value;
    if (sort !== 'source') repos.sort((a, b) => (b[sort] ?? -1) - (a[sort] ?? -1));
    const fallback = repos.length && groups[period].every(item => item.source === 'search');
    const context = $('#filter-status');
    const filtered = Boolean(lang.value || sort !== 'source');
    const filters = [lang.value, sort !== 'source' && order.selectedOptions[0].text].filter(Boolean);
    context.replaceChildren();
    if (fallback) context.append('GitHub Search 备用榜 · 期间新建的仓库，未提供新增 Star。');
    if (filtered) {
      const clear = node('button', 'clear', filters.join(' · ') + ' (' + repos.length + ')');
      clear.append(icon('x'));
      clear.setAttribute('aria-label', '清除筛选和排序');
      clear.onclick = resetFilters;
      context.append(clear);
    }
    context.hidden = !filtered && !fallback;
    filter.classList.toggle('filtered', filtered);
    for (const btn of $$('[data-period]')) btn.setAttribute('aria-pressed', btn.dataset.period === period);
    fill($('#repos'), repos, '当前周期暂无项目', true);
    $('#announce').textContent = periods[period] + '显示 ' + repos.length + ' 个项目';
  }

  function resetFilters() {
    lang.value = '';
    order.value = 'source';
    renderRepos();
    if (!filter.open) $('summary', filter).focus();
  }

  function unique(list) {
    const seen = new Set();
    return list.filter(item => {
      if (seen.has(item.url)) return false;
      seen.add(item.url);
      return true;
    });
  }

  // Keep the individual rankings intact and let both sources appear above the fold.
  function interleave(first, second) {
    const list = [];
    for (let i = 0; i < Math.max(first.length, second.length); i++) {
      if (first[i]) list.push(first[i]);
      if (second[i]) list.push(second[i]);
    }
    return list;
  }

  function renderStories() {
    const home = page === 'overview';
    for (const btn of $$('[data-list]')) {
      btn.setAttribute('aria-pressed', Object.values(selected).includes(btn.dataset.list));
    }
    for (const [category, panel] of [['news', $('#ai')], ['tools', $('#tech')]]) {
      if (home) fill(panel, unique(lists[category]).slice(0, 6));
      else if (page === category) fill(panel, lists[selected[category]]);
    }
  }

  function renderSaved() {
    $('#saved-count').textContent = saved.size || '';
    if (page === 'saved') {
      fill($('#bookmarks'), [...saved.values()].reverse(), '还没有收藏。点条目右侧的书签，即可留到以后阅读。');
    }
  }

  function toggleSave(item) {
    const had = saved.has(item.url);
    if (had) saved.delete(item.url);
    else saved.set(item.url, item);
    const stored = persist('saved', JSON.stringify([...saved.values()]));
    renderSaved();
    for (const button of $$('.save')) saveState(button, items.get(button.closest('article')));
    if (detail.open) saveState($('#save-detail'), current);
    message((had ? '已取消收藏' : '已加入我的收藏') + (stored ? '' : '，存储不可用，仅本页有效'));
  }

  function showDetails(item) {
    current = item;
    $('.dialog-head .hint', detail).textContent = item.source === 'search'
      ? 'GitHub Search · ' + periods[item.group] + '新建' : labels[item.group];
    const showChinese = mode !== 'original';
    const translatedTitle = showChinese && !isRepo(item) && item.zh;
    const title = node('h2', '', translatedTitle || item.title);
    title.id = 'detail-title';
    const body = $('.detail-body', detail);
    body.replaceChildren(title);
    if (showChinese && item.description && item.zh) body.append(node('p', 'translated', item.zh));
    if (showChinese && item.excerptZh) body.append(node('p', '', item.excerptZh));
    if (translatedTitle) body.append(node('p', 'original-title', item.title));
    if (item.description || item.excerpt) body.append(node('p', '', item.description || item.excerpt));
    if (item.domain) body.append(node('p', 'hint', item.domain));
    body.append(meta(item));
    if (item.updated) body.append(node('p', 'hint', '采集于 ' + when(item.updated, true) + ' · 北京时间'));
    saveState($('#save-detail'), item);
    $('a.primary', detail).href = item.url;
    $('.feedback', detail).textContent = '';
    detail.showModal();
    detail.scrollTop = 0;
  }

  function updateSearchCount() {
    const total = $$('article', finder).length;
    $('#results-status').textContent = query.value.trim() ? '找到 ' + total + ' 条内容' : '全部榜单和收藏 · ' + total + ' 条';
  }

  function search() {
    const words = query.value.trim().toLowerCase().split(/\s+/);
    const list = unique([...Object.values(groups).flat(), ...saved.values()].filter(item => {
      const haystack = [item.title, item.description, item.zh, item.excerpt, item.excerptZh, item.language,
        item.source, item.domain, labels[item.group]].join(' ').toLowerCase();
      return words.every(word => haystack.includes(word));
    }));
    fill(finder, list, '没有匹配的结果，试试更短的关键词');
    updateSearchCount();
    $('.entries', finder).scrollTop = 0;
  }

  function openSearch() {
    query.value = '';
    search();
    finder.showModal();
    query.focus();
  }

  function render() {
    const home = page === 'overview';
    content.classList.toggle('single', !home);
    $('#brief').hidden = !home;
    $('#repos').hidden = !home && page !== 'github';
    $('.side').hidden = !home && !['news', 'tools'].includes(page);
    $('#ai').hidden = !home && page !== 'news';
    $('#tech').hidden = !home && page !== 'tools';
    $('#bookmarks').hidden = page !== 'saved';
    if (home || page === 'github') renderRepos();
    renderStories();
    renderSaved();
    for (const btn of $$('[data-mode]')) btn.setAttribute('aria-pressed', mode === btn.dataset.mode);
  }

  function route() {
    const active = $$('nav a').find(a => a.hash === location.hash) || $('nav a');
    page = active.hash.slice(1);
    for (const a of $$('nav a')) {
      if (a === active) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    document.title = (page === 'overview' ? '每日技术情报' : active.firstChild.textContent || '我的收藏') + ' · Daily Tech Pulse';
    render();
    window.scrollTo(0, 0);
  }

  function closePopover(root) {
    root.open = false;
    $('summary', root).focus();
  }

  function updateTheme() {
    const label = document.documentElement.dataset.theme === 'dark' ? '切换浅色模式' : '切换深色模式';
    $('#theme').setAttribute('aria-label', label);
    $('#theme').title = label;
  }

  $('#theme').onclick = () => {
    const root = document.documentElement;
    root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
    persist('theme', root.dataset.theme);
    updateTheme();
  };
  for (const button of $$('[data-mode]')) button.onclick = () => {
    mode = button.dataset.mode;
    persist('mode', mode);
    closePopover($('#language'));
    render();
  };
  for (const button of $$('[data-period]')) button.onclick = () => {
    if (period === button.dataset.period) return;
    period = button.dataset.period;
    languages();
    renderRepos();
  };
  for (const button of $$('[data-list]')) button.onclick = () => {
    const group = button.dataset.list;
    selected[page] = group;
    renderStories();
    $('#announce').textContent = button.textContent + '，共 ' + lists[group].length + ' 条';
  };
  lang.onchange = order.onchange = renderRepos;
  $('#reset').onclick = resetFilters;
  $('#done').onclick = () => closePopover(filter);
  $('#search').onclick = openSearch;
  query.oninput = search;
  $('.searchbar').onsubmit = event => {
    event.preventDefault();
    const first = $('article', finder);
    if (first) showDetails(items.get(first));
  };
  $('#save-detail').onclick = () => toggleSave(current);
  $('#copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(current.url);
      message('链接已复制');
    } catch {
      const link = node('input', 'manual-copy');
      link.readOnly = true;
      link.value = current.url;
      link.setAttribute('aria-label', '请手动复制链接');
      $('.feedback', detail).replaceChildren('请手动复制链接', link);
      link.select();
    }
  };
  $('#back').onclick = event => {
    event.preventDefault();
    window.scrollTo(0, 0);
    $('.brand').focus({preventScroll: true});
  };
  $('.skip').onclick = event => {
    event.preventDefault();
    content.focus();
    content.scrollIntoView();
  };

  document.addEventListener('click', event => {
    const target = event.target;
    for (const menu of $$('details[open]')) if (!menu.contains(target)) menu.open = false;
    if (target.closest('[data-close]')) return target.closest('dialog').close();
    if (target.matches('dialog')) {
      const box = target.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right ||
          event.clientY < box.top || event.clientY > box.bottom) target.close();
      return;
    }
    const anchor = target.closest('a');
    if (anchor) {
      if (anchor.matches('.more, .counts a')) {
        const section = anchor.hash.slice(1);
        if (section === 'github') {
          period = 'daily';
          order.value = 'source';
          languages();
        } else selected[section] = section;
      }
      if (anchor.hash === '#' + page) window.scrollTo(0, 0);
      return;
    }
    const row = target.closest('article');
    if (!row) return;
    const item = items.get(row);
    if (target.closest('.save')) toggleSave(item);
    else if (target.closest('button') || window.getSelection().isCollapsed) showDetails(item);
  });
  document.addEventListener('keydown', event => {
    if ($('dialog[open]')) return;
    const popover = $('details[open]');
    if (event.key === 'Escape' && popover) closePopover(popover);
    if (event.key === '/' && !event.altKey && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      if (popover) closePopover(popover);
      openSearch();
    }
  });
  document.addEventListener('focusin', event => {
    for (const menu of $$('details[open]')) if (!menu.contains(event.target)) menu.open = false;
  });
  window.addEventListener('storage', event => {
    if (event.key !== 'pulse.saved') return;
    saved = readSaved();
    renderSaved();
    for (const btn of $$('.save')) saveState(btn, items.get(btn.closest('article')));
    if (detail.open) saveState($('#save-detail'), current);
  });
  window.addEventListener('hashchange', route);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      for (const el of $$('time')) el.textContent = when(Date.parse(el.dateTime) / 1000);
    }
  });
  languages();
  updateTheme();
  route();
})();
