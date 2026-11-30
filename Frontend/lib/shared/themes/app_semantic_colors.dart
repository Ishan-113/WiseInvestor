import 'package:material_ui/material_ui.dart';

/// Financial and status semantic color tokens registered via [ThemeData.extensions].
///
/// Kept independent from the Deep Navy and Professional Blue brand palette.
@immutable
class AppSemanticColors extends ThemeExtension<AppSemanticColors> {
  const AppSemanticColors({
    required this.positive,
    required this.positiveSubtle,
    required this.onPositive,
    required this.negative,
    required this.negativeSubtle,
    required this.onNegative,
    required this.warning,
    required this.warningSubtle,
    required this.info,
    required this.infoSubtle,
    required this.neutral,
    required this.neutralSubtle,
    required this.subtleSurface,
    required this.elevatedSurface,
    required this.subtleBorder,
  });

  final Color positive;
  final Color positiveSubtle;
  final Color onPositive;
  final Color negative;
  final Color negativeSubtle;
  final Color onNegative;
  final Color warning;
  final Color warningSubtle;
  final Color info;
  final Color infoSubtle;
  final Color neutral;
  final Color neutralSubtle;
  final Color subtleSurface;
  final Color elevatedSurface;
  final Color subtleBorder;

  /// Light mode financial and status semantic colors.
  static const AppSemanticColors light = AppSemanticColors(
    positive: Color(0xFF16A34A),
    positiveSubtle: Color(0xFFDCFCE7),
    onPositive: Color(0xFFFFFFFF),
    negative: Color(0xFFDC2626),
    negativeSubtle: Color(0xFFFEE2E2),
    onNegative: Color(0xFFFFFFFF),
    warning: Color(0xFFD97706),
    warningSubtle: Color(0xFFFEF3C7),
    info: Color(0xFF0284C7),
    infoSubtle: Color(0xFFE0F2FE),
    neutral: Color(0xFF64748B),
    neutralSubtle: Color(0xFFF1F5F9),
    subtleSurface: Color(0xFFF8FAFC),
    elevatedSurface: Color(0xFFFFFFFF),
    subtleBorder: Color(0xFFE2E8F0),
  );

  /// Dark mode financial and status semantic colors.
  static const AppSemanticColors dark = AppSemanticColors(
    positive: Color(0xFF22C55E),
    positiveSubtle: Color(0xFF14532D),
    onPositive: Color(0xFF052E16),
    negative: Color(0xFFF87171),
    negativeSubtle: Color(0xFF7F1D1D),
    onNegative: Color(0xFF450A0A),
    warning: Color(0xFFFBBF24),
    warningSubtle: Color(0xFF78350F),
    info: Color(0xFF38BDF8),
    infoSubtle: Color(0xFF0C4A6E),
    neutral: Color(0xFF94A3B8),
    neutralSubtle: Color(0xFF27364B),
    subtleSurface: Color(0xFF172233),
    elevatedSurface: Color(0xFF243447),
    subtleBorder: Color(0xFF344054),
  );

  @override
  AppSemanticColors copyWith({
    Color? positive,
    Color? positiveSubtle,
    Color? onPositive,
    Color? negative,
    Color? negativeSubtle,
    Color? onNegative,
    Color? warning,
    Color? warningSubtle,
    Color? info,
    Color? infoSubtle,
    Color? neutral,
    Color? neutralSubtle,
    Color? subtleSurface,
    Color? elevatedSurface,
    Color? subtleBorder,
  }) {
    return AppSemanticColors(
      positive: positive ?? this.positive,
      positiveSubtle: positiveSubtle ?? this.positiveSubtle,
      onPositive: onPositive ?? this.onPositive,
      negative: negative ?? this.negative,
      negativeSubtle: negativeSubtle ?? this.negativeSubtle,
      onNegative: onNegative ?? this.onNegative,
      warning: warning ?? this.warning,
      warningSubtle: warningSubtle ?? this.warningSubtle,
      info: info ?? this.info,
      infoSubtle: infoSubtle ?? this.infoSubtle,
      neutral: neutral ?? this.neutral,
      neutralSubtle: neutralSubtle ?? this.neutralSubtle,
      subtleSurface: subtleSurface ?? this.subtleSurface,
      elevatedSurface: elevatedSurface ?? this.elevatedSurface,
      subtleBorder: subtleBorder ?? this.subtleBorder,
    );
  }

  @override
  AppSemanticColors lerp(
    covariant ThemeExtension<AppSemanticColors>? other,
    double t,
  ) {
    if (other is! AppSemanticColors) {
      return this;
    }

    return AppSemanticColors(
      positive: Color.lerp(positive, other.positive, t)!,
      positiveSubtle: Color.lerp(positiveSubtle, other.positiveSubtle, t)!,
      onPositive: Color.lerp(onPositive, other.onPositive, t)!,
      negative: Color.lerp(negative, other.negative, t)!,
      negativeSubtle: Color.lerp(negativeSubtle, other.negativeSubtle, t)!,
      onNegative: Color.lerp(onNegative, other.onNegative, t)!,
      warning: Color.lerp(warning, other.warning, t)!,
      warningSubtle: Color.lerp(warningSubtle, other.warningSubtle, t)!,
      info: Color.lerp(info, other.info, t)!,
      infoSubtle: Color.lerp(infoSubtle, other.infoSubtle, t)!,
      neutral: Color.lerp(neutral, other.neutral, t)!,
      neutralSubtle: Color.lerp(neutralSubtle, other.neutralSubtle, t)!,
      subtleSurface: Color.lerp(subtleSurface, other.subtleSurface, t)!,
      elevatedSurface: Color.lerp(elevatedSurface, other.elevatedSurface, t)!,
      subtleBorder: Color.lerp(subtleBorder, other.subtleBorder, t)!,
    );
  }
}
