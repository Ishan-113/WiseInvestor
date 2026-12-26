import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../navigation/user_routes.dart';
import '../models/information_models.dart';
import '../screens/information_page_catalog.dart';

typedef InformationExternalLinkLauncher = Future<bool> Function(Uri uri);

class InformationContentBlocks extends StatelessWidget {
  const InformationContentBlocks({
    super.key,
    required this.blocks,
    this.imageBaseUri,
    this.onOpenExternalUrl,
  });

  final List<InformationContentBlock> blocks;
  final Uri? imageBaseUri;
  final InformationExternalLinkLauncher? onOpenExternalUrl;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var index = 0; index < blocks.length; index++) ...[
          if (index > 0) const SizedBox(height: AppSpacing.s16),
          _buildBlock(context, blocks[index]),
        ],
      ],
    );
  }

  Widget _buildBlock(BuildContext context, InformationContentBlock block) {
    final theme = Theme.of(context);
    switch (block.type) {
      case InformationContentBlockType.heading:
        final style = switch (block.level) {
          1 => theme.textTheme.headlineLarge,
          2 => theme.textTheme.headlineMedium,
          _ => theme.textTheme.titleLarge,
        };
        return Semantics(
          header: true,
          child: _buildFormattedText(block.text ?? '', style),
        );
      case InformationContentBlockType.paragraph:
        return _buildFormattedText(block.text ?? '', theme.textTheme.bodyLarge);
      case InformationContentBlockType.image:
        return _buildImage(context, block);
      case InformationContentBlockType.bulletList:
      case InformationContentBlockType.numberedList:
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (var index = 0; index < block.items.length; index++)
              Padding(
                padding: const EdgeInsets.only(bottom: AppSpacing.s8),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SizedBox(
                      width: 28,
                      child: Text(
                        block.type == InformationContentBlockType.bulletList
                            ? '\u2022'
                            : '${index + 1}.',
                        style: theme.textTheme.bodyLarge,
                      ),
                    ),
                    Expanded(
                      child: _buildFormattedText(
                        block.items[index],
                        theme.textTheme.bodyLarge,
                      ),
                    ),
                  ],
                ),
              ),
          ],
        );
      case InformationContentBlockType.link:
      case InformationContentBlockType.callToAction:
        final label = block.label ?? '';
        return Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            onPressed: () => _openLink(context, block.url ?? ''),
            icon: Icon(
              block.type == InformationContentBlockType.callToAction
                  ? Icons.open_in_new_rounded
                  : Icons.link_rounded,
            ),
            label: Text(label),
          ),
        );
    }
  }

  Widget _buildImage(BuildContext context, InformationContentBlock block) {
    final rawUrl = block.url;
    if (rawUrl == null) return const SizedBox.shrink();
    final uri = Uri.parse(rawUrl);
    final resolvedUri = uri.hasScheme ? uri : imageBaseUri?.resolve(rawUrl);
    if (resolvedUri == null) {
      return AppEmptyState(
        title: block.alt ?? 'Image unavailable',
        description: block.caption,
        icon: const Icon(Icons.image_not_supported_outlined),
        padding: const EdgeInsets.all(AppSpacing.s16),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(10),
          child: Image.network(
            resolvedUri.toString(),
            semanticLabel: block.alt,
            fit: BoxFit.contain,
            loadingBuilder: (context, child, progress) {
              if (progress == null) return child;
              return const SizedBox(height: 180, child: AppLoadingIndicator());
            },
            errorBuilder: (context, error, stackTrace) => Container(
              width: double.infinity,
              padding: const EdgeInsets.all(AppSpacing.s24),
              color: Theme.of(context).colorScheme.surfaceContainerHighest,
              child: Column(
                children: [
                  const Icon(Icons.image_not_supported_outlined),
                  const SizedBox(height: AppSpacing.s8),
                  Text(block.alt ?? 'Image unavailable'),
                ],
              ),
            ),
          ),
        ),
        if (block.caption != null && block.caption!.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.s8),
          Text(block.caption!, style: Theme.of(context).textTheme.bodySmall),
        ],
      ],
    );
  }

  Future<void> _openLink(BuildContext context, String rawUrl) async {
    final uri = Uri.parse(rawUrl);
    if (!uri.hasScheme) {
      _openInternalPath(context, uri.path);
      return;
    }

    final launch =
        onOpenExternalUrl ??
        (Uri value) => launchUrl(value, mode: LaunchMode.externalApplication);
    try {
      final opened = await launch(uri);
      if (!opened && context.mounted) {
        _showLinkError(context);
      }
    } on PlatformException {
      if (context.mounted) _showLinkError(context);
    } on MissingPluginException {
      if (context.mounted) _showLinkError(context);
    }
  }

  void _openInternalPath(BuildContext context, String path) {
    final normalized = path.length > 1 && path.endsWith('/')
        ? path.substring(0, path.length - 1)
        : path;
    switch (normalized) {
      case '/information':
        Navigator.of(context).pushNamed(UserRoutes.informationHub);
        return;
      case '/information/faqs':
        Navigator.of(context).pushNamed(UserRoutes.informationFaqs);
        return;
      case '/information/announcements':
        Navigator.of(context).pushNamed(UserRoutes.informationAnnouncements);
        return;
      case '/information/risk-disclosure':
        Navigator.of(context).pushNamed(UserRoutes.informationRiskDisclosure);
        return;
      default:
        if (normalized.startsWith('/information/')) {
          final slug = normalized.substring('/information/'.length);
          if (slug.isNotEmpty && !slug.contains('/')) {
            Navigator.of(context).pushNamed(
              UserRoutes.informationPage,
              arguments: InformationPageRouteArguments(
                slug: slug,
                title: informationPageTitle(slug),
              ),
            );
            return;
          }
        }
        Navigator.of(context).pushNamed(path);
    }
  }

  static final RegExp _inlineFormattingPattern = RegExp(
    r'\*\*\*([^\*\n](?:[^\n]*?[^\*\n])?)\*\*\*'
    r'|\*\*([^\*\n](?:[^\n]*?[^\*\n])?)\*\*'
    r'|(?<!\*)\*([^\*\s](?:[^\n]*?[^\*\s])?)\*(?!\*)',
  );

  Widget _buildFormattedText(String text, TextStyle? style) {
    final matches = _inlineFormattingPattern.allMatches(text).toList();
    if (matches.isEmpty) {
      return Text(text, style: style);
    }

    final spans = <InlineSpan>[];
    var cursor = 0;
    for (final match in matches) {
      if (match.start > cursor) {
        spans.add(TextSpan(text: text.substring(cursor, match.start)));
      }
      final boldItalic = match.group(1);
      final bold = match.group(2);
      final italic = match.group(3);
      if (boldItalic != null) {
        spans.add(
          TextSpan(
            text: boldItalic,
            style: const TextStyle(
              fontWeight: FontWeight.w700,
              fontStyle: FontStyle.italic,
            ),
          ),
        );
      } else if (bold != null) {
        spans.add(
          TextSpan(
            text: bold,
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
        );
      } else if (italic != null) {
        spans.add(
          TextSpan(
            text: italic,
            style: const TextStyle(fontStyle: FontStyle.italic),
          ),
        );
      }
      cursor = match.end;
    }
    if (cursor < text.length) {
      spans.add(TextSpan(text: text.substring(cursor)));
    }

    return Text.rich(TextSpan(style: style, children: spans));
  }

  void _showLinkError(BuildContext context) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(const SnackBar(content: Text('Unable to open this link.')));
  }
}
