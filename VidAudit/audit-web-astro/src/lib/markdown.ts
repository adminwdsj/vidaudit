import { load } from 'cheerio';
import { marked } from 'marked';
import type { MarkdownHeading } from './report-types';

marked.setOptions({
  gfm: true,
  breaks: true,
});

function slugify(input: string): string {
  return input
    .trim()
    .toLowerCase()
    .replace(/[\s/]+/g, '-')
    .replace(/[^\p{Letter}\p{Number}-]/gu, '')
    .replace(/-{2,}/g, '-')
    .replace(/^-|-$/g, '');
}

export function extractMarkdownHeadings(md: string): MarkdownHeading[] {
  const headings: MarkdownHeading[] = [];
  const seen = new Map<string, number>();
  const lines = (md || '').split(/\r?\n/);

  lines.forEach((line, index) => {
    const matched = /^(#{1,4})\s+(.+?)\s*$/.exec(line.trim());
    if (!matched) return;

    const depth = matched[1].length;
    const text = matched[2].trim();
    if (!text) return;

    const baseId = slugify(text) || `section-${index + 1}`;
    const count = (seen.get(baseId) || 0) + 1;
    seen.set(baseId, count);
    const id = count === 1 ? baseId : `${baseId}-${count}`;

    headings.push({
      depth,
      text,
      id,
      line: index + 1,
    });
  });

  return headings;
}

function addHeadingIds(html: string, headings: MarkdownHeading[]): string {
  let nextIndex = 0;
  return html.replace(/<h([1-4])>([\s\S]*?)<\/h\1>/g, (matched, depth) => {
    const heading = headings[nextIndex];
    if (!heading || String(heading.depth) !== String(depth)) {
      return matched;
    }
    nextIndex += 1;
    return `<h${depth} id="${heading.id}">${heading.text}</h${depth}>`;
  });
}

/**
 * 把"故事线×观众体验"那种 `[时间] [标签] | 描述 | 体验` 格式
 * 自动转成 Markdown 表格。
 *
 * 识别规则：连续 3 行以上，每行以 `[xx:xx` 开头且包含 `|` 分隔符。
 */
function convertTimelineToTable(md: string): string {
  const lines = md.split(/\r?\n/);
  const result: string[] = [];
  let buffer: string[] = [];

  function flushBuffer() {
    if (buffer.length < 2) {
      result.push(...buffer);
      buffer = [];
      return;
    }

    result.push('| 时间段 | 节点类型 | 剧情描述 | 观众体验 |');
    result.push('|---|---|---|---|');

    for (const line of buffer) {
      const timeMatch = line.match(/^\[([^\]]+)\]\s*\[([^\]]+)\]/);
      if (!timeMatch) {
        result.push(line);
        continue;
      }

      const time = timeMatch[1].trim();
      const tag = timeMatch[2].trim();
      const rest = line.slice(timeMatch[0].length);
      const parts = rest.split('|').map((s) => s.trim()).filter(Boolean);
      const desc = parts[0] || '';
      const feeling = parts[1] || '';

      result.push(`| ${time} | ${tag} | ${desc} | ${feeling} |`);
    }

    result.push('');
    buffer = [];
  }

  for (const line of lines) {
    const trimmed = line.trim();

    if (/^\[\d{2}:\d{2}/.test(trimmed) && trimmed.includes('|')) {
      buffer.push(trimmed);
    } else {
      flushBuffer();
      result.push(line);
    }
  }

  flushBuffer();
  return result.join('\n');
}

/**
 * 把 `**关键词**：内容` 这种行转成带语义 class 的 HTML，
 * 让 CSS 能把它们格式化成结构清晰的 key-value 卡片。
 */
