import 'package:material_ui/material_ui.dart';

/// Data model representing a navigation destination item.
class AppNavItem {
  const AppNavItem({
    required this.id,
    required this.label,
    required this.icon,
    this.activeIcon,
    this.badgeCount,
    this.badgeText,
    this.enabled = true,
  });

  /// Unique identifier or route key for the navigation item.
  final String id;

  /// Display label.
  final String label;

  /// Default icon.
  final IconData icon;

  /// Optional active/selected icon.
  final IconData? activeIcon;

  /// Optional numeric notification badge count.
  final int? badgeCount;

  /// Optional custom text badge.
  final String? badgeText;

  /// Whether the navigation item is enabled.
  final bool enabled;
}
