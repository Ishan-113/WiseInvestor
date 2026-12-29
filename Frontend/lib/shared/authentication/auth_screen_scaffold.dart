import 'package:flutter/foundation.dart' show kDebugMode;
import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';

/// Shared responsive shell for all Intuvane authentication screens.
///
/// Uses the existing card, spacing and responsive components so both apps
/// keep the same institutional visual language without sharing app-specific
/// copy or navigation.
class AuthScreenScaffold extends StatelessWidget {
  const AuthScreenScaffold({
    super.key,
    required this.appBarTitle,
    required this.eyebrow,
    required this.headline,
    required this.description,
    required this.child,
    this.footer,
    this.environmentLabel,
    this.showEnvironmentDiagnostic = false,
    this.icon = Icons.lock_outlined,
    this.showBackButton = false,
    this.showPlatformMark = true,
  });

  final String appBarTitle;
  final String eyebrow;
  final String headline;
  final String description;
  final Widget child;
  final Widget? footer;
  final String? environmentLabel;
  final bool showEnvironmentDiagnostic;
  final IconData icon;
  final bool showBackButton;
  final bool showPlatformMark;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title:
            showPlatformMark &&
                (appBarTitle == 'Intuvane' || appBarTitle == 'Intuvane Admin')
            ? IntuvaneBrandTitle(title: appBarTitle)
            : Text(appBarTitle),
        leading: showBackButton ? const BackButton() : null,
      ),
      body: SafeArea(
        child: AppResponsiveLayout(
          mobileBuilder: (_) => _content(context, maxWidth: 520),
          tabletBuilder: (_) => _content(context, maxWidth: 640),
          desktopBuilder: (_) => _content(context, maxWidth: 720),
        ),
      ),
    );
  }

  Widget _content(BuildContext context, {required double maxWidth}) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    return LayoutBuilder(
      builder: (context, constraints) {
        return SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.s16),
          child: ConstrainedBox(
            constraints: BoxConstraints(
              minHeight: (constraints.maxHeight - AppSpacing.s32)
                  .clamp(0.0, double.infinity)
                  .toDouble(),
            ),
            child: Center(
              child: ConstrainedBox(
                constraints: BoxConstraints(maxWidth: maxWidth),
                child: AppCard(
                  header: Row(
                    children: [
                      CircleAvatar(
                        backgroundColor: colorScheme.primaryContainer,
                        foregroundColor: colorScheme.onPrimaryContainer,
                        child: Icon(icon),
                      ),
                      const SizedBox(width: AppSpacing.s12),
                      Expanded(
                        child: Text(
                          eyebrow,
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Semantics(
                        header: true,
                        child: Text(
                          headline,
                          style: theme.textTheme.headlineSmall?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s8),
                      Text(
                        description,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s24),
                      child,
                      if (footer != null) ...<Widget>[
                        const SizedBox(height: AppSpacing.s16),
                        footer!,
                      ],
                      if (kDebugMode &&
                          showEnvironmentDiagnostic &&
                          environmentLabel != null &&
                          environmentLabel!.toLowerCase() !=
                              'production') ...<Widget>[
                        const SizedBox(height: AppSpacing.s24),
                        Text(
                          'Environment: $environmentLabel',
                          style: theme.textTheme.labelSmall?.copyWith(
                            color: colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
