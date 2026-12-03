import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_semantic_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../../../shared/themes/app_typography.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../models/broker_portfolio_models.dart';

/// Account-scoped Broker Positions section displaying Open and Closed
/// positions with distinct Realized P&L, Unrealized P&L, and Net P&L columns.
class BrokerPositionsSection extends StatefulWidget {
  const BrokerPositionsSection({
    super.key,
    required this.accountLabel,
    required this.positions,
    required this.summary,
    this.isSimulated = false,
  });

  final String accountLabel;
  final List<BrokerPositionItem> positions;
  final PositionsSummary summary;
  final bool isSimulated;

  @override
  State<BrokerPositionsSection> createState() => _BrokerPositionsSectionState();
}

class _BrokerPositionsSectionState extends State<BrokerPositionsSection> {
  PositionStatusFilter _statusFilter = PositionStatusFilter.all;
  PositionProductType? _productFilter;

  List<BrokerPositionItem> _filteredPositions() {
    return widget.positions
        .where((p) {
          final statusMatches = switch (_statusFilter) {
            PositionStatusFilter.all => true,
            PositionStatusFilter.open => p.isOpen,
            PositionStatusFilter.closed => p.isClosed,
          };
          if (!statusMatches) return false;
          if (_productFilter != null && p.productType != _productFilter) {
            return false;
          }
          return true;
        })
        .toList(growable: false);
  }

  AppFinancialValueState _pnlState(double value) {
    if (value > 0) return AppFinancialValueState.positive;
    if (value < 0) return AppFinancialValueState.negative;
    return AppFinancialValueState.normal;
  }

