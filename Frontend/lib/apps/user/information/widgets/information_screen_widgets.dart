import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_exception.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';

class InformationScreenShell extends StatelessWidget {
  const InformationScreenShell({
    super.key,
    required this.title,
    required this.child,
  });

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.s16),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 1040),
              child: child,
            ),
          ),
        ),
      ),
    );
  }
}

class InformationUnavailableScreen extends StatelessWidget {
  const InformationUnavailableScreen({
    super.key,
    required this.title,
    required this.description,
  });

  final String title;
  final String description;

  @override
  Widget build(BuildContext context) {
    return InformationScreenShell(
      title: title,
      child: AppEmptyState(
        title: title,
        description: description,
        icon: const Icon(Icons.info_outline_rounded),
      ),
    );
  }
}

class InformationLoadState<T> extends StatelessWidget {
  const InformationLoadState({
    super.key,
    required this.future,
    required this.onRetry,
    required this.builder,
    this.errorBuilder,
  });

  final Future<T> future;
  final VoidCallback onRetry;
  final Widget Function(BuildContext context, T value) builder;
  final Widget Function(BuildContext context, Object error)? errorBuilder;

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<T>(
      future: future,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return const Padding(
            padding: EdgeInsets.all(AppSpacing.s32),
            child: AppLoadingIndicator(message: 'Loading information'),
          );
        }
        if (snapshot.hasError) {
          return errorBuilder?.call(context, snapshot.error!) ??
              AppErrorState(
                title: 'Information unavailable',
                description: informationErrorDescription(snapshot.error!),
                onRetry: onRetry,
              );
        }
        final value = snapshot.data;
        if (value == null) {
          return AppErrorState(
            title: 'Information unavailable',
            description: 'No response was returned. Try again.',
            onRetry: onRetry,
          );
        }
        return builder(context, value);
      },
    );
  }
}

String informationErrorDescription(Object error) {
  if (error is ApiException) {
    if (error.code == 'NETWORK_ERROR') {
      return 'Could not connect to the public information service. Check the network connection and API server address, then retry.';
    }
    if (error.code == 'TIMEOUT_ERROR') {
      return 'The public information service did not respond in time. Check the connection and retry.';
    }
    if (error.statusCode != null) {
      return 'The public information service returned HTTP ${error.statusCode}. Try again; if the problem continues, check the backend service.';
    }
    if (error.code == 'MALFORMED_RESPONSE') {
      return 'The public information service returned a response the app could not read. Try again later.';
    }
  }
  return 'The public information service could not be reached. Check the connection and try again.';
}

class InformationResourceCard extends StatelessWidget {
  const InformationResourceCard({
    super.key,
    required this.title,
    required this.description,
    required this.icon,
    required this.onTap,
  });

  final String title;
  final String description;
  final IconData icon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AppCard(
      onTap: onTap,
      padding: const EdgeInsets.all(AppSpacing.s16),
      child: Row(
        children: [
          Icon(icon, color: theme.colorScheme.primary),
          const SizedBox(width: AppSpacing.s12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, style: theme.textTheme.titleSmall),
                const SizedBox(height: AppSpacing.s4),
                Text(description, style: theme.textTheme.bodySmall),
              ],
            ),
          ),
          const SizedBox(width: AppSpacing.s8),
          Icon(
            Icons.arrow_forward_ios_rounded,
            size: 15,
            color: theme.colorScheme.onSurfaceVariant,
          ),
        ],
      ),
    );
  }
}