function enhanceStructuredBlocks(html: string, ctx?: RenderContext): string {
  let result = html;

  // KV 行转换（改哪里/怎么改/为什么/预期效果 等）
  result = result.replace(
    /<p><strong>([^<]{1,16})<\/strong>[：:]\s*([\s\S]*?)<\/p>/g,
    (_match, key: string, value: string) => {
      const cleanValue = value.replace(/^<br\s*\/?>\s*/, '').trim();
      return `<div class="prose-kv"><span class="prose-kv__key">${key.trim()}</span><span class="prose-kv__val">${cleanValue}</span></div>`;
    }
  );

  // 先做封面评分卡（精确匹配表头关键词，不会误伤）
  result = transformCoverScorecard(result, ctx);

  // 总评总览表格 → 维度条组件
  result = transformOverviewScoreTable(result);

  // 建议卡片：h3 标题含"建议"→ 操作卡片
  result = transformAdviceCards(result);

  // 故事线时间轴
  result = transformStoryTimeline(result);

  // 用标记式方法处理章节级区块（避免嵌套 regex）
  result = transformSectionBlocks(result);

  return result;
}

/**
 * 总评总览章节中的 6 维度表格 → 维度进度条组件
 */
function transformOverviewScoreTable(html: string): string {
  return html.replace(
    /(<h2[^>]*>\s*总评总览\s*<\/h2>\s*(?:<p>[\s\S]*?<\/p>\s*)*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g,
    (_match, before: string, table: string) => {
      const rows = parseTableRows(table);
      if (rows.length < 3) return _match;

      let dimsHtml = '';
      for (const cells of rows) {
        if (cells.length < 4) continue;
        const name = stripHtml(cells[0]);
        const scoreStr = stripHtml(cells[1]);
        const evidence = stripHtml(cells[2]);
        const comment = stripHtml(cells[3]);

        const score = parseFloat(scoreStr) || 0;
        const pct = Math.min(100, Math.round((score / 10) * 100));

        let barColor = '#3b82f6';
        if (score >= 8) barColor = '#22c55e';
        else if (score >= 6) barColor = '#3b82f6';
        else if (score >= 4) barColor = '#f59e0b';
        else barColor = '#ef4444';

        dimsHtml += `<div class="ov-dim">
  <div class="ov-dim__head">
    <span class="ov-dim__name">${name}</span>
    <span class="ov-dim__score" style="color:${barColor}">${scoreStr}</span>
  </div>
  <div class="ov-dim__bar"><div class="ov-dim__fill" style="width:${pct}%;background:${barColor}"></div></div>
  <div class="ov-dim__body">
    <span class="ov-dim__evidence">${evidence}</span>
    <span class="ov-dim__comment">${comment}</span>
  </div>
</div>`;
      }

      return `${before}<div class="ov-dims-wrap">${dimsHtml}</div>`;
    }
  );
}

/**
 * 「建议一/二/三」→ 操作卡片
 * 识别 h3 标题含"建议"，后面跟着的 prose-kv 组构成卡片体
 */
function transformAdviceCards(html: string): string {
  return html.replace(
    /(<h3[^>]*>[\s\S]*?建议[\s\S]*?<\/h3>)([\s\S]*?)(?=<h[23]|<hr|<div class="cover-panel|$)/g,
    (_match, heading: string, body: string) => {
      const titleMatch = heading.match(/>([^<]+)</);
      const title = titleMatch ? titleMatch[1].trim() : '建议';
      return `<div class="advice-card">
  <div class="advice-card__header">${title}</div>
  <div class="advice-card__body">${body}</div>
</div>`;
    }
  );
}

/**
 * 故事线×观众体验中的时间段，区分亮点段（加粗）和普通段
 * 加粗的 [时间] [标签] 行 → 亮点行
 * 普通的 [时间] [标签] | 行 → 淡化行
 */
function transformStoryTimeline(html: string): string {
  // 匹配"故事线×观众体验"章节内的时间段格式
  return html.replace(
    /(<h2[^>]*>[\s\S]*?故事线[\s\S]*?<\/h2>)([\s\S]*?)(?=<hr|<h2|$)/g,
    (_match, heading: string, body: string) => {
      // 把加粗的时间段变成高亮时间线条目
      let timeline = body.replace(
        /<p><strong>\[(\d{2}:\d{2}[-–]\d{2}:\d{2})\]\s*\[([^\]]+)\]<\/strong><br\s*\/?>\s*([\s\S]*?)<\/p>/g,
        (_m, time: string, tag: string, desc: string) => {
          const tagClass = tag.includes('钩子') ? 'hook' :
            tag.includes('回报') || tag.includes('反转') ? 'payoff' :
            tag.includes('兑现') ? 'payoff' : 'neutral';
          return `<div class="tl-item tl-item--highlight tl-item--${tagClass}">
  <span class="tl-item__time">${time}</span>
  <span class="tl-item__tag">${tag}</span>
  <div class="tl-item__desc">${desc.trim()}</div>
</div>`;
        }
      );

      // 普通时间段行（非加粗的 [时间] [标签] | 描述 | 体验）
      timeline = timeline.replace(
        /<p>\[(\d{2}:\d{2}[-–]\d{2}:\d{2})\]\s*\[([^\]]+)\]\s*\|\s*(.*?)\s*\|\s*(.*?)<\/p>/g,
        (_m, time: string, tag: string, desc: string, feel: string) => {
          const tagClass = tag.includes('冷场') ? 'cold' :
            tag.includes('结尾') ? 'cold' :
            tag.includes('铺垫') ? 'setup' : 'neutral';
          return `<div class="tl-item tl-item--${tagClass}">
  <span class="tl-item__time">${time}</span>
  <span class="tl-item__tag">${tag}</span>
  <span class="tl-item__brief">${desc}</span>
  <span class="tl-item__feel">${feel}</span>
</div>`;
        }
      );

      return `${heading}<div class="story-timeline">${timeline}</div>`;
    }
  );
}

