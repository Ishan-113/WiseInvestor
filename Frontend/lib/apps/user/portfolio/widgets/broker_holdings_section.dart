import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/broker_portfolio_models.dart';

/// Account-scoped Broker Holdings section with summary metrics, search & sort
/// controls, and responsive mobile cards / tablet & desktop data table.
class BrokerHoldingsSection extends StatefulWidget {
  const BrokerHoldingsSection({
    super.key,
    required this.accountLabel,
    required this.holdings,
    required this.summary,
    this.isSimulated = false,
  });

  final String accountLabel;
  final List<BrokerHoldingItem> holdings;
  final HoldingsSummary summary;
  final bool isSimulated;

  @override
  State<BrokerHoldingsSection> createState() => _BrokerHoldingsSectionState();
}

class _BrokerHoldingsSectionState extends State<BrokerHoldingsSection> {
  final TextEditingController _searchController = TextEditingController();
  String _query = '';
  HoldingSortField _sortField = HoldingSortField.currentValue;
  String? _exchangeFilter;

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  List<BrokerHoldingItem> _filteredAndSortedHoldings() {
    final q = _query.trim().toLowerCase();
    final filtered = widget.holdings
        .where((item) {
          if (_exchangeFilter != null && item.exchangeCode != _exchangeFilter) {
            return false;
          }
          if (q.isEmpty) return true;
          return item.tradingSymbol.toLowerCase().contains(q) ||
              item.instrumentName.toLowerCase().contains(q) ||
              item.exchangeCode.toLowerCase().contains(q);
        })
        .toList(growable: false);

    final sorted = List<BrokerHoldingItem>.from(filtered);
    sorted.sort((a, b) {
      return switch (_sortField) {
        HoldingSortField.currentValue => b.currentValue.compareTo(
          a.currentValue,
        ),
        HoldingSortField.unrealizedPnl => b.unrealizedPnl.compareTo(
          a.unrealizedPnl,
        ),
        HoldingSortField.pnlPercent => b.unrealizedPnlPercent.compareTo(
          a.unrealizedPnlPercent,
        ),
        HoldingSortField.symbol => a.tradingSymbol.compareTo(b.tradingSymbol),
      };
    });
    return sorted;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = theme.extension<AppSemanticColors>();
    final isSimulated =
        widget.isSimulated || widget.holdings.any((h) => h.isSimulated);

    final exchanges = widget.holdings
        .map((h) => h.exchangeCode)
        .toSet()
        .toList(growable: false);
    final rows = _filteredAndSortedHoldings();
    final summary = widget.summary;

    final summaryCards = <Widget>[
      _HoldingSummaryMetric(
        palette: palette,
        label: 'Total Invested',
        value: InrFormatter.format(summary.totalInvestedValue),
        supportingText: isSimulated
            ? '${summary.holdingsCount} holdings (Demo)'
            : '${summary.holdingsCount} holdings',
      ),
      _HoldingSummaryMetric(
        palette: palette,
        label: 'Current Value',
        value: InrFormatter.format(summary.totalCurrentValue),
        supportingText: isSimulated
            ? 'Simulated market valuation'
            : 'Current market valuation',
      ),
      _HoldingSummaryMetric(
        palette: palette,
        label: 'Total Unrealized P&L',
        value: InrFormatter.format(summary.totalUnrealizedPnl, signed: true),
        state: summary.isProfit
            ? AppFinancialValueState.positive
            : AppFinancialValueState.negative,
        trailingIndicator: AppGainLossIndicator(
          text: InrFormatter.formatPercent(summary.totalUnrealizedPnlPercent),
          direction: summary.isProfit
              ? AppGainLossDirection.positive
              : AppGainLossDirection.negative,
          fontSize: 12,
        ),
      ),
    ];

    return AppCard(
      header: AppSectionHeader(
        title: 'Holdings (${widget.holdings.length})',
        subtitle: isSimulated
            ? '${widget.accountLabel} • Simulated demat holdings snapshot'
            : '${widget.accountLabel} • Demat holdings',
        trailing: AppStatusBadge(
          label: isSimulated ? 'Demo Holdings' : 'Broker Holdings',
          variant: isSimulated
              ? AppStatusVariant.info
              : AppStatusVariant.success,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LayoutBuilder(
            builder: (context, constraints) {
              final maxWidth = constraints.maxWidth;
              final columns = maxWidth >= 760 ? 3 : (maxWidth >= 460 ? 2 : 1);
              const spacing = AppSpacing.s12;
              final itemWidth = (maxWidth - spacing * (columns - 1)) / columns;

              return Wrap(
                spacing: spacing,
                runSpacing: spacing,
                children: [
                  for (final card in summaryCards)
                    SizedBox(width: itemWidth, child: card),
                ],
              );
            },
          ),
          const SizedBox(height: AppSpacing.s16),
          LayoutBuilder(
            builder: (context, constraints) {
              final isCompact = constraints.maxWidth < 640;
              final searchField = AppSearchTextField(
                controller: _searchController,
                hintText: 'Search holdings by symbol, name, or exchange...',
                onChanged: (value) => setState(() => _query = value),
                onCleared: () => setState(() => _query = ''),
              );
              final sortDropdown = AppDropdown<HoldingSortField>(
                label: 'Sort By',
                value: _sortField,
                items: [
                  for (final field in HoldingSortField.values)
                    DropdownMenuItem<HoldingSortField>(
                      value: field,
                      child: Text(field.label),
                    ),
                ],
                onChanged: (value) {
                  if (value != null) {
                    setState(() => _sortField = value);
                  }
                },
              );

              if (isCompact) {
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    searchField,
                    const SizedBox(height: AppSpacing.s12),
                    sortDropdown,
                  ],
                );
              }
              return Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Expanded(flex: 3, child: searchField),
                  const SizedBox(width: AppSpacing.s12),
                  Expanded(flex: 2, child: sortDropdown),
                ],
              );
            },
          ),
          if (exchanges.length > 1) ...[
            const SizedBox(height: AppSpacing.s12),
            Wrap(
              spacing: AppSpacing.s8,
              runSpacing: AppSpacing.s8,
              children: [
                _FilterChipPill(
                  label: 'All Exchanges',
                  selected: _exchangeFilter == null,
                  onTap: () => setState(() => _exchangeFilter = null),
                ),
                for (final ex in exchanges)
                  _FilterChipPill(
                    label: ex,
                    selected: _exchangeFilter == ex,
                    onTap: () => setState(() => _exchangeFilter = ex),
                  ),
              ],
            ),
          ],
          const SizedBox(height: AppSpacing.s16),
          if (widget.holdings.isEmpty)
            AppEmptyState(
              title: 'No Holdings Found',
              description: isSimulated
                  ? 'This connected demo broker account has no equity or ETF holdings.'
                  : 'This connected broker account has no equity or ETF holdings.',
            )
          else if (rows.isEmpty)
            AppEmptyState(
              title: 'No Matching Holdings',
              description:
                  'No holdings match your current search or exchange filter.',
              action: AppButton(
                text: 'Reset Filters',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: () {
                  _searchController.clear();
                  setState(() {
                    _query = '';
                    _exchangeFilter = null;
                  });
                },
              ),
            )
          else
            LayoutBuilder(
              builder: (context, constraints) {
                final isMobile =
                    AppBreakpoints.getScreenType(
                      MediaQuery.sizeOf(context).width,
                    ) ==
                    AppScreenType.mobile;

                if (isMobile) {
                  return ListView.separated(
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    itemCount: rows.length,
                    separatorBuilder: (_, _) =>
                        const SizedBox(height: AppSpacing.s12),
                    itemBuilder: (context, index) => _MobileHoldingCard(
                      item: rows[index],
                      palette: palette,
                      semantic: semantic,
                    ),
                  );
                }

                final table = AppDataTable<BrokerHoldingItem>(
                  columns: const <AppDataColumn>[
                    AppDataColumn(label: 'Instrument', flex: 3),
                    AppDataColumn(label: 'Qty', numeric: true, flex: 1),
                    AppDataColumn(label: 'Avg Price', numeric: true, flex: 2),
                    AppDataColumn(label: 'LTP', numeric: true, flex: 2),
                    AppDataColumn(label: 'Invested', numeric: true, flex: 2),
                    AppDataColumn(label: 'Current', numeric: true, flex: 2),
                    AppDataColumn(
                      label: 'Unrealized P&L',
                      numeric: true,
                      flex: 2,
                    ),
                  ],
                  rows: rows,
                  cellBuilder: (context, item, rowIndex, columnIndex) {
                    final pnlColor = item.isProfit
                        ? (semantic?.positive ?? const Color(0xFF16A34A))
                        : (semantic?.negative ?? const Color(0xFFDC2626));

                    return switch (columnIndex) {
                      0 => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Flexible(
                                child: Text(
                                  item.tradingSymbol,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.titleSmall?.copyWith(
                                    color: palette.textPrimary,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              const SizedBox(width: AppSpacing.s4),
                              AppStatusBadge(
                                label: item.exchangeCode,
                                variant: AppStatusVariant.neutral,
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            item.instrumentName,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ],
                      ),
                      1 => Text(
                        '${item.quantity}',
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                      2 => Text(
                        InrFormatter.format(item.averagePrice),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w500,
                          color: palette.textSecondary,
                        ),
                      ),
                      3 => Text(
                        InrFormatter.format(item.currentPrice),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                      4 => Text(
                        InrFormatter.format(item.investedValue),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w500,
                          color: palette.textSecondary,
                        ),
                      ),
                      5 => Text(
                        InrFormatter.format(item.currentValue),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                      _ => Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            InrFormatter.format(
                              item.unrealizedPnl,
                              signed: true,
                            ),
                            style: AppTypography.financialNumber(
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                              color: pnlColor,
                            ),
                          ),
                          Text(
                            InrFormatter.formatPercent(
                              item.unrealizedPnlPercent,
                            ),
                            style: AppTypography.financialNumber(
                              fontSize: 11,
                              fontWeight: FontWeight.w600,
                              color: pnlColor,
                            ),
                          ),
                        ],
                      ),
                    };
                  },
                );

                if (constraints.maxWidth < 740) {
                  return SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: SizedBox(width: 740, child: table),
                  );
                }
                return table;
              },
            ),
        ],
      ),
    );
  }
}

