import 'package:material_ui/material_ui.dart';

import 'app_colors.dart';
import 'app_semantic_colors.dart';
import 'app_spacing.dart';
import 'app_typography.dart';

/// Centralized [ThemeData] builder shared across User and Admin applications.
abstract final class AppThemeFoundation {
  /// Kept aligned with [AppSpacing.s24] and [AppRadius.large] for shared widgets.
  static const double pagePadding = AppSpacing.s24;
  static const double defaultBorderRadius = AppRadius.large;

  static ThemeData get light => buildTheme(brightness: Brightness.light);

  static ThemeData get dark => buildTheme(brightness: Brightness.dark);

  static ThemeData buildTheme({required Brightness brightness}) {
    final isLight = brightness == Brightness.light;
    final palette = isLight ? AppColors.light : AppColors.dark;
    final semantic = isLight ? AppSemanticColors.light : AppSemanticColors.dark;

    final colorScheme = ColorScheme(
      brightness: brightness,
      primary:
          isLight ? AppColors.professionalBlue : AppColors.professionalBlueSoft,
      onPrimary:
          isLight ? palette.onInteractivePrimary : AppColors.deepNavy,
      primaryContainer: palette.interactiveContainer,
      onPrimaryContainer: palette.onInteractiveContainer,
      secondary: isLight ? AppColors.deepNavy : palette.textSecondary,
      onSecondary:
          isLight ? const Color(0xFFFFFFFF) : AppColors.dark.background,
      secondaryContainer: palette.surfaceMuted,
      onSecondaryContainer: palette.textPrimary,
      tertiary: semantic.info,
      onTertiary:
          isLight ? const Color(0xFFFFFFFF) : const Color(0xFF082F49),
      tertiaryContainer: semantic.infoSubtle,
      onTertiaryContainer: palette.textPrimary,
      error: semantic.negative,
      onError: semantic.onNegative,
      errorContainer: semantic.negativeSubtle,
      onErrorContainer:
          isLight ? const Color(0xFF7F1D1D) : const Color(0xFFFEE2E2),
      surface: palette.surface,
      onSurface: palette.textPrimary,
      surfaceContainerLowest:
          isLight ? palette.surface : AppColors.dark.background,
      surfaceContainerLow: palette.surfaceSubtle,
      surfaceContainer: palette.background,
      surfaceContainerHigh: palette.surfaceMuted,
      surfaceContainerHighest:
          isLight ? const Color(0xFFE2E8F0) : const Color(0xFF2D3E55),
      onSurfaceVariant: palette.textSecondary,
      outline: palette.borderStrong,
      outlineVariant: palette.border,
      shadow: const Color(0xFF000000),
      scrim: palette.scrim,
      inverseSurface:
          isLight ? AppColors.dark.surface : AppColors.light.surface,
      onInverseSurface:
          isLight ? AppColors.dark.textPrimary : AppColors.light.textPrimary,
      inversePrimary:
          isLight ? AppColors.professionalBlueSoft : AppColors.professionalBlue,
    );

    final textTheme = AppTypography.buildTextTheme(
      primaryTextColor: palette.textPrimary,
      secondaryTextColor: palette.textSecondary,
    );

    const buttonPadding = EdgeInsets.symmetric(
      horizontal: AppSpacing.s16,
      vertical: AppSpacing.s12,
    );

    return ThemeData(
      useMaterial3: true,
      brightness: brightness,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: palette.background,
      textTheme: textTheme,
      primaryTextTheme: textTheme,
      iconTheme: IconThemeData(color: palette.textPrimary),
      extensions: <ThemeExtension<dynamic>>[semantic],
      appBarTheme: AppBarTheme(
        centerTitle: false,
        elevation: AppElevation.none,
        scrolledUnderElevation: AppElevation.none,
        backgroundColor: palette.surface,
        foregroundColor: palette.textPrimary,
        surfaceTintColor: Colors.transparent,
        titleTextStyle: textTheme.titleLarge,
        iconTheme: IconThemeData(color: palette.textPrimary),
        shape: Border(
          bottom: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      cardTheme: CardThemeData(
        elevation: AppElevation.none,
        color: palette.surface,
        surfaceTintColor: Colors.transparent,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.largeAll,
          side: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      dividerTheme: DividerThemeData(
        color: palette.border,
        thickness: AppBorderWidth.standard,
        space: AppBorderWidth.standard,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: palette.surface,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.s16,
          vertical: AppSpacing.s12,
        ),
        labelStyle: textTheme.bodyMedium?.copyWith(color: palette.textSecondary),
        hintStyle: textTheme.bodyMedium?.copyWith(color: palette.textMuted),
        errorStyle: textTheme.labelSmall?.copyWith(color: semantic.negative),
        border: OutlineInputBorder(
          borderRadius: AppRadius.mediumAll,
          borderSide: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: AppRadius.mediumAll,
          borderSide: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: AppRadius.mediumAll,
          borderSide: BorderSide(
            color: colorScheme.primary,
            width: AppBorderWidth.focus,
          ),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: AppRadius.mediumAll,
          borderSide: BorderSide(
            color: semantic.negative,
            width: AppBorderWidth.standard,
          ),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: AppRadius.mediumAll,
          borderSide: BorderSide(
            color: semantic.negative,
            width: AppBorderWidth.focus,
          ),
        ),
        disabledBorder: OutlineInputBorder(
          borderRadius: AppRadius.mediumAll,
          borderSide: BorderSide(
            color: palette.disabledBackground,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          elevation: AppElevation.none,
          padding: buttonPadding,
          backgroundColor: palette.interactivePrimary,
          foregroundColor: palette.onInteractivePrimary,
          disabledBackgroundColor: palette.disabledBackground,
          disabledForegroundColor: palette.disabledForeground,
          textStyle: textTheme.labelLarge,
          shape: const RoundedRectangleBorder(
            borderRadius: AppRadius.mediumAll,
          ),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          elevation: AppElevation.none,
          padding: buttonPadding,
          backgroundColor: palette.interactivePrimary,
          foregroundColor: palette.onInteractivePrimary,
          disabledBackgroundColor: palette.disabledBackground,
          disabledForegroundColor: palette.disabledForeground,
          textStyle: textTheme.labelLarge,
          shape: const RoundedRectangleBorder(
            borderRadius: AppRadius.mediumAll,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          padding: buttonPadding,
          foregroundColor: palette.textPrimary,
          disabledForegroundColor: palette.disabledForeground,
          textStyle: textTheme.labelLarge,
          side: BorderSide(
            color: palette.borderStrong,
            width: AppBorderWidth.standard,
          ),
          shape: const RoundedRectangleBorder(
            borderRadius: AppRadius.mediumAll,
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.s12,
            vertical: AppSpacing.s8,
          ),
          foregroundColor: palette.interactiveLink,
          disabledForegroundColor: palette.disabledForeground,
          textStyle: textTheme.labelLarge,
          shape: const RoundedRectangleBorder(
            borderRadius: AppRadius.mediumAll,
          ),
        ),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: palette.surfaceSubtle,
        selectedColor: palette.interactiveContainer,
        disabledColor: palette.disabledBackground,
        labelStyle: textTheme.labelMedium?.copyWith(color: palette.textPrimary),
        secondaryLabelStyle: textTheme.labelMedium?.copyWith(
          color: palette.onInteractiveContainer,
        ),
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.s8,
          vertical: AppSpacing.s4,
        ),
        side: BorderSide(
          color: palette.border,
          width: AppBorderWidth.standard,
        ),
        shape: const RoundedRectangleBorder(
          borderRadius: AppRadius.smallAll,
        ),
      ),
      dialogTheme: DialogThemeData(
        elevation: AppElevation.low,
        backgroundColor: semantic.elevatedSurface,
        surfaceTintColor: Colors.transparent,
        titleTextStyle: textTheme.titleLarge,
        contentTextStyle: textTheme.bodyMedium,
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.extraLargeAll,
          side: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        elevation: AppElevation.low,
        backgroundColor:
            isLight ? AppColors.deepNavy : semantic.elevatedSurface,
        contentTextStyle: textTheme.bodyMedium?.copyWith(
          color: isLight ? const Color(0xFFFFFFFF) : palette.textPrimary,
        ),
        shape: RoundedRectangleBorder(
          borderRadius: AppRadius.mediumAll,
          side: BorderSide(
            color: palette.border,
            width: AppBorderWidth.standard,
          ),
        ),
      ),
      dataTableTheme: DataTableThemeData(
        headingRowColor: WidgetStatePropertyAll<Color>(palette.surfaceSubtle),
        headingTextStyle: textTheme.labelMedium?.copyWith(
          color: palette.textSecondary,
          fontWeight: AppTypography.semiBold,
        ),
        dataTextStyle: textTheme.bodyMedium?.copyWith(
          color: palette.textPrimary,
        ),
        dividerThickness: AppBorderWidth.standard,
        horizontalMargin: AppSpacing.s16,
        columnSpacing: AppSpacing.s24,
      ),
      navigationBarTheme: NavigationBarThemeData(
        elevation: AppElevation.none,
        backgroundColor: palette.surface,
        surfaceTintColor: Colors.transparent,
        indicatorColor: palette.interactiveContainer,
        iconTheme: WidgetStateProperty.resolveWith<IconThemeData>((states) {
          final isSelected = states.contains(WidgetState.selected);
          return IconThemeData(
            color: isSelected
                ? palette.onInteractiveContainer
                : palette.textSecondary,
          );
        }),
        labelTextStyle: WidgetStateProperty.resolveWith<TextStyle?>((states) {
          final isSelected = states.contains(WidgetState.selected);
          return textTheme.labelMedium?.copyWith(
            color: isSelected ? colorScheme.primary : palette.textSecondary,
            fontWeight:
                isSelected ? AppTypography.semiBold : AppTypography.medium,
          );
        }),
      ),
      navigationRailTheme: NavigationRailThemeData(
        elevation: AppElevation.none,
        backgroundColor: palette.surface,
        indicatorColor: palette.interactiveContainer,
        selectedIconTheme: IconThemeData(color: palette.onInteractiveContainer),
        unselectedIconTheme: IconThemeData(color: palette.textSecondary),
        selectedLabelTextStyle: textTheme.labelMedium?.copyWith(
          color: colorScheme.primary,
          fontWeight: AppTypography.semiBold,
        ),
        unselectedLabelTextStyle: textTheme.labelMedium?.copyWith(
          color: palette.textSecondary,
        ),
      ),
    );
  }
}
