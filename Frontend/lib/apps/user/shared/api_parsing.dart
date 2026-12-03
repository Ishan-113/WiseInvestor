import '../../../core/network/api_exception.dart';

/// Shared defensive parsing helpers for Django REST Framework payloads.
abstract final class ApiParsing {
  static double toDouble(dynamic value, {double fallback = 0.0}) {
    if (value == null) return fallback;
    if (value is num) return value.toDouble();
    if (value is String) {
      final parsed = double.tryParse(value.trim());
      return parsed ?? fallback;
    }
    return fallback;
  }

  static double? toNullableDouble(dynamic value) {
    if (value == null) return null;
    if (value is num) return value.toDouble();
    if (value is String) {
      final trimmed = value.trim();
      if (trimmed.isEmpty) return null;
      return double.tryParse(trimmed);
    }
    return null;
  }

  static int toInt(dynamic value, {int fallback = 0}) {
    if (value == null) return fallback;
    if (value is int) return value;
    if (value is num) return value.toInt();
    if (value is String) {
      final trimmed = value.trim();
      final direct = int.tryParse(trimmed);
      if (direct != null) return direct;
      final asDouble = double.tryParse(trimmed);
      return asDouble?.toInt() ?? fallback;
    }
    return fallback;
  }

  static DateTime? toDateTime(dynamic value) {
    if (value is DateTime) return value;
    if (value is! String) return null;
    final trimmed = value.trim();
    if (trimmed.isEmpty) return null;
    return DateTime.tryParse(trimmed)?.toLocal();
  }

  static String nonEmptyString(dynamic value, {String fallback = ''}) {
    if (value == null) return fallback;
    final text = value.toString().trim();
    return text.isEmpty ? fallback : text;
  }

  static Map<String, dynamic> asMap(dynamic raw) {
    if (raw is Map<String, dynamic>) return raw;
    if (raw is Map) {
      return raw.map(
        (key, value) => MapEntry<String, dynamic>(key.toString(), value),
      );
    }
    return const <String, dynamic>{};
  }

  /// Extracts a list from either a raw JSON array or a DRF paginated envelope
  /// (`{count, next, previous, results: [...]}`).
  static List<Map<String, dynamic>> extractList(dynamic raw) {
    if (raw is List) {
      return raw.map(asMap).where((m) => m.isNotEmpty).toList(growable: false);
    }
    if (raw is Map) {
      final results = raw['results'];
      if (results is List) {
        return results
            .map(asMap)
            .where((m) => m.isNotEmpty)
            .toList(growable: false);
      }
      final items = raw['items'];
      if (items is List) {
        return items
            .map(asMap)
            .where((m) => m.isNotEmpty)
            .toList(growable: false);
      }
    }
    return const <Map<String, dynamic>>[];
  }

  static String? nextPaginationUrl(dynamic raw) {
    if (raw is Map) {
      final next = raw['next']?.toString().trim();
      if (next != null && next.isNotEmpty) return next;
    }
    return null;
  }

  static String friendlyError(
    Object error, {
    String fallback = 'Request failed.',
  }) {
    if (error is ApiException) {
      return error.message;
    }
    final text = error.toString().replaceFirst('Bad state: ', '').trim();
    return text.isEmpty ? fallback : text;
  }
}