class _HoldingSummaryMetric extends StatelessWidget {
  const _HoldingSummaryMetric({
    required this.palette,
    required this.label,
    required this.value,
    this.supportingText,
    this.state = AppFinancialValueState.normal,
    this.trailingIndicator,
  });

  final AppColorPalette palette;
  final String label;
  final String value;
  final String? supportingText;
  final AppFinancialValueState state;
  final Widget? trailingIndicator;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.s12),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: AppFinancialValue(
              label: label,
              value: value,
              supportingText: supportingText,
              state: state,
              size: 18,
            ),
          ),
          if (trailingIndicator != null) ...[
            const SizedBox(height: AppSpacing.s4),
            trailingIndicator!,
          ],
        ],
      ),
    );
  }
}

class _MobileHoldingCard extends StatelessWidget {
  const _MobileHoldingCard({
    required this.item,
    required this.palette,
    required this.semantic,
  });

  final BrokerHoldingItem item;
  final AppColorPalette palette;
  final AppSemanticColors? semantic;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final pnlColor = item.isProfit
        ? (semantic?.positive ?? const Color(0xFF16A34A))
        : (semantic?.negative ?? const Color(0xFFDC2626));

    return Container(
      padding: const EdgeInsets.all(AppSpacing.s12),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: AppSpacing.s4,
                      runSpacing: AppSpacing.s4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          item.tradingSymbol,
                          style: theme.textTheme.titleSmall?.copyWith(
                            color: palette.textPrimary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        AppStatusBadge(
                          label: item.exchangeCode,
                          variant: AppStatusVariant.neutral,
                        ),
                      ],
                    ),
                    const SizedBox(height: 2),
                    Text(
                      item.instrumentName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: AppSpacing.s8),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    InrFormatter.format(item.unrealizedPnl, signed: true),
                    style: AppTypography.financialNumber(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: pnlColor,
                    ),
                  ),
                  Text(
                    InrFormatter.formatPercent(item.unrealizedPnlPercent),
                    style: AppTypography.financialNumber(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: pnlColor,
                    ),
                  ),
                ],
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s8),
          const AppDivider(),
          const SizedBox(height: AppSpacing.s8),
          Row(
            children: [
              Expanded(
                child: Text(
                  'Qty: ${item.quantity} • Avg: ${InrFormatter.format(item.averagePrice)}',
                  style: AppTypography.withTabularFigures(
                    theme.textTheme.bodySmall!.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ),
              ),
              Text(
                'LTP: ${InrFormatter.format(item.currentPrice)}',
                style: AppTypography.financialNumber(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: palette.textPrimary,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s4),
          Row(
            children: [
              Expanded(
                child: Text(
                  'Invested: ${InrFormatter.format(item.investedValue)}',
                  style: AppTypography.withTabularFigures(
                    theme.textTheme.bodySmall!.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ),
              ),
              Text(
                'Current: ${InrFormatter.format(item.currentValue)}',
                style: AppTypography.financialNumber(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: palette.textPrimary,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _FilterChipPill extends StatelessWidget {
  const _FilterChipPill({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Semantics(
      button: true,
      selected: selected,
      label: 'Filter holdings by $label',
      child: Material(
        color: selected ? palette.interactiveContainer : palette.surfaceSubtle,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.smallAll,
          side: BorderSide(
            color: selected ? palette.interactivePrimary : palette.border,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s12,
              vertical: AppSpacing.s8,
            ),
            child: Text(
              label,
              style: theme.textTheme.labelMedium?.copyWith(
                color: selected
                    ? palette.onInteractiveContainer
                    : palette.textSecondary,
                fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
