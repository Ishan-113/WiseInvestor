import 'package:material_ui/material_ui.dart';

enum PrivacyKind { ip, email, phone }

/// Masks presentation only. The authorized account value remains usable for
/// broker configuration and deliberate copy/reveal actions.
String maskPrivateValue(String value, PrivacyKind kind) {
  if (value.trim().isEmpty) return '-';
  switch (kind) {
    case PrivacyKind.ip:
      final parts = value.trim().split('.');
      if (parts.length == 4 &&
          parts.every((part) {
            final n = int.tryParse(part);
            return n != null && n >= 0 && n <= 255;
          })) {
        return '${parts.first}.***.***.${parts.last}';
      }
      return '****';
    case PrivacyKind.email:
      final parts = value.trim().split('@');
      if (parts.length != 2 || parts.first.isEmpty || parts.last.isEmpty) {
        return '****';
      }
      final domain = parts.last.split('.');
      if (domain.first.isEmpty) return '****';
      return '${parts.first[0]}***@${domain.first[0]}***'
          '${domain.length > 1 && domain.last.isNotEmpty ? '.${domain.last}' : ''}';
    case PrivacyKind.phone:
      final digits = value.replaceAll(RegExp(r'[^0-9]'), '');
      return digits.length > 4
          ? '****${digits.substring(digits.length - 4)}'
          : '****';
  }
}

class PrivacyValue extends StatefulWidget {
  const PrivacyValue({
    super.key,
    required this.value,
    required this.kind,
    required this.label,
    this.prefix = '',
    this.style,
    this.alignment = TextAlign.start,
  });

  final String value;
  final PrivacyKind kind;
  final String label;
  final String prefix;
  final TextStyle? style;
  final TextAlign alignment;

  @override
  State<PrivacyValue> createState() => _PrivacyValueState();
}

class _PrivacyValueState extends State<PrivacyValue> {
  bool _revealed = false;

  @override
  void didUpdateWidget(covariant PrivacyValue oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.value != widget.value ||
        oldWidget.kind != widget.kind ||
        oldWidget.label != widget.label) {
      _revealed = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final value = _revealed
        ? widget.value
        : maskPrivateValue(widget.value, widget.kind);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Flexible(
          child: Text(
            '${widget.prefix}$value',
            style: widget.style,
            textAlign: widget.alignment,
          ),
        ),
        IconButton(
          tooltip: '${_revealed ? 'Hide' : 'Show'} ${widget.label}',
          visualDensity: VisualDensity.compact,
          iconSize: 18,
          constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
          padding: EdgeInsets.zero,
          onPressed: () => setState(() => _revealed = !_revealed),
          icon: Icon(
            _revealed
                ? Icons.visibility_off_outlined
                : Icons.visibility_outlined,
          ),
        ),
      ],
    );
  }
}
