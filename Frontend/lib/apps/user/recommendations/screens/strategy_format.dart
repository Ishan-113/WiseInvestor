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

List<Widget> signalTerms(Map signal) {
  final stamp = DateTime.tryParse(signal['observed_at'].toString());
  final ist = stamp?.toUtc().add(const Duration(hours: 5, minutes: 30));
  final quantity = (signal['result'] is Map
      ? signal['result']
      : signal)['model_quantity_ceiling'];
  return [
    if (ist != null) Text('${ist.toIso8601String().substring(11, 19)} IST'),
    if (quantity is int && quantity > 0) Text('Model limit: $quantity shares'),
  ];
}
