import '../../shared/api_parsing.dart';

enum InformationContentBlockType {
  heading,
  paragraph,
  image,
  bulletList,
  numberedList,
  link,
  callToAction,
}

class InformationContentBlock {
  const InformationContentBlock({
    required this.type,
    this.text,
    this.level,
    this.url,
    this.alt,
    this.caption,
    this.label,
    this.items = const <String>[],
  });

  final InformationContentBlockType type;
  final String? text;
  final int? level;
  final String? url;
  final String? alt;
  final String? caption;
  final String? label;
  final List<String> items;

  factory InformationContentBlock.fromJson(Map<String, dynamic> json) {
    final rawType = _requiredText(json, 'type');
    switch (rawType) {
      case 'heading':
        _checkKeys(json, const <String>{'type', 'level', 'text'});
        final level = json['level'];
        if (level is! int || level < 1 || level > 6) {
          throw const FormatException(
            'Heading level must be an integer from 1 through 6.',
          );
        }
        return InformationContentBlock(
          type: InformationContentBlockType.heading,
          text: _requiredText(json, 'text'),
          level: level,
        );
      case 'paragraph':
        _checkKeys(json, const <String>{'type', 'text'});
        return InformationContentBlock(
          type: InformationContentBlockType.paragraph,
          text: _requiredText(json, 'text'),
        );
      case 'image':
        _checkKeys(
          json,
          const <String>{'type', 'url', 'alt'},
          optional: const <String>{'caption'},
        );
        final url = _requiredText(json, 'url');
        if (!_isSafeUrl(url)) {
          throw const FormatException('Image URL is not allowed.');
        }
        return InformationContentBlock(
          type: InformationContentBlockType.image,
          url: url,
          alt: _requiredText(json, 'alt'),
          caption: _optionalText(json, 'caption'),
        );
      case 'bullet_list':
      case 'numbered_list':
        _checkKeys(json, const <String>{'type', 'items'});
        final rawItems = json['items'];
        if (rawItems is! List ||
            rawItems.isEmpty ||
            rawItems.any((item) => item is! String || item.trim().isEmpty)) {
          throw const FormatException(
            'List blocks require non-empty text items.',
          );
        }
        return InformationContentBlock(
          type: rawType == 'bullet_list'
              ? InformationContentBlockType.bulletList
              : InformationContentBlockType.numberedList,
          items: List<String>.unmodifiable(rawItems.cast<String>()),
        );
      case 'link':
      case 'call_to_action':
        _checkKeys(json, const <String>{'type', 'label', 'url'});
        final url = _requiredText(json, 'url');
        if (!_isSafeUrl(url)) {
          throw const FormatException('Content link URL is not allowed.');
        }
        return InformationContentBlock(
          type: rawType == 'link'
              ? InformationContentBlockType.link
              : InformationContentBlockType.callToAction,
          label: _requiredText(json, 'label'),
          url: url,
        );
      default:
        throw FormatException('Unsupported content block type: $rawType');
    }
  }
}

class InformationPage {
  const InformationPage({
    required this.slug,
    required this.title,
    required this.summary,
    required this.version,
    required this.contentBlocks,
    this.effectiveFrom,
    this.publishedAt,
    this.updatedAt,
    this.displayOrder = 0,
    this.organizationId,
    this.organizationSlug,
    this.organizationName,
  });

  final String slug;
  final String title;
  final String summary;
  final int version;
  final List<InformationContentBlock> contentBlocks;
  final DateTime? effectiveFrom;
  final DateTime? publishedAt;
  final DateTime? updatedAt;
  final int displayOrder;
  final int? organizationId;
  final String? organizationSlug;
  final String? organizationName;

  factory InformationPage.fromJson(Map<String, dynamic> json) {
    final rawBlocks = json['content_blocks'] ?? const <dynamic>[];
    if (rawBlocks is! List) {
      throw const FormatException(
        'Information page content_blocks must be a list.',
      );
    }
    return InformationPage(
      slug: _requiredText(json, 'slug'),
      title: _requiredText(json, 'title'),
      summary: _optionalText(json, 'summary') ?? '',
      version: _requiredInt(json, 'version'),
      contentBlocks: List<InformationContentBlock>.unmodifiable(
        rawBlocks.map(
          (block) => InformationContentBlock.fromJson(ApiParsing.asMap(block)),
        ),
      ),
      effectiveFrom: _optionalDate(json, 'effective_from'),
      publishedAt: _optionalDate(json, 'published_at'),
      updatedAt: _optionalDate(json, 'updated_at'),
      displayOrder: _optionalInt(json, 'display_order') ?? 0,
      organizationId: _optionalInt(json, 'organization_id'),
      organizationSlug: _optionalText(json, 'organization_slug'),
      organizationName: _optionalText(json, 'organization_name'),
    );
  }
}

class InformationFAQ {
  const InformationFAQ({
    required this.id,
    required this.question,
    required this.answer,
    required this.category,
    required this.displayOrder,
    this.organizationId,
    this.organizationSlug,
    this.organizationName,
  });

  final int id;
  final String question;
  final String answer;
  final String category;
  final int displayOrder;
  final int? organizationId;
  final String? organizationSlug;
  final String? organizationName;