/**
 * 安全的章节级区块处理：先拆分成 h2 段，再逐段标记。
 * 避免嵌套 regex 导致 div 互相包含。
 */
function transformSectionBlocks(html: string): string {
  // 收集所有 h1-h2 标题位置作为段落边界
  const headingPattern = /<h[12][^>]*>[^<]*<\/h[12]>/g;
  const allHeadings: { index: number; title: string; level: number }[] = [];
  let m;
  while ((m = headingPattern.exec(html)) !== null) {
    const titleText = m[0].replace(/<[^>]*>/g, '').trim();
    const levelMatch = m[0].match(/<h([12])/);
    allHeadings.push({ index: m.index, title: titleText, level: levelMatch ? parseInt(levelMatch[1]) : 2 });
  }

  if (allHeadings.length === 0) return html;

  const sectionMap: Record<string, string> = {
    '亮点深拆': 'insight-section insight-section--highlight',
    '问题诊断': 'insight-section insight-section--problem',
    '可复用的认知': 'cognition-section',
    '延伸参考': 'info-box info-box--reference',
    '故事速览': 'info-box info-box--synopsis',
  };

  const keywords = Object.keys(sectionMap);

  const sections: { start: number; end: number; cls: string; title: string }[] = [];
  for (let i = 0; i < allHeadings.length; i++) {
    const pos = allHeadings[i];
    const matchedKey = keywords.find((k) => pos.title.includes(k));
    if (!matchedKey) continue;

    const start = pos.index;
    const end = i + 1 < allHeadings.length ? allHeadings[i + 1].index : html.length;

    sections.push({ start, end, cls: sectionMap[matchedKey], title: matchedKey });
  }

  // 从后往前插入 wrapper，避免偏移
  for (let i = sections.length - 1; i >= 0; i--) {
    const sec = sections[i];
    let content = html.slice(sec.start, sec.end);

    // 处理「可复用的认知」中的金句卡片
    if (sec.title === '可复用的认知') {
      content = content.replace(
        /<p><strong>([\s\S]*?)<\/strong><br\s*\/?>\s*([\s\S]*?)<\/p>/g,
        (_m, quote: string, explain: string) => {
          return `<div class="cognition-card">
  <blockquote class="cognition-card__quote">${quote.trim()}</blockquote>
  <p class="cognition-card__explain">${explain.trim()}</p>
</div>`;
        }
      );
    }

    // 去掉尾部的 <hr>
    content = content.replace(/<hr\s*\/?>\s*$/, '');

    html = html.slice(0, sec.start)
      + `<div class="${sec.cls}">${content}</div>`
      + html.slice(sec.end);
  }

  return html;
}

/**
 * 把封面评分卡的原始 table 转成更丰富的语义 HTML 组件。
 *
 * 识别 h2 标题（总评/六维评分/红线扫描/封面特征速览）后紧跟的 table，
 * 将其包裹在 .cover-panel 容器中，并对不同类型的表格进行差异化渲染。
 */
