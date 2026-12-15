import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Shared institutional table density specification used across Positions,
/// Holdings, Watchlist, Orders, and Markets so all financial tables share
/// identical header geometry, row heights, padding, and alignment.
abstract final class AppTableDensity {
  /// Minimum row height for standard institutional table rows.
  static const double rowMinHeight = 52.0;

  /// Fixed header bar height.
  static const double headerHeight = 36.0;

  /// Consistent horizontal/vertical padding for both table headers and rows.
  static const EdgeInsets cellPadding = EdgeInsets.symmetric(
    horizontal: AppSpacing.s12,
    vertical: AppSpacing.s8,
  );

  /// Consistent horizontal/vertical padding for table header cells.
  static const EdgeInsets headerPadding = EdgeInsets.symmetric(
    horizontal: AppSpacing.s12,
    vertical: AppSpacing.s8,
  );

  /// Horizontal spacing between columns in custom list-backed tables.
  static const double columnGap = AppSpacing.s12;

  /// Shared institutional header label typography.
  static TextStyle? headerTextStyle(
    BuildContext context,
    AppColorPalette palette,
  ) {
    return Theme.of(context).textTheme.labelSmall?.copyWith(
      color: palette.textSecondary,
      fontWeight: FontWeight.w600,
      letterSpacing: 0.2,
    );
  }
}

/// Column definition for [AppDataTable] and [AppTableHeaderBar].
class AppDataColumn {
  const AppDataColumn({
    required this.label,
    this.numeric = false,
    this.flex = 1,
    this.width,
  });

  /// Header text.
  final String label;

  /// Whether column data is numeric (right-aligned, tabular figures).
  final bool numeric;

  /// Flex factor for expanded layout.
  final int flex;

  /// Fixed width if not using flex layout.
  final double? width;
}

/// Reusable institutional header bar for list-backed financial tables
/// (e.g. Markets, Watchlist, Orders, Executions) matching [AppDataTable].
class AppTableHeaderBar extends StatelessWidget {
  const AppTableHeaderBar({
    super.key,
    required this.columns,
    this.padding = AppTableDensity.headerPadding,
    this.trailingSpacerWidth = 0,
    this.backgroundColor,
    this.showBottomBorder = true,
  });

  final List<AppDataColumn> columns;
  final EdgeInsetsGeometry padding;
  final double trailingSpacerWidth;
  final Color? backgroundColor;
  final bool showBottomBorder;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Container(
      constraints: const BoxConstraints(minHeight: AppTableDensity.headerHeight),
      padding: padding,
      decoration: BoxDecoration(
        color: backgroundColor ?? palette.surfaceSubtle,
        border: showBottomBorder
            ? Border(
                bottom: BorderSide(
                  color: palette.border,
                  width: AppBorderWidth.standard,
                ),
              )
            : null,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          for (var i = 0; i < columns.length; i++) ...[
            if (i > 0) const SizedBox(width: AppTableDensity.columnGap),
            _buildHeaderCell(context, columns[i], palette),
          ],
          if (trailingSpacerWidth > 0) SizedBox(width: trailingSpacerWidth),
        ],
      ),
    );
  }

  Widget _buildHeaderCell(
    BuildContext context,
    AppDataColumn column,
    AppColorPalette palette,
  ) {
    final textWidget = Text(
      column.label,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: AppTableDensity.headerTextStyle(context, palette),
      textAlign: column.numeric ? TextAlign.end : TextAlign.start,
    );

    if (column.width != null) {
      return SizedBox(
        width: column.width,
        child: Align(
          alignment: column.numeric
              ? Alignment.centerRight
              : Alignment.centerLeft,
          child: textWidget,
        ),
      );
    }

    return Expanded(
      flex: column.flex,
      child: Align(
        alignment: column.numeric
            ? Alignment.centerRight
            : Alignment.centerLeft,
        child: textWidget,
      ),
    );
  }
}

/// Reusable financial data table component supporting aligned headers,
/// custom cells, row taps, horizontal scrolling for narrow screens,
/// optional bounded sticky-header scrolling, and empty states.
class AppDataTable<T> extends StatelessWidget {
  const AppDataTable({
    super.key,
    required this.columns,
    required this.rows,
    required this.cellBuilder,
    this.onRowTap,
    this.emptyState,
    this.padding = EdgeInsets.zero,
    this.minWidth,
    this.maxBodyHeight,
  });

