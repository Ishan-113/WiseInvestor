class PaginatedResponse<T> {
  const PaginatedResponse({
    required this.count,
    required this.results,
    this.next,
    this.previous,
  });

  factory PaginatedResponse.fromJson(
    Map<String, dynamic> json,
    T Function(Map<String, dynamic> item) fromItemJson,
  ) {
    final rawResults = json['results'] as List<dynamic>? ?? const <dynamic>[];
    return PaginatedResponse<T>(
      count: json['count'] as int? ?? rawResults.length,
      next: json['next'] as String?,
      previous: json['previous'] as String?,
      results: rawResults
          .map((item) => fromItemJson(Map<String, dynamic>.from(item as Map)))
          .toList(growable: false),
    );
  }

  final int count;
  final String? next;
  final String? previous;
  final List<T> results;
}
