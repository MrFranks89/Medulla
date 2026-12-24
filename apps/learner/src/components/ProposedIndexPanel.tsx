import React, { useMemo, useState } from 'react';
import { Pressable, Switch, Text, View } from 'react-native';
import { usePalette, useTheme } from '@formazione/civis-ui/src/ThemeProvider';
import type { Extraction } from '../api/documents';
import {
  buildPageGroups,
  buildProposedSections,
  extractTopic,
  formatPageRange,
  getSectionBadge,
  type ExtractionBlock,
  type PageGroup,
  type ProposedSection,
} from './proposedIndex/proposedIndexData';
import { buildProposedIndexStyles } from './proposedIndex/proposedIndexStyles';

export {
  buildPageGroups,
  buildProposedSections,
  extractTopic,
  formatPageRange,
  getSectionBadge,
  type ExtractionBlock,
  type PageGroup,
  type ProposedSection,
};

export type ProposedIndexPanelProps = {
  extraction: Extraction;
  excludedPages?: number[];
  onTogglePage?: (page: number) => void;
};

export function ProposedIndexPanel({
  extraction,
  excludedPages = [],
  onTogglePage,
}: ProposedIndexPanelProps) {
  const C = usePalette();
  const { dark } = useTheme();
  const localStyles = useMemo(() => buildProposedIndexStyles(C, dark), [C, dark]);
  const [viewMode, setViewMode] = useState<'index' | 'sources'>('index');
  const [expandedSections, setExpandedSections] = useState<Record<string, boolean>>({});
  const [collapsedPages, setCollapsedPages] = useState<Record<string, boolean>>({});

  const sections = useMemo(() => buildProposedSections(extraction.blocks), [extraction.blocks]);

  const pageGroups = useMemo(
    () => buildPageGroups(extraction.blocks, extraction.warnings),
    [extraction.blocks, extraction.warnings],
  );

  const totalPages = useMemo(() => {
    const set = new Set<number>();
    extraction.blocks.forEach((b) => {
      if (b.page !== null && b.page !== undefined) set.add(b.page);
    });
    return set.size;
  }, [extraction.blocks]);

  const totalChars = useMemo(
    () => extraction.blocks.reduce((acc, b) => acc + (b.text?.length ?? 0), 0),
    [extraction.blocks],
  );

  const toggleSection = (id: string) => {
    setExpandedSections((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const sectionCountText = `${sections.length} ${
    sections.length === 1 ? 'sezione individuata' : 'sezioni individuate'
  }`;

  return (
    <View style={localStyles.container}>
      <View style={localStyles.header}>
        <View style={localStyles.headerTextCol}>
          <Text style={localStyles.mainTitle}>
            {`📚 Indice didattico proposto · ${sectionCountText}`}
          </Text>
          <Text style={localStyles.summarySubtitle}>
            {totalPages > 0
              ? `${totalPages} ${totalPages === 1 ? 'pagina coperta' : 'pagine coperte'} · `
              : ''}
            {`${extraction.blocks.length} ${extraction.blocks.length === 1 ? 'blocco totale' : 'blocchi totali'} · ${totalChars.toLocaleString('it-IT')} caratteri`}
          </Text>
        </View>

        <View style={localStyles.tabSwitcher}>
          <Pressable
            accessibilityRole="tab"
            accessibilityLabel="Vista indice strutturato"
            onPress={() => setViewMode('index')}
            style={[localStyles.tabButton, viewMode === 'index' && localStyles.tabButtonActive]}
          >
            <Text
              style={[
                localStyles.tabButtonText,
                viewMode === 'index' && localStyles.tabButtonTextActive,
              ]}
            >
              Indice strutturato
            </Text>
          </Pressable>

          <Pressable
            accessibilityRole="tab"
            accessibilityLabel="Vista testo integrale"
            onPress={() => setViewMode('sources')}
            style={[localStyles.tabButton, viewMode === 'sources' && localStyles.tabButtonActive]}
          >
            <Text
              style={[
                localStyles.tabButtonText,
                viewMode === 'sources' && localStyles.tabButtonTextActive,
              ]}
            >
              Testo fonti completo
            </Text>
          </Pressable>
        </View>
      </View>

      {viewMode === 'index' && (
        <View style={localStyles.sectionsList}>
          {sections.length === 0 ? (
            <Text style={localStyles.emptyText}>
              Nessun blocco di testo rilevato nelle pagine selezionate.
            </Text>
          ) : (
            sections.map((section) => {
              const isExpanded = !!expandedSections[section.id];
              const structuralBadge = getSectionBadge(section);
              return (
                <View key={section.id} style={localStyles.sectionCard}>
                  <View style={localStyles.sectionHeaderRow}>
                    <Text style={localStyles.sectionTitle}>{section.title}</Text>
                  </View>

                  <View style={localStyles.pillRow}>
                    {structuralBadge && (
                      <View style={localStyles.structuralBadge}>
                        <Text style={localStyles.structuralBadgeText}>{structuralBadge}</Text>
                      </View>
                    )}
                    {section.pages.length > 0 && (
                      <View style={localStyles.pageBadge}>
                        <Text style={localStyles.pageBadgeText}>{section.pageRangeLabel}</Text>
                      </View>
                    )}
                    <View style={localStyles.infoPill}>
                      <Text style={localStyles.infoPillText}>
                        {`${section.blocksCount} ${section.blocksCount === 1 ? 'blocco' : 'blocchi'}`}
                      </Text>
                    </View>
                    <View style={localStyles.infoPill}>
                      <Text style={localStyles.infoPillText}>
                        {`${section.charCount.toLocaleString('it-IT')} caratteri`}
                      </Text>
                    </View>
                  </View>

                  <Text style={localStyles.sectionPreview}>{section.preview}</Text>

                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={
                      isExpanded
                        ? `Nascondi blocchi sezione ${section.index}`
                        : `Mostra blocchi sezione ${section.index}`
                    }
                    onPress={() => toggleSection(section.id)}
                    style={localStyles.expandBtn}
                  >
                    <Text style={localStyles.expandBtnText}>
                      {isExpanded
                        ? '▲ Nascondi blocchi inclusi'
                        : `▼ Mostra blocchi inclusi (${section.blocksCount})`}
                    </Text>
                  </Pressable>

                  {isExpanded && (
                    <View style={localStyles.expandedBlocksList}>
                      {section.blocks.map((block) => (
                        <View key={block.id} style={localStyles.subBlockItem}>
                          <Text style={localStyles.subBlockLabel}>
                            {block.page ? `${block.label} · p. ${block.page}` : block.label}
                          </Text>
                          <Text style={localStyles.subBlockText}>{block.text}</Text>
                        </View>
                      ))}
                    </View>
                  )}
                </View>
              );
            })
          )}
        </View>
      )}

      {viewMode === 'sources' && (
        <View style={localStyles.sourcesList}>
          {pageGroups.length === 0 ? (
            <Text style={localStyles.emptyText}>
              Nessun blocco di testo rilevato nelle pagine selezionate.
            </Text>
          ) : (
            pageGroups.map((group) => {
              const isExcluded =
                group.page !== null && (excludedPages?.includes(group.page) ?? false);
              const isCollapsed = !!collapsedPages[String(group.page)];

              return (
                <View
                  key={String(group.page)}
                  style={[localStyles.pageCard, isExcluded && localStyles.pageCardExcluded]}
                >
                  <View style={localStyles.pageCardHeader}>
                    <View style={localStyles.pageCardHeaderLeft}>
                      <View
                        style={[
                          localStyles.pageBadgeMain,
                          isExcluded && localStyles.pageBadgeExcluded,
                        ]}
                      >
                        <Text
                          style={[
                            localStyles.pageBadgeMainText,
                            isExcluded && localStyles.pageBadgeExcludedText,
                          ]}
                        >
                          {group.label}
                        </Text>
                      </View>
                      <Text style={localStyles.pageMetaText}>
                        {`${group.blockCount} ${group.blockCount === 1 ? 'blocco' : 'blocchi'} · ${group.charCount.toLocaleString('it-IT')} caratteri`}
                      </Text>
                    </View>

                    {group.page !== null && onTogglePage && (
                      <View style={localStyles.pageToggleRow}>
                        <Text
                          style={[
                            localStyles.pageToggleLabel,
                            isExcluded && localStyles.pageToggleLabelExcluded,
                          ]}
                        >
                          {isExcluded ? 'Esclusa' : 'Includi'}
                        </Text>
                        <Switch
                          accessibilityLabel={`Includi ${group.label} nella generazione didattica`}
                          value={!isExcluded}
                          onValueChange={() => onTogglePage(group.page!)}
                        />
                      </View>
                    )}
                  </View>

                  {isExcluded && (
                    <View style={localStyles.excludedNoticeBadge}>
                      <Text style={localStyles.excludedNoticeText}>
                        ⚠️ Pagina esclusa dalla generazione didattica
                      </Text>
                    </View>
                  )}

                  {group.hasFigures && (
                    <View style={localStyles.figureNoticeBadge}>
                      <Text style={localStyles.figureNoticeText}>
                        🖼️ Contiene figure o elementi visivi
                      </Text>
                    </View>
                  )}

                  {group.warnings.length > 0 && (
                    <View style={localStyles.pageWarningsBox}>
                      {group.warnings.map((w, wi) => (
                        <Text key={wi} style={localStyles.pageWarningItemText}>
                          ⚠️ {w}
                        </Text>
                      ))}
                    </View>
                  )}

                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={
                      isCollapsed
                        ? `Mostra blocchi ${group.label}`
                        : `Nascondi blocchi ${group.label}`
                    }
                    onPress={() =>
                      setCollapsedPages((prev) => ({
                        ...prev,
                        [String(group.page)]: !isCollapsed,
                      }))
                    }
                    style={localStyles.toggleBlocksBtn}
                  >
                    <Text style={localStyles.toggleBlocksBtnText}>
                      {isCollapsed
                        ? `▼ Mostra testo estratto (${group.blockCount} ${group.blockCount === 1 ? 'blocco' : 'blocchi'})`
                        : '▲ Nascondi testo estratto'}
                    </Text>
                  </Pressable>

                  {!isCollapsed && (
                    <View style={localStyles.pageBlocksList}>
                      {group.blocks.map((block) => (
                        <View key={block.id} style={localStyles.rawBlockItem}>
                          <Text style={localStyles.rawBlockHeader}>
                            {block.page ? `${block.label} · pagina ${block.page}` : block.label}
                          </Text>
                          <Text style={localStyles.rawBlockText}>{block.text}</Text>
                        </View>
                      ))}
                    </View>
                  )}
                </View>
              );
            })
          )}
        </View>
      )}
    </View>
  );
}