  Color _pnlColor(
    double value,
    AppColorPalette palette,
    AppSemanticColors? semantic,
  ) {
    if (value > 0) return semantic?.positive ?? const Color(0xFF16A34A);
    if (value < 0) return semantic?.negative ?? const Color(0xFFDC2626);
    return palette.textSecondary;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final semantic = theme.extension<AppSemanticColors>();
    final isSimulated =
        widget.isSimulated || widget.positions.any((p) => p.isSimulated);

    final summary = widget.summary;
    final filtered = _filteredPositions();

    final summaryCards = <Widget>[
      _PositionMetricCard(
        palette: palette,
        label: 'Realized P&L',
        value: InrFormatter.format(summary.totalRealizedPnl, signed: true),
        supportingText: 'Booked on closed qty',
        state: _pnlState(summary.totalRealizedPnl),
      ),
      _PositionMetricCard(
        palette: palette,
        label: 'Unrealized P&L',
        value: InrFormatter.format(summary.totalUnrealizedPnl, signed: true),
        supportingText: 'Open MTM (${summary.openCount} open)',
        state: _pnlState(summary.totalUnrealizedPnl),
      ),
      _PositionMetricCard(
        palette: palette,
        label: 'Net P&L',
        value: InrFormatter.format(summary.totalNetPnl, signed: true),
        supportingText:
            '${summary.openCount} open • ${summary.closedCount} closed',
        state: _pnlState(summary.totalNetPnl),
      ),
    ];

    return AppCard(
      header: AppSectionHeader(
        title: 'Positions (${widget.positions.length})',
        subtitle:
            '${widget.accountLabel} • Realized vs. unrealized P&L separated',
        trailing: AppStatusBadge(
          label: isSimulated ? 'Demo Positions' : 'Broker Positions',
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
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              for (final status in PositionStatusFilter.values)
                _PositionFilterPill(
                  label: switch (status) {
                    PositionStatusFilter.all =>
                      'All (${widget.positions.length})',
                    PositionStatusFilter.open => 'Open (${summary.openCount})',
                    PositionStatusFilter.closed =>
                      'Closed (${summary.closedCount})',
                  },
                  semanticsLabel: 'Filter positions by ${status.label}',
                  selected: _statusFilter == status,
                  onTap: () => setState(() => _statusFilter = status),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s8),
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              _PositionFilterPill(
                label: 'All Products',
                semanticsLabel: 'Filter positions by All Products',
                selected: _productFilter == null,
                onTap: () => setState(() => _productFilter = null),
              ),
              for (final product in PositionProductType.values)
                _PositionFilterPill(
                  label: product.label,
                  semanticsLabel: 'Filter positions by ${product.label}',
                  selected: _productFilter == product,
                  onTap: () => setState(() => _productFilter = product),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.s16),
          if (widget.positions.isEmpty)
            AppEmptyState(
              title: 'No Positions Found',
              description: isSimulated
                  ? 'This connected demo broker account has no open or closed positions.'
                  : 'This connected broker account has no open or closed positions.',
            )
          else if (filtered.isEmpty)
            AppEmptyState(
              title: 'No Matching Positions',
              description:
                  'No positions match the selected status or product filter.',
              action: AppButton(
                text: 'Show All Positions',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: () {
                  setState(() {
                    _statusFilter = PositionStatusFilter.all;
                    _productFilter = null;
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
                    itemCount: filtered.length,
                    separatorBuilder: (_, _) =>
                        const SizedBox(height: AppSpacing.s12),
                    itemBuilder: (context, index) => _MobilePositionCard(
                      item: filtered[index],
                      palette: palette,
                      realizedColor: _pnlColor(
                        filtered[index].realizedPnl,
                        palette,
                        semantic,
                      ),
                      unrealizedColor: _pnlColor(
                        filtered[index].unrealizedPnl,
                        palette,
                        semantic,
                      ),
                      netColor: _pnlColor(
                        filtered[index].netPnl,
                        palette,
                        semantic,
                      ),
                    ),
                  );
                }

                final table = AppDataTable<BrokerPositionItem>(
                  columns: const <AppDataColumn>[
                    AppDataColumn(label: 'Instrument', flex: 3),
                    AppDataColumn(label: 'Product', flex: 1),
                    AppDataColumn(label: 'Buy / Sell / Net', flex: 2),
                    AppDataColumn(label: 'Avg Price', numeric: true, flex: 2),
                    AppDataColumn(label: 'LTP', numeric: true, flex: 2),
                    AppDataColumn(
                      label: 'Realized P&L',
                      numeric: true,
                      flex: 2,
                    ),
                    AppDataColumn(
                      label: 'Unrealized P&L',
                      numeric: true,
                      flex: 2,
                    ),
                    AppDataColumn(label: 'Net P&L', numeric: true, flex: 2),
                  ],
                  rows: filtered,
                  cellBuilder: (context, item, rowIndex, columnIndex) {
                    final netLabel = item.netQuantity > 0
                        ? '+${item.netQuantity}'
                        : '${item.netQuantity}';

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
                                label: item.isOpen ? 'Open' : 'Closed',
                                variant: item.isOpen
                                    ? AppStatusVariant.info
                                    : AppStatusVariant.neutral,
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '${item.instrumentName} (${item.exchangeCode})',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: palette.textSecondary,
                            ),
                          ),
                        ],
                      ),
                      1 => AppStatusBadge(
                        label: item.productType.code,
                        variant: AppStatusVariant.neutral,
                      ),
                      2 => Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            'B ${item.buyQuantity} / S ${item.sellQuantity}',
                            style: AppTypography.financialNumber(
                              fontSize: 12,
                              fontWeight: FontWeight.w500,
                              color: palette.textSecondary,
                            ),
                          ),
                          Text(
                            'Net $netLabel',
                            style: AppTypography.financialNumber(
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                              color: palette.textPrimary,
                            ),
                          ),
                        ],
                      ),
                      3 => Text(
                        InrFormatter.format(item.averagePrice),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w500,
                          color: palette.textSecondary,
                        ),
                      ),
                      4 => Text(
                        InrFormatter.format(item.lastTradedPrice),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: palette.textPrimary,
                        ),
                      ),
                      5 => Text(
                        InrFormatter.format(item.realizedPnl, signed: true),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: _pnlColor(item.realizedPnl, palette, semantic),
                        ),
                      ),
                      6 => Text(
                        InrFormatter.format(item.unrealizedPnl, signed: true),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: _pnlColor(
                            item.unrealizedPnl,
                            palette,
                            semantic,
                          ),
                        ),
                      ),
                      _ => Text(
                        InrFormatter.format(item.netPnl, signed: true),
                        style: AppTypography.financialNumber(
                          fontSize: 13,
                          fontWeight: FontWeight.w700,
                          color: _pnlColor(item.netPnl, palette, semantic),
                        ),
                      ),
                    };
                  },
                );

                if (constraints.maxWidth < 820) {
                  return SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: SizedBox(width: 820, child: table),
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

class _PositionMetricCard extends StatelessWidget {
  const _PositionMetricCard({
    required this.palette,
    required this.label,
    required this.value,
    required this.supportingText,
    required this.state,
  });

  final AppColorPalette palette;
  final String label;
  final String value;
  final String supportingText;
  final AppFinancialValueState state;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(AppSpacing.s12),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: palette.border),
      ),
      child: FittedBox(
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
    );
  }
}

