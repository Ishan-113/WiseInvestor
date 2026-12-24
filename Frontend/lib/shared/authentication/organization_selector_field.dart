import 'package:material_ui/material_ui.dart';

import '../../core/organizations/organization_context_controller.dart';
import '../../core/organizations/organization_model.dart';
import '../components/components.dart';
import '../themes/app_colors.dart';
import '../themes/app_spacing.dart';

class OrganizationSelectorField extends StatelessWidget {
  const OrganizationSelectorField({
    super.key,
    required this.controller,
    this.label = 'Organization',
    this.hintText = 'Select your organization',
    this.helperText,
    this.isRequired = true,
    this.enabled = true,
    this.emptyMessage = 'No active organizations are available right now.',
    this.requiredErrorMessage = 'Please select an organization.',
    this.onOrganizationChanged,
  });

  final OrganizationContextController controller;
  final String label;
  final String hintText;
  final String? helperText;
  final bool isRequired;
  final bool enabled;
  final String emptyMessage;
  final String requiredErrorMessage;
  final ValueChanged<OrganizationSummary?>? onOrganizationChanged;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final orgs = controller.organizations;
        final selected = controller.selectedOrganization;
        final selectedSlug =
            selected != null && orgs.any((org) => org.slug == selected.slug)
            ? selected.slug
            : null;

        if (controller.isLoading && orgs.isEmpty) {
          return _OrganizationStatusField(
            label: label,
            isRequired: isRequired,
            enabled: enabled,
            validator: isRequired
                ? (_) => 'Loading organizations. Please wait.'
                : null,
            child: const Row(
              children: <Widget>[
                SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
                SizedBox(width: AppSpacing.s12),
                Expanded(child: Text('Loading organizations...')),
              ],
            ),
          );
        }

        if (controller.error != null && orgs.isEmpty) {
          return _OrganizationStatusField(
            label: label,
            isRequired: isRequired,
            enabled: enabled,
            validator: isRequired ? (_) => requiredErrorMessage : null,
            child: AppFeedbackBanner(
              message: controller.error!,
              variant: AppFeedbackVariant.error,
              padding: const EdgeInsets.all(AppSpacing.s12),
              action: controller.canLoad
                  ? AppButton(
                      text: 'Retry',
                      variant: AppButtonVariant.text,
                      size: AppButtonSize.small,
                      onPressed: () =>
                          controller.loadOrganizations(force: true),
                    )
                  : null,
            ),
          );
        }

        if (controller.hasLoaded && orgs.isEmpty) {
          return _OrganizationStatusField(
            label: label,
            isRequired: isRequired,
            enabled: enabled,
            validator: isRequired ? (_) => requiredErrorMessage : null,
            child: AppFeedbackBanner(
              message: emptyMessage,
              variant: AppFeedbackVariant.warning,
              padding: const EdgeInsets.all(AppSpacing.s12),
              action: controller.canLoad
                  ? AppButton(
                      text: 'Refresh',
                      variant: AppButtonVariant.text,
                      size: AppButtonSize.small,
                      onPressed: () =>
                          controller.loadOrganizations(force: true),
                    )
                  : null,
            ),
          );
        }

        return FormField<String>(
          key: ValueKey<String>(
            'org-selector-${selectedSlug ?? 'none'}-${orgs.length}',
          ),
          initialValue: selectedSlug,
          validator: isRequired
              ? (value) => (value == null || value.trim().isEmpty)
                    ? requiredErrorMessage
                    : null
              : null,
          builder: (fieldState) {
            return AppDropdown<String>(
              label: label,
              hintText: hintText,
              helperText: helperText,
              errorText: fieldState.errorText,
              isRequired: isRequired,
              enabled: enabled && !controller.isLoading && orgs.isNotEmpty,
              semanticsLabel: label,
              prefixIcon: const Icon(Icons.business_outlined),
              value: selectedSlug,
              items: orgs
                  .map(
                    (org) => DropdownMenuItem<String>(
                      value: org.slug,
                      child: Text(org.name, overflow: TextOverflow.ellipsis),
                    ),
                  )
                  .toList(growable: false),
              onChanged: (slug) async {
                fieldState.didChange(slug);
                await controller.selectBySlug(slug);
                onOrganizationChanged?.call(controller.selectedOrganization);
              },
            );
          },
        );
      },
    );
  }
}

class _OrganizationStatusField extends StatelessWidget {
  const _OrganizationStatusField({
    required this.label,
    required this.isRequired,
    required this.enabled,
    required this.child,
    this.validator,
  });

  final String label;
  final bool isRequired;
  final bool enabled;
  final Widget child;
  final FormFieldValidator<String>? validator;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    final palette = AppColors.of(context);

    return FormField<String>(
      validator: validator,
      builder: (fieldState) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            AppFieldLabel(
              label: label,
              isRequired: isRequired,
              enabled: enabled,
            ),
            Container(
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.s12,
                vertical: AppSpacing.s12,
              ),
              decoration: BoxDecoration(
                color: palette.surface,
                borderRadius: AppRadius.mediumAll,
                border: Border.all(
                  color: fieldState.hasError
                      ? theme.colorScheme.error
                      : palette.border,
                ),
              ),
              child: child,
            ),
            if (fieldState.hasError)
              AppFieldErrorText(
                errorText: fieldState.errorText,
                enabled: enabled,
              ),
          ],
        );
      },
    );
  }
}

class OrganizationContextBadge extends StatelessWidget {
  const OrganizationContextBadge({
    super.key,
    required this.organization,
    this.onChangePressed,
  });

  final OrganizationSummary? organization;
  final VoidCallback? onChangePressed;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final selected = organization;

    return Container(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.s12,
        vertical: AppSpacing.s8,
      ),
      decoration: BoxDecoration(
        color: colorScheme.surfaceContainerHighest.withValues(alpha: 0.45),
        borderRadius: AppRadius.mediumAll,
        border: Border.all(color: colorScheme.outlineVariant),
      ),
      child: Row(
        children: <Widget>[
          Icon(
            Icons.business_outlined,
            size: 18,
            color: selected != null
                ? colorScheme.primary
                : colorScheme.onSurfaceVariant,
          ),
          const SizedBox(width: AppSpacing.s8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Text(
                  'Organization',
                  style: theme.textTheme.labelSmall?.copyWith(
                    color: colorScheme.onSurfaceVariant,
                  ),
                ),
                Text(
                  selected?.name ?? 'No organization selected',
                  style: theme.textTheme.bodyMedium?.copyWith(
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ),
          ),
          if (onChangePressed != null)
            AppButton(
              text: selected == null ? 'Select' : 'Change',
              variant: AppButtonVariant.text,
              size: AppButtonSize.small,
              onPressed: onChangePressed,
            ),
        ],
      ),
    );
  }
}
