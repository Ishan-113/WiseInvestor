import 'package:flutter_test/flutter_test.dart';
import 'package:wise_investor/apps/user/information/models/information_models.dart';

void main() {
  group('InformationContentBlock', () {
    test('parses all supported structured block types', () {
      final blocks = <Map<String, dynamic>>[
        <String, dynamic>{'type': 'heading', 'level': 2, 'text': 'Heading'},
        <String, dynamic>{'type': 'paragraph', 'text': 'Paragraph'},
        <String, dynamic>{
          'type': 'image',
          'url': '/media/diagram.png',
          'alt': 'Diagram',
          'caption': 'Caption',
        },
        <String, dynamic>{
          'type': 'bullet_list',
          'items': <String>['One', 'Two'],
        },
        <String, dynamic>{
          'type': 'numbered_list',
          'items': <String>['First', 'Second'],
        },
        <String, dynamic>{
          'type': 'link',
          'label': 'External',
          'url': 'https://example.test/page',
        },
        <String, dynamic>{
          'type': 'call_to_action',
          'label': 'Open',
          'url': '/information/guide/',
        },
      ];

      expect(
        blocks.map(InformationContentBlock.fromJson).map((block) => block.type),
        InformationContentBlockType.values,
      );
    });

    test(
      'rejects unknown, malformed, executable URL and unexpected fields',
      () {
        expect(
          () => InformationContentBlock.fromJson(<String, dynamic>{
            'type': 'raw_html',
            'html': '<script>alert(1)</script>',
          }),
          throwsFormatException,
        );
        expect(
          () => InformationContentBlock.fromJson(<String, dynamic>{
            'type': 'heading',
            'level': 7,
            'text': 'Bad level',
          }),
          throwsFormatException,
        );
        expect(
          () => InformationContentBlock.fromJson(<String, dynamic>{
            'type': 'link',
            'label': 'Unsafe',
            'url': 'javascript:alert(1)',
          }),
          throwsFormatException,
        );
        expect(
          () => InformationContentBlock.fromJson(<String, dynamic>{
            'type': 'paragraph',
            'text': 'Text',
            'html': '<b>ignored?</b>',
          }),
          throwsFormatException,
        );
      },
    );
  });

  test('parses public page, FAQ, announcement and risk disclosure records', () {
    final page = InformationPage.fromJson(<String, dynamic>{
      'slug': 'getting-started',
      'version': 2,
      'title': 'Getting started',
      'summary': 'Overview',
      'content_blocks': <Map<String, dynamic>>[
        <String, dynamic>{'type': 'paragraph', 'text': 'Content'},
      ],
      'effective_from': '2026-01-01',
      'published_at': '2026-01-01T10:00:00Z',
      'updated_at': '2026-01-01T10:00:00Z',
      'display_order': 3,
    });
    final faq = InformationFAQ.fromJson(<String, dynamic>{
      'id': 5,
      'question': 'Question?',
      'answer': 'Answer.',
      'category': 'Account',
      'display_order': 1,
    });
    final announcement = PublicAnnouncement.fromJson(<String, dynamic>{
      'id': 8,
      'title': 'Update',
      'summary': 'Summary',
      'content_blocks': <Map<String, dynamic>>[
        <String, dynamic>{'type': 'paragraph', 'text': 'Details'},
      ],
      'published_at': '2026-02-01T10:00:00Z',
      'expires_at': null,
      'display_order': 0,
    });
    final disclosure = PublicRiskDisclosure.fromJson(<String, dynamic>{
      'version': '2.0',
      'title': 'Risk disclosure',
      'content': 'Risk text',
      'document_reference': 'DISCLOSURE-2',
      'effective_from': '2026-03-01',
    });

    expect(page.version, 2);
    expect(page.contentBlocks.single.text, 'Content');
    expect(faq.category, 'Account');
    expect(announcement.contentBlocks.single.text, 'Details');
    expect(disclosure.version, '2.0');
  });
}