class _MobilePositionCard extends StatelessWidget {
  const _MobilePositionCard({
    required this.item,
    required this.palette,
    required this.realizedColor,
    required this.unrealizedColor,
    required this.netColor,
  });

  final BrokerPositionItem item;
  final AppColorPalette palette;
  final Color realizedColor;
  final Color unrealizedColor;
  final Color netColor;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final netLabel = item.netQuantity > 0
        ? '+${item.netQuantity}'
        : '${item.netQuantity}';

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
                          label: item.productType.code,
                          variant: AppStatusVariant.neutral,
                        ),
                        AppStatusBadge(
                          label: item.isOpen ? 'Open' : 'Closed',
                          variant: item.isOpen
                              ? AppStatusVariant.info
                              : AppStatusVariant.neutral,
                        ),
                      ],
                    ),
                    const SizedBox(height: 2),
                    Text(
                      '${item.instrumentName} (${item.exchangeCode})',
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
                    'Net P&L',
                    style: theme.textTheme.labelSmall?.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                  Text(
                    InrFormatter.format(item.netPnl, signed: true),
                    style: AppTypography.financialNumber(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: netColor,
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
                  'Buy ${item.buyQuantity} • Sell ${item.sellQuantity} • Net $netLabel',
                  style: AppTypography.withTabularFigures(
                    theme.textTheme.bodySmall!.copyWith(
                      color: palette.textSecondary,
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s4),
          Wrap(
            spacing: AppSpacing.s16,
            runSpacing: AppSpacing.s4,
            children: [
              Text(
                'Avg: ${InrFormatter.format(item.averagePrice)}',
                style: AppTypography.withTabularFigures(
                  theme.textTheme.bodySmall!.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ),
              Text(
                'LTP: ${InrFormatter.format(item.lastTradedPrice)}',
                style: AppTypography.financialNumber(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: palette.textPrimary,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.s8),
          Wrap(
            spacing: AppSpacing.s16,
            runSpacing: AppSpacing.s4,
            children: [
              Text(
                'Realized: ${InrFormatter.format(item.realizedPnl, signed: true)}',
                style: AppTypography.financialNumber(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: realizedColor,
                ),
              ),
              Text(
                'Unrealized: ${InrFormatter.format(item.unrealizedPnl, signed: true)}',
                style: AppTypography.financialNumber(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: unrealizedColor,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _PositionFilterPill extends StatelessWidget {
  const _PositionFilterPill({
    required this.label,
    required this.semanticsLabel,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final String semanticsLabel;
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
      label: semanticsLabel,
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
