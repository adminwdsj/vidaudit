import { load } from 'cheerio';
import { marked } from 'marked';
import { parseTimestampToSeconds } from './detail-media';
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

function escapeHtml(value: string): string {
  return String(value || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function normalizeStoryLeadText(value: string): string {
  return String(value || '')
    .replace(/[`*]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function firstSentence(value: string): string {
  const normalized = normalizeStoryLeadText(value);
  const matched = normalized.match(/^(.+?[。！？!?])/);
  if (matched?.[1]) return matched[1].trim();
  return normalized;
}

function extractAudienceText(value: string): string {
  const normalized = normalizeStoryLeadText(value).replace(/^\|\s*/, '');
  return normalized.replace(/^观众(?:状态)?[：:]/, '').trim();
}

function transformAdviceMarkdown(md: string): string {
  return (md || '').replace(
    /(###\s*建议[^\n]*\n)([\s\S]*?)(?=\n---\s*\n|\n###\s|\n##\s|$)/g,
    (_match, heading: string, body: string) => {
      const normalizedBody = body.replace(
        /^\*\*([^*\n]{1,16})\*\*[：:]\s*(.+)$/gm,
        (_line, key: string, value: string) => `<div class="prose-kv"><span class="prose-kv__key">${escapeHtml(key.trim())}</span><span class="prose-kv__val">${escapeHtml(value.trim())}</span></div>`
      );
      return `${heading}${normalizedBody}`;
    }
  );
}

function transformStoryTimelineMarkdown(md: string): string {
  return (md || '').replace(
    /(##\s*故事线×观众体验\s*\n+)([\s\S]*?)(?=\n---\s*\n|\n##\s|$)/g,
    (_match, heading: string, body: string) => {
      const lines = body.split(/\r?\n/);
      if (lines.every((line) => !line.trim())) return `${heading}${body}`;

      const rows: Array<{ time: string; tag: string; summary: string; audience: string; note: string; tone: string }> = [];
      let current: { time: string; tag: string; summary: string; audience: string; note: string[]; tone: string } | null = null;
      let hasStructuredStory = false;

      const getTone = (tag: string) => {
        if (tag.includes('钩子')) return 'hook';
        if (tag.includes('回报') || tag.includes('反转') || tag.includes('高潮') || tag.includes('兑现')) return 'payoff';
        if (tag.includes('低谷') || tag.includes('冷场') || tag.includes('结尾')) return 'cold';
        if (tag.includes('铺垫')) return 'setup';
        return 'neutral';
      };

      const flush = () => {
        if (!current) return;
        rows.push({
          time: current.time,
          tag: current.tag,
          summary: current.summary || '—',
          audience: current.audience || '—',
          note: current.note.join(' ').trim(),
          tone: current.tone,
        });
        current = null;
      };

      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (!line) continue;
        const normalized = normalizeStoryLeadText(line);
        const matched = normalized.match(/^\[([^\]]+)\]\s*\[([^\]]+)\]\s*(.*)$/);
        if (matched) {
          hasStructuredStory = true;
          flush();
          const tail = matched[3].trim().replace(/^\|\s*/, '');
          const parts = tail.split('|').map((part) => part.trim()).filter(Boolean);
          current = {
            time: matched[1].trim(),
            tag: matched[2].trim(),
            summary: parts[0] || '',
            audience: parts[1] ? extractAudienceText(parts[1]) : '',
            note: parts.slice(2),
            tone: getTone(matched[2].trim()),
          };
          continue;
        }

        if (current) {
          const audienceOnly = normalized.match(/^\|?\s*观众(?:状态)?[：:](.+)$/);
          if (audienceOnly) {
            current.audience = extractAudienceText(audienceOnly[0]);
            continue;
          }
          current.note.push(normalized);
        }
      }

      flush();
      if (!hasStructuredStory || rows.length === 0) return `${heading}${body}`;

      const tableRows = rows.map((row) => `<tr class="story-table__row story-table__row--${row.tone}"><td>${escapeHtml(row.time)}</td><td>${escapeHtml(row.tag)}</td><td>${escapeHtml(row.summary)}</td><td>${escapeHtml(row.audience)}</td><td>${escapeHtml(row.note || '—')}</td></tr>`).join('');
      return `${heading}<div class="story-table-wrap"><table class="story-table"><thead><tr><th>时间</th><th>标签</th><th>发生了什么</th><th>观众体验</th><th>说明</th></tr></thead><tbody>${tableRows}</tbody></table></div>`;
    }
  );
}

/**
 * 对正文里的结构化段落做轻量预处理：
 * 1. 只在建议区内部把 `**键**：值` 转成原生 HTML，避免误伤其他章节
 * 2. 再把故事线区预先转成稳定的结构化条目
 */
function normalizeArchitectureMarkdown(md: string): string {
  return (md || '').replace(
    /(^-\s*架构:\s*.+$\n?-\s*story:\s*.+$)/m,
    (match) => {
      const lines = match.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
      if (lines.length < 2) return match;
      const arch = lines[0].replace(/^-\s*架构:\s*/, '').trim();
      const parts = lines[1].replace(/^-\s*/, '').split('|').map((part) => part.trim()).filter(Boolean);
      const rows = [
        ['架构', arch],
        ...parts.map((part) => {
          const [key, ...rest] = part.split(':');
          return [key.trim(), rest.join(':').trim()];
        }),
      ];
      const htmlRows = rows.map(([key, value], index) => {
        const cells = [`<div class="architecture-grid__cell"><span class="architecture-grid__label">${escapeHtml(key || '项目')}</span><span class="architecture-grid__value">${escapeHtml(value || '—')}</span></div>`];
        const next = rows[index + 1];
        if (next) {
          cells.push(`<div class="architecture-grid__cell"><span class="architecture-grid__label">${escapeHtml(next[0] || '项目')}</span><span class="architecture-grid__value">${escapeHtml(next[1] || '—')}</span></div>`);
        }
        return index % 2 === 0 ? `<div class="architecture-grid__row">${cells.join('')}</div>` : '';
      }).filter(Boolean).join('');
      return `## 架构总览\n\n<div class="architecture-grid">${htmlRows}</div>\n`;
    }
  );
}

function normalizeStructuredMarkdown(md: string): string {
  const withAdviceBlocks = transformAdviceMarkdown(md || '');
  const withArchitecture = normalizeArchitectureMarkdown(withAdviceBlocks);
  return transformStoryTimelineMarkdown(withArchitecture);
}

/**
 * 把 `**关键词**：内容` 这种行转成带语义 class 的 HTML，
 * 让 CSS 能把它们格式化成结构清晰的 key-value 卡片。
 */
function enhanceStructuredBlocks(html: string, ctx?: RenderContext): string {
  let result = html;

  // 先做封面评分卡（精确匹配表头关键词，不会误伤）
  result = transformCoverScorecard(result);

  // 详情页顶部已提供独立评分卡时，正文不再重复插入旧版总评维度条
  if (ctx?.hideOverviewScoreTable) {
    result = removeOverviewScoreTable(result);
  } else {
    result = transformOverviewScoreTable(result);
  }

  // 建议卡片：h3 标题含"建议"→ 操作卡片
  result = transformAdviceCards(result);

  // 故事线：若还没被标准表格化，再走 fallback
  result = result.replace(
    /(<h2[^>]*>[\s\S]*?故事线[\s\S]*?<\/h2>)([\s\S]*?)(?=<hr|<h2|$)/g,
    (sectionMatch, heading: string, body: string) => {
      if (body.includes('story-table')) return sectionMatch;
      return transformStoryTimeline(`${heading}${body}`);
    }
  );

  result = transformHeatmapSupplement(result);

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

function removeOverviewScoreTable(html: string): string {
  return html.replace(
    /(<h2[^>]*>\s*总评总览\s*<\/h2>\s*(?:<p>[\s\S]*?<\/p>\s*)*)((?:<[^>]*>\s*)*<table[\s\S]*?<\/table>)/g,
    (_match, before: string) => before
  );
}

function transformHeatmapSupplement(html: string): string {
  return html.replace(
    /(<h3[^>]*>\s*重播热点校准补充\s*<\/h3>\s*<p>[^<]*<\/p>\s*)([\s\S]*?)(?=<h2|<hr|$)/g,
    (_match, heading: string, body: string) => {
      const blocks = body
        .split(/<p>\s*<strong>|<p>\s*【|<p>\s*\*\*关于|<hr\s*\/?>/)
        .map((chunk) => chunk.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim())
        .filter(Boolean);
      if (blocks.length === 0) return `${heading}${body}`;
      const rows = blocks.map((chunk) => {
        const titleMatch = chunk.match(/^([^：:]+)[：:]/);
        const title = titleMatch?.[1]?.trim() || '补充项';
        const detail = chunk.replace(/^([^：:]+)[：:]/, '').trim() || '—';
        return `<tr><td>${escapeHtml(title)}</td><td>${escapeHtml(detail)}</td></tr>`;
      }).join('');
      return `${heading}<div class="heatmap-table-wrap"><table class="heatmap-table"><thead><tr><th>校准项</th><th>说明</th></tr></thead><tbody>${rows}</tbody></table></div>`;
    }
  );
}

/**
 * 「建议一/二/三」→ 操作卡片
 * 识别 h3 标题含"建议"，后面跟着的 prose-kv 组构成卡片体
 */
function transformAdviceCards(html: string): string {
  return html.replace(
    /(<h3[^>]*>[^<]*建议[^<]*<\/h3>)([\s\S]*?)(?=<h[23]|<hr|<div class="cover-panel|$)/g,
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
  return html.replace(
    /(<h2[^>]*>[\s\S]*?故事线[\s\S]*?<\/h2>)([\s\S]*?)(?=<hr|<h2|$)/g,
    (_match, heading: string, body: string) => {
      const $ = load(`<div class="story-timeline-source">${body}</div>`);
      const blocks = $('.story-timeline-source').children().toArray();
      const rows: Array<{ time: string; tag: string; summary: string; audience: string; note: string; tone: string }> = [];
      let pendingItem: {
        time: string;
        tag: string;
        summary: string;
        audience: string;
        note: string[];
        tone: string;
      } | null = null;

      function normalizeInlineText(raw: string): string {
        return raw
          .replace(/<br\s*\/?>/gi, ' ')
          .replace(/<[^>]+>/g, '')
          .replace(/[`*_]/g, '')
          .replace(/\s+/g, ' ')
          .trim();
      }

      function getTone(tag: string): string {
        if (tag.includes('钩子')) return 'hook';
        if (tag.includes('回报') || tag.includes('反转') || tag.includes('高潮') || tag.includes('兑现')) return 'payoff';
        if (tag.includes('低谷') || tag.includes('冷场') || tag.includes('结尾')) return 'cold';
        if (tag.includes('铺垫')) return 'setup';
        return 'neutral';
      }

      function parseTimelineLead(rawHtml: string) {
        const text = normalizeInlineText(rawHtml);
        const matched = text.match(/^\[([^\]]+)\]\s*\[([^\]]+)\]\s*(.*)$/);
        if (!matched) return null;
        const tail = matched[3].trim().replace(/^\|\s*/, '');
        const parts = tail.split('|').map((part) => part.trim()).filter(Boolean);
        return {
          time: matched[1].trim(),
          tag: matched[2].trim(),
          summary: parts[0] || '',
          audience: parts[1]?.replace(/^观众[：:]/, '').trim() || '',
          note: parts.slice(2),
        };
      }

      const flushPending = () => {
        if (!pendingItem) return;
        rows.push({
          time: pendingItem.time,
          tag: pendingItem.tag,
          summary: pendingItem.summary || '—',
          audience: pendingItem.audience || '—',
          note: pendingItem.note.join(' ').trim() || '—',
          tone: pendingItem.tone,
        });
        pendingItem = null;
      };

      for (const block of blocks) {
        const tagName = block.tagName?.toLowerCase();
        if (!tagName) continue;
        const htmlContent = $(block).html() || '';
        const textContent = $(block).text() || '';
        const lead = parseTimelineLead(htmlContent || textContent);

        if (lead) {
          flushPending();
          pendingItem = {
            time: lead.time,
            tag: lead.tag,
            summary: lead.summary,
            audience: lead.audience,
            note: lead.note,
            tone: getTone(lead.tag),
          };
          continue;
        }

        if (pendingItem) {
          const normalized = normalizeInlineText(htmlContent || textContent);
          if (normalized) pendingItem.note.push(normalized);
        }
      }

      flushPending();
      if (rows.length === 0) return `${heading}${body}`;
      const tableRows = rows.map((row) => `<tr class="story-table__row story-table__row--${row.tone}"><td>${escapeHtml(row.time)}</td><td>${escapeHtml(row.tag)}</td><td>${escapeHtml(row.summary)}</td><td>${escapeHtml(row.audience)}</td><td>${escapeHtml(row.note)}</td></tr>`).join('');
      return `${heading}<div class="story-table-wrap"><table class="story-table"><thead><tr><th>时间</th><th>标签</th><th>发生了什么</th><th>观众体验</th><th>说明</th></tr></thead><tbody>${tableRows}</tbody></table></div>`;
    }
  );
}

/**
 * 安全的章节级区块处理：先拆分成 h2 段，再逐段标记。
 * 避免嵌套 regex 导致 div 互相包含。
 */
function splitSynopsisParagraphs(html: string): string {
  return html.replace(/<p>([\s\S]*?)<\/p>/, (_match, inner: string) => {
    const textOnly = inner.replace(/<[^>]+>/g, '').trim();
    if (!textOnly || textOnly.length < 90) return `<p>${inner}</p>`;

    const sentences = inner.match(/[^。！？!?]+[。！？!?]?/g)?.map((part) => part.trim()).filter(Boolean) ?? [];
    if (sentences.length < 3) return `<p>${inner}</p>`;

    const targetChunks = Math.min(3, sentences.length);
    const chunkSize = Math.ceil(sentences.length / targetChunks);
    const chunks: string[] = [];

    for (let i = 0; i < sentences.length; i += chunkSize) {
      const chunk = sentences.slice(i, i + chunkSize).join('');
      if (chunk.trim()) chunks.push(`<p>${chunk}</p>`);
    }

    return chunks.join('');
  });
}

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
    '故事速览': 'info-box info-box--synopsis',
    '故事线×观众体验': 'info-box info-box--timeline',
    '亮点深拆': 'insight-section insight-section--highlight',
    '问题诊断': 'insight-section insight-section--problem',
    '可复用的认知': 'cognition-section',
    '延伸参考': 'info-box info-box--reference',
  };

  const collapseHintMap: Partial<Record<string, string>> = {
    '故事速览': '先收剧情概括，需要时再展开',
    '故事线×观众体验': '时间轴表格较长，按需展开',
    '亮点深拆': '亮点证据较长，按需展开',
    '可复用的认知': '培训复盘时再展开',
    '延伸参考': '标题 / 标签 / 桥段库，按需展开',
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

    if (sec.title === '故事速览') {
      const headingMatch = content.match(/^(<h[12][^>]*>[\s\S]*?<\/h[12]>)([\s\S]*)$/);
      if (headingMatch) {
        const [, heading, body] = headingMatch;
        content = `${heading}${splitSynopsisParagraphs(body)}`;
      } else {
        content = splitSynopsisParagraphs(content);
      }
    }

    // 去掉尾部的 <hr>
    content = content.replace(/<hr\s*\/?>\s*$/, '');

    const collapseHint = collapseHintMap[sec.title];
    if (collapseHint) {
      const headingMatch = content.match(/^(<h[12][^>]*>[\s\S]*?<\/h[12]>)([\s\S]*)$/);
      if (headingMatch) {
        const [, heading, body] = headingMatch;
        content = `<section class="${sec.cls} article-collapse">${heading}<details class="article-collapse__toggle"><summary><span class="article-collapse__summary-label">按需展开</span><span class="article-collapse__summary-note">${escapeHtml(collapseHint)}</span></summary><div class="article-collapse__body">${body.replace(/^\s+/, '')}</div></details></section>`;
      } else {
        content = `<section class="${sec.cls} article-collapse"><details class="article-collapse__toggle"><summary><span class="article-collapse__summary-label">按需展开</span><span class="article-collapse__summary-note">${escapeHtml(collapseHint)}</span></summary><div class="article-collapse__body">${content}</div></details></section>`;
      }
    } else {
      content = `<div class="${sec.cls}">${content}</div>`;
    }

    html = html.slice(0, sec.start)
      + content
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

function linkifyTimestamps(html: string): string {
  const TIMESTAMP_TOKEN = /(^|[^\w>"'=])((?:\d{1,2}:)?\d{1,2}:\d{2})(?![^<]*>|\d)/g;
  return html.replace(TIMESTAMP_TOKEN, (_match, prefix: string, timestamp: string) => {
    const seconds = parseTimestampToSeconds(timestamp);
    if (!Number.isFinite(seconds)) return `${prefix}${timestamp}`;
    return `${prefix}<button type="button" class="timestamp-link" data-seek-seconds="${seconds}" aria-label="跳转到 ${timestamp}">${timestamp}</button>`;
  });
}

export interface RenderContext {
  vid?: string;
  contentKind?: string;
  hideOverviewScoreTable?: boolean;
  enableTimestampLinks?: boolean;
}

export function renderMarkdown(md: string, ctx?: RenderContext): string {
  const preprocessed = normalizeStructuredMarkdown(md || '');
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

  if (ctx?.enableTimestampLinks) {
    html = linkifyTimestamps(html);
  }

  return html;
}
