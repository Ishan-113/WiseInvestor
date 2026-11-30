import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../../core/config/app_environment.dart';
import '../../../core/services/app_bootstrap.dart';
import '../../../shared/themes/theme_controller.dart';
import '../../../shared/themes/theme_scope.dart';
import '../navigation/admin_router.dart';
import '../navigation/admin_routes.dart';
import 'admin_theme.dart';

class AdminApp extends StatefulWidget {
  AdminApp({
    super.key,
    AppBootstrap? bootstrap,
    this.themeController,
    this.preferencesLoader,
    this.onThemeControllerCreated,
  }) : bootstrap =
           bootstrap ?? AppBootstrap.initialize(flavor: AppFlavor.admin);

  final AppBootstrap bootstrap;
  final ThemeController? themeController;
  final Future<SharedPreferences> Function()? preferencesLoader;
  final void Function(ThemeController controller)? onThemeControllerCreated;

  @override
  State<AdminApp> createState() => _AdminAppState();
}

class _AdminAppState extends State<AdminApp> {
  ThemeController? _themeController;
  bool _ownsController = false;
  bool _isLoading = true;
  int _asyncGeneration = 0;

  @override
  void initState() {
    super.initState();
    widget.bootstrap.initializeAuthentication();
    final injectedController = widget.themeController;
    if (injectedController != null) {
      _themeController = injectedController;
      _ownsController = false;
      _isLoading = false;
    } else {
      _ownsController = true;
      _isLoading = true;
      _initializeThemeController();
    }
  }

  @override
  void didUpdateWidget(covariant AdminApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.themeController != oldWidget.themeController) {
      _asyncGeneration++;
      if (_ownsController) {
        _themeController?.dispose();
      }
      final injectedController = widget.themeController;
      if (injectedController != null) {
        setState(() {
          _themeController = injectedController;
          _ownsController = false;
          _isLoading = false;
        });
      } else {
        setState(() {
          _themeController = null;
          _ownsController = true;
          _isLoading = true;
        });
        _initializeThemeController();
      }
    }
  }

  Future<void> _initializeThemeController() async {
    final generation = _asyncGeneration;
    try {
      final controller = await ThemeController.create(
        preferencesLoader: widget.preferencesLoader,
        onCreated: widget.onThemeControllerCreated,
      );
      if (!mounted || generation != _asyncGeneration) {
        controller.dispose();
        return;
      }
      setState(() {
        _themeController = controller;
        _isLoading = false;
      });
    } catch (_) {
      if (!mounted || generation != _asyncGeneration) {
        return;
      }
      setState(() {
        _themeController = ThemeController();
        _isLoading = false;
      });
    }
  }

  @override
  void dispose() {
    _asyncGeneration++;
    if (_ownsController) {
      _themeController?.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_isLoading || _themeController == null) {
      return const MaterialApp(
        debugShowCheckedModeBanner: false,
        home: Scaffold(body: Center(child: CircularProgressIndicator())),
      );
    }

    final controller = _themeController!;
    final router = AdminRouter(
      config: widget.bootstrap.config,
      authService: widget.bootstrap.authService,
    );

    return ThemeScope(
      controller: controller,
      child: ListenableBuilder(
        listenable: controller,
        builder: (context, _) {
          return MaterialApp(
            title: widget.bootstrap.config.appTitle,
            debugShowCheckedModeBanner: false,
            theme: AdminTheme.light,
            darkTheme: AdminTheme.dark,
            themeMode: controller.themeMode,
            initialRoute: AdminRoutes.home,
            onGenerateRoute: router.onGenerateRoute,
            onUnknownRoute: router.onUnknownRoute,
          );
        },
      ),
    );
  }
}
