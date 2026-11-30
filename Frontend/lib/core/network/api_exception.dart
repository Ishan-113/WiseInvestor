class ApiException implements Exception {
  const ApiException({
    required this.message,
    this.code = 'API_ERROR',
    this.statusCode,
    this.details,
    this.requestId,
  });

  final String message;
  final String code;
  final int? statusCode;
  final dynamic details;
  final String? requestId;

  @override
  String toString() {
    final statusPart = statusCode != null ? ' [$statusCode]' : '';
    final codePart = ' ($code)';
    return 'ApiException$statusPart$codePart: $message';
  }
}
