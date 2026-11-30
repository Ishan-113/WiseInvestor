import 'package:material_ui/material_ui.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';

/// Column definition for [AppDataTable].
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

/// Reusable financial data table component supporting aligned headers,
/// custom cells, row taps, horizontal scrolling for narrow screens, and empty states.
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
  });

  /// Column headers.
  final List<AppDataColumn> columns;

  /// Data rows.
  final List<T> rows;

  /// Cell builder callback for each row index and column index.
  final Widget Function(BuildContext context, T rowItem, int rowIndex, int columnIndex) cellBuilder;

  /// Optional row tap callback.
  final ValueChanged<T>? onRowTap;

  /// Custom empty state widget displayed when [rows] is empty.
  final Widget? emptyState;

  /// Outer padding.
  final EdgeInsetsGeometry padding;

  /// Minimum width before horizontal scrolling kicks in.
  final double? minWidth;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    if (rows.isEmpty) {
      return Padding(
        padding: padding,
        child: emptyState ??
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

    final headerRow = Container(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s16,
        vertical: AppSpacing.s12,
      ),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        border: Border(
          bottom: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      child: Row(
        children: [
          for (int i = 0; i < columns.length; i++)
            _buildHeaderCell(context, columns[i], palette),
        ],
      ),
    );

    final dataRows = ListView.separated(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      itemCount: rows.length,
      separatorBuilder: (context, index) => Divider(
        height: 1,
        color: palette.border,
      ),
      itemBuilder: (context, rowIndex) {
        final item = rows[rowIndex];
        final rowWidget = Container(
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.s16,
            vertical: AppSpacing.s12,
          ),
          color: palette.surface,
          child: Row(
            children: [
              for (int colIndex = 0; colIndex < columns.length; colIndex++)
                _buildDataCell(context, item, rowIndex, colIndex, columns[colIndex], palette),
            ],
          ),
        );

        if (onRowTap != null) {
          return InkWell(
            onTap: () => onRowTap!(item),
            child: rowWidget,
          );
        }

        return rowWidget;
      },
    );

    final tableWidget = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        headerRow,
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

    return Padding(
      padding: padding,
      child: constrainedTable,
    );
  }

  Widget _buildHeaderCell(BuildContext context, AppDataColumn column, AppColorPalette palette) {
    final theme = Theme.of(context);
    final textWidget = Text(
      column.label,
      style: theme.textTheme.labelMedium?.copyWith(
        color: palette.textSecondary,
        fontWeight: FontWeight.w600,
      ),
      textAlign: column.numeric ? TextAlign.end : TextAlign.start,
    );

    if (column.width != null) {
      return SizedBox(
        width: column.width,
        child: Align(
          alignment: column.numeric ? Alignment.centerRight : Alignment.centerLeft,
          child: textWidget,
        ),
      );
    }

    return Expanded(
      flex: column.flex,
      child: Align(
        alignment: column.numeric ? Alignment.centerRight : Alignment.centerLeft,
        child: textWidget,
      ),
    );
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
              fontFeatures: column.numeric ? const <FontFeature>[FontFeature.tabularFigures()] : null,
            ),
        child: cellWidget,
      ),
    );

    if (column.width != null) {
      return SizedBox(
        width: column.width,
        child: alignedWidget,
      );
    }

    return Expanded(
      flex: column.flex,
      child: alignedWidget,
    );
  }
}
