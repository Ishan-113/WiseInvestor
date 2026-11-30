import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../utilities/app_logger.dart';

/// Centralized, persisted controller for WiseInvestor's active [ThemeMode].
///
/// Defaults to [ThemeMode.system] on first launch and persists explicit
/// user selections (`system`, `light`, `dark`) via [SharedPreferences].
class ThemeController extends ChangeNotifier {
  ThemeController({
    ThemeMode initialMode = ThemeMode.system,
    this._preferences,
  }) : _themeMode = initialMode;

  /// Stable storage key for persisting the selected theme mode.
  static const String preferenceKey = 'wise_investor_theme_mode';

  final SharedPreferences? _preferences;
  ThemeMode _themeMode;
  bool _isDisposed = false;

  /// Currently active [ThemeMode].
  ThemeMode get themeMode => _themeMode;

  /// Asynchronously initializes a [ThemeController] from [SharedPreferences].
  ///
  /// Falls back to [ThemeMode.system] if no preference exists, the stored value
  /// is invalid, or preferences cannot be read. Never overwrites existing
  /// stored values during initialization.
  static Future<ThemeController> create({
    Future<SharedPreferences> Function()? preferencesLoader,
    void Function(ThemeController controller)? onCreated,
  }) async {
    SharedPreferences? preferences;
    var restoredMode = ThemeMode.system;

    try {
      preferences = await (preferencesLoader ?? SharedPreferences.getInstance)();
      final rawValue = preferences.getString(preferenceKey);
      restoredMode = parseThemeMode(rawValue);
    } catch (error) {
      AppLogger.info('Failed to load saved theme preference: $error');
      restoredMode = ThemeMode.system;
    }

    final controller = ThemeController(
      initialMode: restoredMode,
      preferences: preferences,
    );
    onCreated?.call(controller);
    return controller;
  }

  /// Updates the active [ThemeMode], notifies listeners, and persists the
  /// selection when it differs from the current mode.
  Future<void> setThemeMode(ThemeMode mode) async {
    if (_isDisposed || mode == _themeMode) {
      return;
    }

    _themeMode = mode;
    notifyListeners();

    final preferences = _preferences;
    if (preferences == null) {
      return;
    }

    try {
      await preferences.setString(preferenceKey, serializeThemeMode(mode));
    } catch (error) {
      AppLogger.info('Failed to persist theme preference: $error');
    }
  }

  /// Serializes a [ThemeMode] to a stable, human-readable storage string.
  static String serializeThemeMode(ThemeMode mode) {
    return switch (mode) {
      ThemeMode.system => 'system',
      ThemeMode.light => 'light',
      ThemeMode.dark => 'dark',
    };
  }

  /// Parses a stored preference string into a [ThemeMode], defaulting to
  /// [ThemeMode.system] for missing or unrecognized values.
  static ThemeMode parseThemeMode(String? value) {
    if (value == null) {
      return ThemeMode.system;
    }

    return switch (value.trim().toLowerCase()) {
      'light' => ThemeMode.light,
      'dark' => ThemeMode.dark,
      'system' => ThemeMode.system,
      _ => ThemeMode.system,
    };
  }

  @override
  void dispose() {
    _isDisposed = true;
    super.dispose();
  }
}
