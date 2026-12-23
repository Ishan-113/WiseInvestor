import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'privacy_value.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';

/// A full-page frame shared by all broker setups except Kite's existing wizard.
class BrokerSetupPage extends StatelessWidget {
  const BrokerSetupPage({
    super.key,
    required this.title,
    required this.content,
    required this.actions,
    this.busy = false,
  });

  final String title;
  final Widget content;
  final List<Widget> actions;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return PopScope(
      canPop: !busy,
      child: Scaffold(
        key: const ValueKey('broker-setup-page'),
        appBar: AppBar(title: Text(title), automaticallyImplyLeading: !busy),
        body: SafeArea(
          bottom: false,
          child: SingleChildScrollView(
            keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
            padding: const EdgeInsets.all(AppSpacing.s16),
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 880),
                child: content,
              ),
            ),
          ),
        ),
        bottomNavigationBar: DecoratedBox(
          decoration: BoxDecoration(
            color: theme.colorScheme.surface,
            border: Border(top: BorderSide(color: theme.dividerColor)),
          ),
          child: SafeArea(
            top: false,
            minimum: const EdgeInsets.all(AppSpacing.s12),
            child: Center(
              heightFactor: 1,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 880),
                child: Align(
                  alignment: Alignment.centerRight,
                  heightFactor: 1,
                  child: Wrap(
                    alignment: WrapAlignment.end,
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s8,
                    children: actions,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Mirrors the existing Kite setup: every numbered step is its own card
/// with its local instructions, input and action.
class BrokerSetupStepCard extends StatelessWidget {
  const BrokerSetupStepCard({
    super.key,
    required this.number,
    required this.title,
    required this.children,
    this.subtitle,
    this.statusLabel,
    this.statusVariant = AppStatusVariant.info,
  });

  final int number;
  final String title;
  final String? subtitle;
  final String? statusLabel;
  final AppStatusVariant statusVariant;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      key: ValueKey<String>('broker-step-$number'),
      header: AppSectionHeader(
        title: 'Step $number - $title',
        subtitle: subtitle,
        trailing: AppStatusBadge(
          label: statusLabel ?? 'Step $number',
          variant: statusVariant,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (var index = 0; index < children.length; index++) ...[
            if (index > 0) const SizedBox(height: AppSpacing.s12),
            children[index],
          ],
        ],
      ),
    );
  }
}

class BrokerSetupStack extends StatelessWidget {
  const BrokerSetupStack({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (var index = 0; index < children.length; index++) ...[
          if (index > 0) const SizedBox(height: AppSpacing.s16),
          children[index],
        ],
      ],
    );
  }
}

/// Scrolls to the step that needs attention after Flutter lays it out.
void revealBrokerSetupStep(GlobalKey key) {
  WidgetsBinding.instance.addPostFrameCallback((_) {
    final target = key.currentContext;
    if (target == null) return;
    Scrollable.ensureVisible(
      target,
      duration: MediaQuery.disableAnimationsOf(target)
          ? Duration.zero
          : const Duration(milliseconds: 260),
      curve: Curves.easeOutCubic,
    );
  });
}

class BrokerCopyBox extends StatelessWidget {
  const BrokerCopyBox({
    super.key,
    required this.label,
    required this.value,
    required this.copyLabel,
    required this.copiedMessage,
    this.maskIp = false,
  });

  final String label;
  final String value;
  final String copyLabel;
  final String copiedMessage;
  final bool maskIp;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final valueWidget = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: theme.textTheme.labelMedium),
        const SizedBox(height: AppSpacing.s4),
        if (maskIp)
          PrivacyValue(
            value: value,
            kind: PrivacyKind.ip,
            label: "assigned static IP",
          )
        else
          SelectableText(value),
      ],
    );
    final copy = TextButton.icon(
      onPressed: () async {
        await Clipboard.setData(ClipboardData(text: value));
        if (context.mounted) {
          ScaffoldMessenger.maybeOf(context)
              ?.showSnackBar(SnackBar(content: Text(copiedMessage)));
        }
      },
      icon: const Icon(Icons.copy_rounded, size: 16),
      label: Text(copyLabel),
    );
    return Container(
      width: double.infinity,
      decoration: BoxDecoration(
        border: Border.all(color: theme.dividerColor),
        borderRadius: BorderRadius.circular(10),
      ),
      padding: const EdgeInsets.all(AppSpacing.s12),
      child: LayoutBuilder(
        builder: (context, constraints) => constraints.maxWidth < 390
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  valueWidget,
                  const SizedBox(height: AppSpacing.s4),
                  copy,
                ],
              )
            : Row(
                children: [
                  Expanded(child: valueWidget),
                  const SizedBox(width: AppSpacing.s8),
                  copy,
                ],
              ),
      ),
    );
  }
}
