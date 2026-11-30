import 'package:material_ui/material_ui.dart';

import 'theme_controller.dart';

/// Exposes a shared [ThemeController] down the widget tree for both the
/// User and Admin applications without creating duplicate controllers.
///
/// Intended usage:
/// - Wrap the app root (above or around [MaterialApp]) with [ThemeScope]:
///   ```dart
///   ThemeScope(
///     controller: themeController,
///     child: Builder(
///       builder: (context) => MaterialApp(
///         themeMode: ThemeScope.modeOf(context),
///         ...
///       ),
///     ),
///   )
///   ```
/// - Read and subscribe to theme changes in widgets via [ThemeScope.of] or
///   [ThemeScope.modeOf].
/// - Retrieve the controller without subscribing (e.g., in callbacks) via
///   [ThemeScope.read].
class ThemeScope extends InheritedNotifier<ThemeController> {
  const ThemeScope({
    super.key,
    required ThemeController controller,
    required super.child,
  }) : super(notifier: controller);

  /// Returns the nearest [ThemeController] and registers [context] to rebuild
  /// whenever [ThemeController] notifies listeners.
  static ThemeController of(BuildContext context) {
    final controller = maybeOf(context);
    if (controller == null) {
      throw FlutterError(
        'ThemeScope.of() was called with a BuildContext that does not contain '
        'a ThemeScope ancestor.',
      );
    }
    return controller;
  }

  /// Returns the nearest [ThemeController] if present and subscribes [context]
  /// to theme changes.
  static ThemeController? maybeOf(BuildContext context) {
    return context.dependOnInheritedWidgetOfExactType<ThemeScope>()?.notifier;
  }

  /// Returns the nearest [ThemeController] without subscribing [context] to
  /// rebuilds. Useful inside button callbacks and event handlers.
  static ThemeController read(BuildContext context) {
    final scope = context.getInheritedWidgetOfExactType<ThemeScope>();
    final controller = scope?.notifier;
    if (controller == null) {
      throw FlutterError(
        'ThemeScope.read() was called with a BuildContext that does not '
        'contain a ThemeScope ancestor.',
      );
    }
    return controller;
  }

  /// Convenience helper that subscribes [context] and returns the active
  /// [ThemeMode].
  static ThemeMode modeOf(BuildContext context) => of(context).themeMode;
}
