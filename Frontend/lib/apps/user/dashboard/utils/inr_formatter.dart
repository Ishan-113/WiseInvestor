/// Pure Dart formatter for Indian Rupee (INR) currency values, percentages,
/// and dashboard dates using Indian numbering system grouping (`##,##,###.##`).
abstract final class InrFormatter {
  static const String symbol = '₹';

  static const List<String> _months = <String>[
    'Jan',
    'Feb',
    'Mar',
    'Apr',
    'May',
    'Jun',
    'Jul',
    'Aug',
    'Sep',
    'Oct',
    'Nov',
    'Dec',
  ];

  static const List<String> _weekdays = <String>[
    'Monday',
    'Tuesday',
    'Wednesday',
    'Thursday',
    'Friday',
    'Saturday',
    'Sunday',
  ];

  /// Formats [amount] or returns [unavailableText] (`—`) when null.
  static String formatOrUnavailable(
    double? amount, {
    bool includeSymbol = true,
    bool signed = false,
    int decimalDigits = 2,
    String unavailableText = '—',
  }) {
    if (amount == null || amount.isNaN || amount.isInfinite) {
      return unavailableText;
    }
    return format(
      amount,
      includeSymbol: includeSymbol,
      signed: signed,
      decimalDigits: decimalDigits,
    );
  }

  /// Formats [amount] using Indian comma grouping (e.g. `₹12,65,000.00`).
  static String format(
    double amount, {
    bool includeSymbol = true,
    bool signed = false,
    int decimalDigits = 2,
  }) {
    final isNegative = amount < 0;
    final absValue = amount.abs();
    final fixed = absValue.toStringAsFixed(decimalDigits);
    final parts = fixed.split('.');
    final integerPart = parts[0];
    final groupedInteger = _groupIndianDigits(integerPart);
    final formattedNumber = decimalDigits > 0 && parts.length > 1
        ? '$groupedInteger.${parts[1]}'
        : groupedInteger;

    final sign = isNegative ? '-' : (signed && absValue > 0 ? '+' : '');
    final prefix = includeSymbol ? symbol : '';
    return '$sign$prefix$formattedNumber';
  }

  /// Formats [amount] in compact Indian notation for chart axes (e.g. `₹12.6L`).
  static String formatCompact(double amount, {bool includeSymbol = true}) {
    final isNegative = amount < 0;
    final absValue = amount.abs();
    final sign = isNegative ? '-' : '';
    final prefix = includeSymbol ? symbol : '';

    if (absValue >= 10000000) {
      final crores = absValue / 10000000;
      return '$sign$prefix${_trimTrailingZeros(crores.toStringAsFixed(2))}Cr';
    }
    if (absValue >= 100000) {
      final lakhs = absValue / 100000;
      return '$sign$prefix${_trimTrailingZeros(lakhs.toStringAsFixed(2))}L';
    }
    if (absValue >= 1000) {
      final thousands = absValue / 1000;
      return '$sign$prefix${_trimTrailingZeros(thousands.toStringAsFixed(1))}K';
    }
    return '$sign$prefix${absValue.toStringAsFixed(0)}';
  }

  /// Formats a percentage value (e.g. `+15.00%` or `-0.48%`).
  static String formatPercent(
    double value, {
    bool signed = true,
    int decimalDigits = 2,
  }) {
    final isNegative = value < 0;
    final absValue = value.abs().toStringAsFixed(decimalDigits);
    final sign = isNegative ? '-' : (signed && value > 0 ? '+' : '');
    return '$sign$absValue%';
  }

  /// Formats numeric point levels (such as leg target points and stop-loss
  /// points) without a currency symbol, preserving precision up to 4 decimals.
  static String formatPoints(
    double? value, {
    String unavailableText = '—',
  }) {
    if (value == null || value.isNaN || value.isInfinite) {
      return unavailableText;
    }
    return _trimTrailingZeros(value.toStringAsFixed(4));
  }

  /// Formats a date as `30 Nov 2026`.
  static String formatDate(DateTime date) {
    final month = _months[date.month - 1];
    return '${date.day} $month ${date.year}';
  }

  /// Formats a date and time as `30 Nov 2026, 10:15`.
  static String formatTimestamp(DateTime date) {
    final local = date.toLocal();
    final hour = local.hour.toString().padLeft(2, '0');
    final minute = local.minute.toString().padLeft(2, '0');
    return '${formatDate(local)}, $hour:$minute';
  }

  /// Formats a date and 24-hour IST time as `30 Nov 2026, 10:15 IST`.
  static String formatIstTimestamp(DateTime date) {
    final ist = date.toUtc().add(const Duration(hours: 5, minutes: 30));
    final hour = ist.hour.toString().padLeft(2, '0');
    final minute = ist.minute.toString().padLeft(2, '0');
    return '${formatDate(ist)}, $hour:$minute IST';
  }

  /// Formats a date with weekday as `Monday, 30 Nov 2026`.
  static String formatFullDate(DateTime date) {
    final weekday = _weekdays[date.weekday - 1];
    return '$weekday, ${formatDate(date)}';
  }

  static String _groupIndianDigits(String digits) {
    if (digits.length <= 3) {
      return digits;
    }
    final lastThree = digits.substring(digits.length - 3);
    final remaining = digits.substring(0, digits.length - 3);
    final buffer = StringBuffer();
    for (var i = 0; i < remaining.length; i++) {
      buffer.write(remaining[i]);
      final digitsLeft = remaining.length - 1 - i;
      if (digitsLeft > 0 && digitsLeft.isEven) {
        buffer.write(',');
      }
    }
    buffer.write(',');
    buffer.write(lastThree);
    return buffer.toString();
  }

  static String _trimTrailingZeros(String formatted) {
    if (!formatted.contains('.')) {
      return formatted;
    }
    return formatted
        .replaceFirst(RegExp(r'0+$'), '')
        .replaceFirst(RegExp(r'\.$'), '');
  }
}