function transformCoverScorecard(html: string): string {
  // 「总评」— 提取为评级卡片
  html = html.replace(
    /(<h2[^>]*>\s*总评\s*<\/h2>\s*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g,
    (_match, heading: string, table: string) => {
      const rows = parseTableRows(table);
      let grade = '';
      let clickScore = '';
      let redLines = '';
      let upgrade = '';
      let chain = '';

      for (const [key, val] of rows) {
        const k = stripHtml(key);
        if (k === '最终评级') grade = stripHtml(val).replace(/\s*级\s*$/, '');
        else if (k.includes('点击冲动')) clickScore = stripHtml(val);
        else if (k.includes('红线')) redLines = stripHtml(val);
        else if (k.includes('破格')) upgrade = stripHtml(val);
        else if (k.includes('链路')) chain = stripHtml(val);
      }

      const gradeLetter = grade.replace(/\s*级?\s*$/, '').trim();
      const gradeClass = gradeLetter.toLowerCase().replace('+', 'p');

      return `<div class="cover-panel cover-panel--hero">
${heading}
<div class="cover-hero-grid">
  <div class="cover-grade-showcase cover-grade-showcase--${gradeClass}">
    <span class="cover-grade-letter">${gradeLetter}</span>
    <span class="cover-grade-label">级</span>
  </div>
  <div class="cover-hero-stats">
    <div class="cover-stat">
      <span class="cover-stat__label">点击冲动</span>
      <span class="cover-stat__value">${clickScore}</span>
    </div>
    <div class="cover-stat">
      <span class="cover-stat__label">红线命中</span>
      <span class="cover-stat__value">${redLines}</span>
    </div>
    <div class="cover-stat">
      <span class="cover-stat__label">破格升级</span>
      <span class="cover-stat__value">${upgrade || '无'}</span>
    </div>
  </div>
</div>
${chain ? `<div class="cover-chain"><span class="cover-chain__label">评级链路</span><span class="cover-chain__path">${chain}</span></div>` : ''}
</div>`;
    }
  );

  // 「六维评分」— 每行变为带进度条的维度卡
  html = html.replace(
    /(<h2[^>]*>\s*六维评分\s*<\/h2>\s*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g,
    (_match, heading: string, table: string) => {
      const rows = parseTableRows(table);
      let dimensionsHtml = '';

      for (const cells of rows) {
        if (cells.length < 4) continue;
        const name = stripHtml(cells[0]);
        const maxStr = stripHtml(cells[1]);
        const scoreStr = stripHtml(cells[2]);
        const note = stripHtml(cells[3]);

        const max = parseFloat(maxStr) || 2;
        const score = parseFloat(scoreStr) || 0;
        const pct = Math.min(100, Math.round((score / max) * 100));

        let barColor = 'var(--accent)';
        if (pct >= 90) barColor = '#22c55e';
        else if (pct >= 70) barColor = '#3b82f6';
        else if (pct >= 50) barColor = '#f59e0b';
        else barColor = '#ef4444';

        dimensionsHtml += `<div class="cover-dim">
  <div class="cover-dim__head">
    <span class="cover-dim__name">${name}</span>
    <span class="cover-dim__score">${scoreStr}<span class="cover-dim__max">/${maxStr}</span></span>
  </div>
  <div class="cover-dim__bar"><div class="cover-dim__fill" style="width:${pct}%;background:${barColor}"></div></div>
  <p class="cover-dim__note">${note}</p>
</div>`;
      }

      return `<div class="cover-panel cover-panel--dims">
${heading}
<div class="cover-dims-grid">${dimensionsHtml}</div>
</div>`;
    }
  );

  // 「红线扫描」— 通过/不通过清单
  html = html.replace(
    /(<h2[^>]*>\s*红线扫描\s*<\/h2>\s*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g,
    (_match, heading: string, table: string) => {
      const rows = parseTableRows(table);
      let itemsHtml = '';

      for (const cells of rows) {
        if (cells.length < 4) continue;
        const type = stripHtml(cells[0]);
        const line = stripHtml(cells[1]);
        const hitRaw = stripHtml(cells[2]);
        const note = stripHtml(cells[3]);

        const passed = hitRaw.includes('❌') || hitRaw.includes('否') || hitRaw.toLowerCase() === 'no';
        const icon = passed
          ? '<svg class="cover-rl__icon cover-rl__icon--pass" viewBox="0 0 16 16"><path d="M8 1a7 7 0 110 14A7 7 0 018 1zm3.36 4.65a.5.5 0 00-.71 0L7.18 9.12 5.35 7.29a.5.5 0 10-.7.71l2.18 2.18a.5.5 0 00.7 0l3.83-3.83a.5.5 0 000-.7z" fill="currentColor"/></svg>'
          : '<svg class="cover-rl__icon cover-rl__icon--fail" viewBox="0 0 16 16"><path d="M8 1a7 7 0 110 14A7 7 0 018 1zm2.83 4.17a.5.5 0 00-.71 0L8 7.29 5.88 5.17a.5.5 0 10-.71.71L7.29 8l-2.12 2.12a.5.5 0 10.71.71L8 8.71l2.12 2.12a.5.5 0 10.71-.71L8.71 8l2.12-2.12a.5.5 0 000-.71z" fill="currentColor"/></svg>';

        const severity = type === '强' ? 'severe' : 'normal';
        itemsHtml += `<div class="cover-rl cover-rl--${severity} ${passed ? 'cover-rl--pass' : 'cover-rl--fail'}">
  ${icon}
  <span class="cover-rl__name">${line}</span>
  <span class="cover-rl__tag cover-rl__tag--${severity}">${type}</span>
  <span class="cover-rl__note">${note}</span>
</div>`;
      }

      return `<div class="cover-panel cover-panel--redlines">
${heading}
<div class="cover-rl-list">${itemsHtml}</div>
</div>`;
    }
  );

  // 「封面特征速览」— key-value 网格
  html = html.replace(
    /(<h2[^>]*>\s*封面特征速览\s*<\/h2>\s*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g,
    (_match, heading: string, table: string) => {
      const rows = parseTableRows(table);
      let gridHtml = '';

      for (const cells of rows) {
        if (cells.length < 2) continue;
        const key = stripHtml(cells[0]);
        const val = stripHtml(cells[1]);
        gridHtml += `<div class="cover-feat">
  <dt class="cover-feat__key">${key}</dt>
  <dd class="cover-feat__val">${val}</dd>
</div>`;
      }

      return `<div class="cover-panel cover-panel--features">
${heading}
<dl class="cover-feat-grid">${gridHtml}</dl>
</div>`;
    }
  );

  return html;
}

function stripHtml(value: string): string {
  return load(`<div>${value || ''}</div>`).root().text().trim();
}

function parseTableRows(tableHtml: string): string[][] {
  const $ = load(tableHtml || '');
  const rows: string[][] = [];

  const candidates = $('tbody tr').length > 0 ? $('tbody tr') : $('tr');
  candidates.each((_, row) => {
    const cells: string[] = [];
    $(row)
      .find('th, td')
      .each((__, cell) => {
        cells.push($(cell).html()?.trim() || '');
      });
    if (cells.length > 0) rows.push(cells);
  });

  return rows;
}

export interface RenderContext {
  vid?: string;
  contentKind?: string;
}

export function renderMarkdown(md: string, ctx?: RenderContext): string {
  const preprocessed = convertTimelineToTable(md || '');
  const headings = extractMarkdownHeadings(preprocessed);
  let html = marked.parse(preprocessed) as string;
  html = addHeadingIds(html, headings);
  html = enhanceStructuredBlocks(html, ctx);

  // 封面图注入：在 cover-panel--hero 的 hero-grid 之前插入缩略图
  if (ctx?.vid) {
    const thumbUrl = `https://i.ytimg.com/vi/${ctx.vid}/maxresdefault.jpg`;
    html = html.replace(
      '<div class="cover-hero-grid">',
      `<div class="cover-hero-grid"><img class="cover-thumb" src="${thumbUrl}" alt="封面" loading="lazy" onerror="this.src='https://i.ytimg.com/vi/${ctx.vid}/hqdefault.jpg'"/>`
    );
  }

  return html;
}
