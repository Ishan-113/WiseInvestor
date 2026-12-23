import 'package:material_ui/material_ui.dart';

/// Indian numbering and sign are presentation only, never used to infer P&L.
String strategyInr(dynamic value, {bool signed = false, int decimals = 2}) {
  if (value is! num || !value.isFinite) return '-';
  final parts = value.abs().toStringAsFixed(decimals).split('.');
  var integer = parts.first;
  String grouped;
  if (integer.length <= 3) {
    grouped = integer;
  } else {
    grouped = integer.substring(integer.length - 3);
    integer = integer.substring(0, integer.length - 3);
    while (integer.length > 2) {
      grouped = '${integer.substring(integer.length - 2)},$grouped';
      integer = integer.substring(0, integer.length - 2);
    }
    grouped = '$integer,$grouped';
  }
  final sign = value < 0
      ? '-'
      : signed && value > 0
      ? '+'
      : '';
  return '$sign\u20b9$grouped${parts.length > 1 ? '.${parts[1]}' : ''}';
}

/// Apply the same result styling to the actual numeric P&L and its curve.
Color strategyPnlColor(BuildContext context, dynamic value) {
  final theme = Theme.of(context);
  if (value is! num || !value.isFinite || value == 0) {
    return theme.colorScheme.onSurfaceVariant;
  }
  return value < 0
      ? theme.colorScheme.error
      : theme.brightness == Brightness.dark
      ? const Color(0xff66d9b5)
      : const Color(0xff087a59);
}
