import 'package:material_ui/material_ui.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:shared_preferences/shared_preferences.dart';

import '../../../core/config/app_environment.dart';
import '../../../core/services/app_bootstrap.dart';
import '../../../shared/themes/theme_controller.dart';
import '../../../shared/themes/theme_scope.dart';
import '../navigation/user_router.dart';
import '../navigation/user_routes.dart';
import 'user_theme.dart';

class UserApp extends StatefulWidget {
  UserApp({
    super.key,
    AppBootstrap? bootstrap,
    this.themeController,
    this.preferencesLoader,
    this.onThemeControllerCreated,
  }) : bootstrap = bootstrap ?? AppBootstrap.initialize(flavor: AppFlavor.user);

  final AppBootstrap bootstrap;
  final ThemeController? themeController;
  final Future<SharedPreferences> Function()? preferencesLoader;
  final void Function(ThemeController controller)? onThemeControllerCreated;

  @override
  State<UserApp> createState() => _UserAppState();
}

class _UserAppState extends State<UserApp> {
  ThemeController? _themeController;
  bool _ownsController = false;
  bool _isLoading = true;
  int _asyncGeneration = 0;
  late final String _initialRoute;

  @override
  void initState() {
    super.initState();
    // Capture the link before asynchronous preferences/session initialization.
    // A temporary MaterialApp would create a Navigator and could replace the URL.
    _initialRoute = kIsWeb
        ? (Uri.base.fragment.startsWith('/')
              ? Uri.base.fragment
              : Uri.base.path.isEmpty
              ? '/'
              : Uri.base.path)
        : UserRoutes.login;
    widget.bootstrap.authService.addListener(_syncOrganizationContext);
    _syncOrganizationContext();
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

  void _syncOrganizationContext() {
    widget.bootstrap.organizationContext?.syncFromAuthenticatedSession(
      widget.bootstrap.authService.session,
    );
  }

  @override
  void didUpdateWidget(covariant UserApp oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(
      oldWidget.bootstrap.authService,
      widget.bootstrap.authService,
    )) {
      oldWidget.bootstrap.authService.removeListener(_syncOrganizationContext);
      widget.bootstrap.authService.addListener(_syncOrganizationContext);
      _syncOrganizationContext();
    }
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
    widget.bootstrap.authService.removeListener(_syncOrganizationContext);
    if (_ownsController) {
      _themeController?.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_isLoading || _themeController == null) {
      return Directionality(
        textDirection: TextDirection.ltr,
        child: Theme(
          data: UserTheme.dark,
          child: const Material(
            color: Color(0xFF08152E),
            child: Center(child: CircularProgressIndicator(strokeWidth: 2.5)),
          ),
        ),
      );
    }

    final controller = _themeController!;
    final router = UserRouter(
      config: widget.bootstrap.config,
      authService: widget.bootstrap.authService,
      apiClient: widget.bootstrap.apiClient,
      organizationContext: widget.bootstrap.organizationContext,
    );

    return ThemeScope(
      controller: controller,
      child: ListenableBuilder(
        listenable: Listenable.merge([
          controller,
          if (widget.bootstrap.organizationContext != null)
            widget.bootstrap.organizationContext!,
        ]),
        builder: (context, _) {
          final scope = widget.bootstrap.authService.tenantScope;
          final selected =
              widget.bootstrap.organizationContext?.selectedOrganization;
          final brand = scope != null && selected?.slug == scope
              ? selected!.brandColor
              : null;
          return MaterialApp(
            title:
                widget.bootstrap.authService.tenantScope
                    ?.replaceAll(RegExp(r'[-_]'), ' ')
                    .toUpperCase() ??
                widget.bootstrap.config.appTitle,
            debugShowCheckedModeBanner: false,
            theme: UserTheme.forTenant(brand, Brightness.light),
            darkTheme: UserTheme.forTenant(brand, Brightness.dark),
            themeMode: controller.themeMode,
            initialRoute: _initialRoute,
            onGenerateInitialRoutes: (name) => [
              router.onGenerateRoute(RouteSettings(name: name)),
            ],
            onGenerateRoute: router.onGenerateRoute,
            onUnknownRoute: router.onUnknownRoute,
          );
        },
      ),
    );
  }
}