  factory InformationFAQ.fromJson(Map<String, dynamic> json) {
    return InformationFAQ(
      id: _requiredInt(json, 'id'),
      question: _requiredText(json, 'question'),
      answer: _requiredText(json, 'answer'),
      category: _optionalText(json, 'category') ?? '',
      displayOrder: _optionalInt(json, 'display_order') ?? 0,
      organizationId: _optionalInt(json, 'organization_id'),
      organizationSlug: _optionalText(json, 'organization_slug'),
      organizationName: _optionalText(json, 'organization_name'),
    );
  }
}

class PublicAnnouncement {
  const PublicAnnouncement({
    required this.id,
    required this.title,
    required this.summary,
    required this.contentBlocks,
    required this.publishedAt,
    this.expiresAt,
    this.displayOrder = 0,
    this.organizationId,
    this.organizationSlug,
    this.organizationName,
  });

  final int id;
  final String title;
  final String summary;
  final List<InformationContentBlock> contentBlocks;
  final DateTime publishedAt;
  final DateTime? expiresAt;
  final int displayOrder;
  final int? organizationId;
  final String? organizationSlug;
  final String? organizationName;

  factory PublicAnnouncement.fromJson(Map<String, dynamic> json) {
    final rawBlocks = json['content_blocks'];
    if (rawBlocks is! List) {
      throw const FormatException(
        'Announcement content_blocks must be a list.',
      );
    }
    return PublicAnnouncement(
      id: _requiredInt(json, 'id'),
      title: _requiredText(json, 'title'),
      summary: _requiredText(json, 'summary'),
      contentBlocks: List<InformationContentBlock>.unmodifiable(
        rawBlocks.map(
          (block) => InformationContentBlock.fromJson(ApiParsing.asMap(block)),
        ),
      ),
      publishedAt: _requiredDate(json, 'published_at'),
      expiresAt: _optionalDate(json, 'expires_at'),
      displayOrder: _optionalInt(json, 'display_order') ?? 0,
      organizationId: _optionalInt(json, 'organization_id'),
      organizationSlug: _optionalText(json, 'organization_slug'),
      organizationName: _optionalText(json, 'organization_name'),
    );
  }
}

class PublicRiskDisclosure {
  const PublicRiskDisclosure({
    required this.version,
    required this.title,
    required this.content,
    required this.documentReference,
    required this.effectiveFrom,
    this.organizationId,
    this.organizationSlug,
    this.organizationName,
  });

  final String version;
  final String title;
  final String content;
  final String documentReference;
  final DateTime effectiveFrom;
  final int? organizationId;
  final String? organizationSlug;
  final String? organizationName;

  factory PublicRiskDisclosure.fromJson(Map<String, dynamic> json) {
    return PublicRiskDisclosure(
      version: _requiredText(json, 'version'),
      title: _requiredText(json, 'title'),
      content: _requiredText(json, 'content'),
      documentReference: _requiredText(json, 'document_reference'),
      effectiveFrom: _requiredDate(json, 'effective_from'),
      organizationId: _optionalInt(json, 'organization_id'),
      organizationSlug: _optionalText(json, 'organization_slug'),
      organizationName: _optionalText(json, 'organization_name'),
    );
  }
}

void _checkKeys(
  Map<String, dynamic> json,
  Set<String> required, {
  Set<String> optional = const <String>{},
}) {
  final missing = required.difference(json.keys.toSet());
  final extra = json.keys.toSet().difference(required).difference(optional);
  if (missing.isNotEmpty || extra.isNotEmpty) {
    throw FormatException(
      'Invalid content block fields. Missing: ${missing.join(', ')}; '
      'unsupported: ${extra.join(', ')}.',
    );
  }
}

String _requiredText(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is! String || value.trim().isEmpty) {
    throw FormatException('$key must be non-empty text.');
  }
  return value;
}

String? _optionalText(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value == null) return null;
  if (value is! String) {
    throw FormatException('$key must be text.');
  }
  return value;
}

int _requiredInt(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is! int) throw FormatException('$key must be an integer.');
  return value;
}

int? _optionalInt(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value == null) return null;
  if (value is! int) throw FormatException('$key must be an integer.');
  return value;
}

DateTime _requiredDate(Map<String, dynamic> json, String key) {
  final parsed = _optionalDate(json, key);
  if (parsed == null) {
    throw FormatException('$key must be a date or timestamp.');
  }
  return parsed;
}

DateTime? _optionalDate(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value == null) return null;
  if (value is! String) {
    throw FormatException('$key must be a date or timestamp.');
  }
  final parsed = DateTime.tryParse(value);
  if (parsed == null) {
    throw FormatException('$key must be a valid date or timestamp.');
  }
  return parsed.toLocal();
}

bool _isSafeUrl(String value) {
  if (value.contains('\\') || value.codeUnits.any((unit) => unit < 32)) {
    return false;
  }
  if (value.startsWith('/') && !value.startsWith('//')) return true;
  final uri = Uri.tryParse(value);
  return uri != null &&
      uri.scheme == 'https' &&
      uri.host.isNotEmpty &&
      uri.userInfo.isEmpty;
}
