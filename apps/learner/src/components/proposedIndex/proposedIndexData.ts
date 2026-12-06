import type { Extraction } from '../../api/documents';

export type ExtractionBlock = Extraction['blocks'][number];

export type ProposedSection = {
  id: string;
  index: number;
  title: string;
  topic: string;
  pages: number[];
  pageRangeLabel: string;
  blocksCount: number;
  charCount: number;
  preview: string;
  blocks: ExtractionBlock[];
};

export function extractTopic(text: string, defaultTopic: string): string {
  if (!text) return defaultTopic;
  const lines = text.split('\n');
  for (const rawLine of lines) {
    const cleaned = rawLine
      .replace(/^[\s#*_\-–—=>0-9.)]+/, '')
      .replace(/^[A-Za-z0-9]\)\s*/, '')
      .trim();
    if (cleaned.length >= 3) {
      if (cleaned.length <= 80) return cleaned;
      const sub = cleaned.slice(0, 77);
      const lastSpace = sub.lastIndexOf(' ');
      return (lastSpace > 30 ? sub.slice(0, lastSpace) : sub).trimEnd() + '…';
    }
  }
  return defaultTopic;
}

export function formatPageRange(pages: number[]): string {
  if (pages.length === 0) return 'Senza pagina';
  if (pages.length === 1) return `Pagina ${pages[0]}`;
  const min = Math.min(...pages);
  const max = Math.max(...pages);
  return min === max ? `Pagina ${min}` : `Pagine ${min}–${max}`;
}

export function getSectionBadge(section: ProposedSection): 'Capitolo' | 'Paragrafo' | null {
  const h = section.blocks.find(
    (b) =>
      b.kind === 'section_header' || b.kind === 'title' || Boolean(b.section && b.section.trim()),
  );
  if (!h && !section.topic) return null;
  const t = (h?.section || section.topic || '').trim().toLowerCase();
  const k = h?.kind?.toLowerCase() || '';
  if (t.startsWith('capitolo') || k === 'title' || (h?.level === 1 && !/^\d+\.\d+/.test(t))) {
    return 'Capitolo';
  }
  if (
    t.startsWith('paragrafo') ||
    k === 'section_header' ||
    (h?.level !== undefined && h.level > 1) ||
    /^\d+\.\d+/.test(t)
  ) {
    return 'Paragrafo';
  }
  return 'Capitolo';
}

export function buildProposedSections(blocks: ExtractionBlock[]): ProposedSection[] {
  if (!blocks || blocks.length === 0) return [];

  const hasSections = blocks.some((b) => Boolean(b.section && b.section.trim()));
  const groups: ExtractionBlock[][] = [];
  let currentGroup: ExtractionBlock[] = [];
  let currentSection: string | undefined = undefined;
  let currentPage: number | null | undefined = undefined;

  for (const block of blocks) {
    const bPage = block.page ?? null;
    const bSection = block.section?.trim();
    const isHeader = block.kind === 'section_header' || block.kind === 'title';

    let isNew = false;
    if (currentGroup.length === 0) {
      isNew = false;
    } else if (hasSections) {
      isNew = isHeader || (bSection !== undefined && bSection !== currentSection);
    } else {
      isNew =
        !(bPage !== null && currentPage !== null && bPage === currentPage) &&
        !(bPage === null && currentPage === null && currentGroup.length < 4);
    }

    if (isNew) {
      groups.push(currentGroup);
      currentGroup = [block];
      currentSection = bSection;
      currentPage = bPage;
    } else {
      currentGroup.push(block);
      if (!currentSection && bSection) currentSection = bSection;
      if (currentPage === undefined) currentPage = bPage;
    }
  }
  if (currentGroup.length > 0) groups.push(currentGroup);

  return groups.map((grp, idx) => {
    const index = idx + 1;
    const pages = Array.from(
      new Set(grp.map((b) => b.page).filter((p): p is number => p !== null && p !== undefined)),
    ).sort((a, b) => a - b);
    const pageRangeLabel = formatPageRange(pages);

    const sectionName = grp.find((b) => b.section && b.section.trim())?.section?.trim();
    let topic: string;
    if (sectionName) {
      topic = sectionName;
    } else {
      const first = grp.find((b) => b.text.trim().length > 0) ?? grp[0];
      const defaultTopic = first?.label?.trim() || `Argomento ${index}`;
      topic = extractTopic(first?.text ?? '', defaultTopic);
    }

    const title =
      pages.length > 0
        ? `Sezione ${index} · ${pageRangeLabel} — ${topic}`
        : `Sezione ${index} — ${topic}`;

    const blocksCount = grp.length;
    const charCount = grp.reduce((acc, b) => acc + (b.text?.length ?? 0), 0);
    const combined = grp
      .map((b) => b.text?.trim() ?? '')
      .filter(Boolean)
      .join(' ')
      .replace(/\s+/g, ' ');
    const preview = combined.length > 150 ? `${combined.slice(0, 147).trimEnd()}…` : combined;

    return {
      id: `section-${index}`,
      index,
      title,
      topic,
      pages,
      pageRangeLabel,
      blocksCount,
      charCount,
      preview,
      blocks: grp,
    };
  });
}

export type PageGroup = {
  page: number | null;
  label: string;
  blocks: ExtractionBlock[];
  charCount: number;
  blockCount: number;
  warnings: string[];
  hasFigures: boolean;
};

export function buildPageGroups(blocks: ExtractionBlock[], warnings: string[] = []): PageGroup[] {
  const map = new Map<number | null, ExtractionBlock[]>();
  for (const block of blocks) {
    const pageKey = block.page ?? null;
    const existing = map.get(pageKey) ?? [];
    existing.push(block);
    map.set(pageKey, existing);
  }

  const sortedKeys = Array.from(map.keys()).sort((a, b) => {
    if (a === null) return 1;
    if (b === null) return -1;
    return a - b;
  });

  return sortedKeys.map((pageKey) => {
    const pageBlocks = map.get(pageKey) ?? [];
    const charCount = pageBlocks.reduce((acc, b) => acc + (b.text?.length ?? 0), 0);
    const blockCount = pageBlocks.length;
    const label = pageKey !== null ? `Pagina ${pageKey}` : 'Senza pagina';

    const pageWarnings = warnings.filter((w) => {
      if (pageKey === null) return false;
      const lower = w.toLowerCase();
      return (
        lower.includes(`pagina ${pageKey}`) ||
        lower.includes(`p. ${pageKey}`) ||
        lower.includes(`p.${pageKey}`)
      );
    });

    const hasFigures =
      pageWarnings.some((w) => w.toLowerCase().includes('figura')) ||
      pageBlocks.some(
        (b) =>
          (b.label ?? '').toLowerCase().includes('picture') ||
          (b.label ?? '').toLowerCase().includes('figura'),
      );

    return {
      page: pageKey,
      label,
      blocks: pageBlocks,
      charCount,
      blockCount,
      warnings: pageWarnings,
      hasFigures,
    };
  });
}
