import 'package:material_ui/material_ui.dart';

import '../themes/app_theme_foundation.dart';

class AppIdentityScaffold extends StatelessWidget {
  const AppIdentityScaffold({
    super.key,
    required this.appBarTitle,
    required this.appLabel,
    required this.headline,
    required this.description,
    required this.environmentLabel,
    required this.icon,
  });

  final String appBarTitle;
  final String appLabel;
  final String headline;
  final String description;
  final String environmentLabel;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: Text(appBarTitle),
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Padding(
            padding: const EdgeInsets.all(AppThemeFoundation.pagePadding),
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(AppThemeFoundation.pagePadding),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        CircleAvatar(
                          backgroundColor: colorScheme.primaryContainer,
                          foregroundColor: colorScheme.onPrimaryContainer,
                          child: Icon(icon),
                        ),
                        const SizedBox(width: 12),
                        Chip(
                          label: Text(appLabel),
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    Text(
                      headline,
                      style: theme.textTheme.headlineSmall,
                    ),
                    const SizedBox(height: 8),
                    Text(
                      description,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: colorScheme.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      'Environment: $environmentLabel',
                      style: theme.textTheme.labelMedium?.copyWith(
                        color: colorScheme.primary,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
