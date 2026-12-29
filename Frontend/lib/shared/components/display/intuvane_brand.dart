import 'package:material_ui/material_ui.dart';

/// Platform-only mark. Tenant logo selection stays with the tenant-specific UI.
class IntuvaneMark extends StatelessWidget {
  const IntuvaneMark({super.key, this.size = 36, this.onDark});

  final double size;
  final bool? onDark;

  @override
  Widget build(BuildContext context) {
    final dark = onDark ?? Theme.of(context).brightness == Brightness.dark;
    return Image.asset(
      dark
          ? 'assets/branding/intuvane-mark-dark.png'
          : 'assets/branding/intuvane-mark.png',
      key: const ValueKey('intuvane-platform-mark'),
      width: size,
      height: size,
      fit: BoxFit.contain,
      excludeFromSemantics: true,
      filterQuality: FilterQuality.high,
    );
  }
}

/// Brand title for platform entry points, preserving text accessibility.
class IntuvaneBrandTitle extends StatelessWidget {
  const IntuvaneBrandTitle({super.key, this.title = 'Intuvane', this.onDark});

  final String title;
  final bool? onDark;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      IntuvaneMark(size: 32, onDark: onDark),
      const SizedBox(width: 8),
      Flexible(child: Text(title, overflow: TextOverflow.ellipsis)),
    ],
  );
}
