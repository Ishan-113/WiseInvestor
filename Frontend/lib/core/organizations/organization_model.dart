class OrganizationSummary {
  const OrganizationSummary({
    required this.id,
    required this.name,
    required this.slug,
    this.code = '',
    this.description = '',
    this.logoUrl = '',
    this.welcomeMessage = '',
    this.landingCopy = const {},
    this.brandColor = '#006B60',
  });

  final int id;
  final String name;
  final String slug;
  final String code;
  final String description;
  final String logoUrl;
  final String welcomeMessage;
  final Map<String, String> landingCopy;
  final String brandColor;

  String landingText(String key, String fallback) {
    final custom = landingCopy[key]?.trim();
    return custom == null || custom.isEmpty ? fallback : custom;
  }

  factory OrganizationSummary.fromJson(Map<String, dynamic> json) {
    final id = _parseId(json['id']);
    final name = _parseRequiredString(json['name'], 'name');
    final slug = _parseRequiredString(json['slug'], 'slug');
    final code = json['code']?.toString().trim() ?? '';
    final description = json['description']?.toString().trim() ?? '';
    return OrganizationSummary(
      id: id,
      name: name,
      slug: slug,
      code: code,
      description: description,
      logoUrl: json['logo_url']?.toString().trim() ?? '',
      welcomeMessage: json['welcome_message']?.toString().trim() ?? '',
      landingCopy: _parseLandingCopy(json['landing_copy']),
      brandColor: _parseBrandColor(json['brand_color']),
    );
  }

  static OrganizationSummary? fromMembershipJson(Map<String, dynamic> json) {
    final rawId = json['organization_id'];
    final rawName = json['organization_name']?.toString().trim() ?? '';
    final rawSlug = json['organization_slug']?.toString().trim() ?? '';
    if (rawId is! int || rawId <= 0 || rawName.isEmpty || rawSlug.isEmpty) {
      return null;
    }
    return OrganizationSummary(
      id: rawId,
      name: rawName,
      slug: rawSlug,
      code: json['organization_code']?.toString().trim() ?? '',
      brandColor: _parseBrandColor(json['brand_color']),
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
    'id': id,
    'name': name,
    'slug': slug,
    'code': code,
    'description': description,
    'logo_url': logoUrl,
    'welcome_message': welcomeMessage,
    'landing_copy': landingCopy,
    'brand_color': brandColor,
  };

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is OrganizationSummary &&
          runtimeType == other.runtimeType &&
          id == other.id &&
          slug == other.slug;

  @override
  int get hashCode => Object.hash(id, slug);
}

String _parseBrandColor(dynamic value) =>
    value is String && RegExp(r'^#[0-9a-fA-F]{6}$').hasMatch(value)
    ? value.toUpperCase()
    : '#006B60';

Map<String, String> _parseLandingCopy(dynamic value) {
  if (value is! Map) return const {};
  return Map.unmodifiable({
    for (final entry in value.entries)
      if (entry.key is String && entry.value is String)
        entry.key as String: entry.value as String,
  });
}

int _parseId(dynamic value) {
  if (value is int && value > 0) return value;
  if (value is num && value > 0 && value == value.toInt()) {
    return value.toInt();
  }
  if (value is String) {
    final parsed = int.tryParse(value.trim());
    if (parsed != null && parsed > 0) return parsed;
  }
  throw const FormatException('Organization id must be a positive integer.');
}

String _parseRequiredString(dynamic value, String field) {
  if (value is String && value.trim().isNotEmpty) {
    return value.trim();
  }
  throw FormatException('Organization $field must be non-empty text.');
}