  /// Column headers.
  final List<AppDataColumn> columns;

  /// Data rows.
  final List<T> rows;

  /// Cell builder callback for each row index and column index.
  final Widget Function(
    BuildContext context,
    T rowItem,
    int rowIndex,
    int columnIndex,
  )
  cellBuilder;

  /// Optional row tap callback.
  final ValueChanged<T>? onRowTap;

  /// Custom empty state widget displayed when [rows] is empty.
  final Widget? emptyState;

  /// Outer padding.
  final EdgeInsetsGeometry padding;

  /// Minimum width before horizontal scrolling kicks in.
  final double? minWidth;

  /// Optional max body height; when set, the header stays pinned above a
  /// scrollable body.
  final double? maxBodyHeight;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    if (rows.isEmpty) {
      return Padding(
        padding: padding,
        child:
            emptyState ??
            Center(
              child: Padding(
                padding: const EdgeInsets.all(AppSpacing.s32),
                child: Text(
                  'No data available',
                  style: theme.textTheme.bodyMedium?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ),
            ),
      );
    }

    final headerRow = AppTableHeaderBar(columns: columns);

    final dataRows = ListView.separated(
      shrinkWrap: maxBodyHeight == null,
      physics: maxBodyHeight == null
          ? const NeverScrollableScrollPhysics()
          : const AlwaysScrollableScrollPhysics(),
      itemCount: rows.length,
      separatorBuilder: (context, index) =>
          Divider(height: 1, color: palette.border),
      itemBuilder: (context, rowIndex) {
        final item = rows[rowIndex];
        final rowWidget = Container(
          constraints: const BoxConstraints(
            minHeight: AppTableDensity.rowMinHeight,
          ),
          padding: AppTableDensity.cellPadding,
          color: palette.surface,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              for (int colIndex = 0; colIndex < columns.length; colIndex++) ...[
                if (colIndex > 0)
                  const SizedBox(width: AppTableDensity.columnGap),
                _buildDataCell(
                  context,
                  item,
                  rowIndex,
                  colIndex,
                  columns[colIndex],
                  palette,
                ),
              ],
            ],
          ),
        );

        if (onRowTap != null) {
          return InkWell(onTap: () => onRowTap!(item), child: rowWidget);
        }

        return rowWidget;
      },
    );

    final tableWidget = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        headerRow,
        if (maxBodyHeight != null)
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: maxBodyHeight!),
            child: dataRows,
          )
        else
          dataRows,
      ],
    );

    Widget constrainedTable = Material(
      color: palette.surface,
      shape: RoundedRectangleBorder(
        borderRadius: AppRadius.mediumAll,
        side: BorderSide(
          color: palette.border,
          width: AppBorderWidth.standard,
        ),
      ),
      clipBehavior: Clip.antiAlias,
      child: tableWidget,
    );

    if (minWidth != null) {
      constrainedTable = SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: ConstrainedBox(
          constraints: BoxConstraints(minWidth: minWidth!),
          child: constrainedTable,
        ),
      );
    }

    return Padding(padding: padding, child: constrainedTable);
  }

  Widget _buildDataCell(
    BuildContext context,
    T item,
    int rowIndex,
    int colIndex,
    AppDataColumn column,
    AppColorPalette palette,
  ) {
    final cellWidget = cellBuilder(context, item, rowIndex, colIndex);

    final alignedWidget = Align(
      alignment: column.numeric ? Alignment.centerRight : Alignment.centerLeft,
      child: DefaultTextStyle(
        style: Theme.of(context).textTheme.bodyMedium!.copyWith(
          color: palette.textPrimary,
          fontFeatures: column.numeric
              ? const <FontFeature>[FontFeature.tabularFigures()]
              : null,
        ),
        child: cellWidget,
      ),
    );

    if (column.width != null) {
      return SizedBox(width: column.width, child: alignedWidget);
    }

    return Expanded(flex: column.flex, child: alignedWidget);
  }
}
