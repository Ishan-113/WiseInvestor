import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../themes/app_colors.dart';
import '../../themes/app_spacing.dart';
import '../../utilities/app_logger.dart';
import '../responsive/app_breakpoints.dart';
import 'app_bottom_nav.dart';
import 'app_nav_glass.dart';
import 'app_nav_item.dart';
import 'app_navigation_rail.dart';
import 'app_sidebar_nav.dart';

/// Reusable adaptive navigation shell that automatically switches between
/// bottom navigation (mobile), navigation rail (tablet), and sidebar (desktop).
///
/// Supports an optional top market ticker header strip ([topTickerHeader])
/// displayed directly below the top application bar or top of the body layout.
class AppResponsiveNav extends StatefulWidget {
  const AppResponsiveNav({
    super.key,
    required this.items,
    required this.selectedId,
    required this.onItemSelected,
    required this.body,
    this.header,
    this.footer,
    this.floatingActionButton,
    this.appBar,
    this.topTickerHeader,
    this.mobilePrimaryIds,
    this.defaultDesktopSidebarCollapsed = false,
  });

  /// List of navigation items.
  final List<AppNavItem> items;

  /// Currently selected navigation ID.
  final String selectedId;

  /// Selection callback.
  final ValueChanged<String> onItemSelected;

  /// Main content body.
  final Widget body;

  /// Optional header widget.
  final Widget? header;

  /// Optional footer widget.
  final Widget? footer;

  /// Optional floating action button.
  final Widget? floatingActionButton;

  /// Optional app bar.
  final PreferredSizeWidget? appBar;

  /// Optional top ticker header strip (e.g. [AppMarketTickerHeader]).
  final Widget? topTickerHeader;

  /// Optional ordered list of item IDs to prioritize in the mobile bottom bar
  /// when [items] has more than 5 destinations (max 4 shown alongside "More").
  final List<String>? mobilePrimaryIds;
  final bool defaultDesktopSidebarCollapsed;

  @override
  State<AppResponsiveNav> createState() => _AppResponsiveNavState();
}

class _AppResponsiveNavState extends State<AppResponsiveNav> {
  static const String _moreNavId = '__more__';
  static const String _desktopSidebarPreferenceKey =
      'wiseinvestor.navigation.desktop_sidebar_collapsed.v1';

  final GlobalKey<ScaffoldState> _scaffoldKey = GlobalKey<ScaffoldState>();
  late bool _isDesktopSidebarCollapsed;
  late bool _isDesktopSidebarCompact;

  List<AppNavItem> get items => widget.items;
  String get selectedId => widget.selectedId;
  ValueChanged<String> get onItemSelected => widget.onItemSelected;
  Widget get body => widget.body;
  Widget? get header => widget.header;
  Widget? get footer => widget.footer;
  Widget? get floatingActionButton => widget.floatingActionButton;
  PreferredSizeWidget? get appBar => widget.appBar;
  Widget? get topTickerHeader => widget.topTickerHeader;
  List<String>? get mobilePrimaryIds => widget.mobilePrimaryIds;

  @override
  void initState() {
    super.initState();
    _isDesktopSidebarCollapsed = widget.defaultDesktopSidebarCollapsed;
    _isDesktopSidebarCompact = _isDesktopSidebarCollapsed;
    _restoreSidebarPreference();
  }

  Future<void> _restoreSidebarPreference() async {
    try {
      final preferences = await SharedPreferences.getInstance();
      final collapsed =
          preferences.getBool(_desktopSidebarPreferenceKey) ??
          widget.defaultDesktopSidebarCollapsed;
      if (mounted && collapsed != _isDesktopSidebarCollapsed) {
        setState(() {
          _isDesktopSidebarCollapsed = collapsed;
          if (collapsed) _isDesktopSidebarCompact = true;
        });
      }
    } catch (error) {
      AppLogger.info('Failed to restore sidebar preference: $error');
    }
  }

  Future<void> _setDesktopSidebarCollapsed(bool collapsed) async {
    setState(() {
      _isDesktopSidebarCollapsed = collapsed;
      if (collapsed) _isDesktopSidebarCompact = true;
    });
    try {
      final preferences = await SharedPreferences.getInstance();
      await preferences.setBool(_desktopSidebarPreferenceKey, collapsed);
    } catch (error) {
      AppLogger.info('Failed to save sidebar preference: $error');
    }
  }

  void _onDesktopSidebarAnimationEnd() {
    if (!_isDesktopSidebarCollapsed && _isDesktopSidebarCompact) {
      setState(() => _isDesktopSidebarCompact = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final screenType = AppBreakpoints.getScreenType(constraints.maxWidth);
        final shellAppBar = _appBarFor(screenType);

        final contentWithTicker = topTickerHeader != null
            ? Column(
                children: [
                  topTickerHeader!,
                  Expanded(child: body),
                ],
              )
            : body;

        if (screenType == AppScreenType.mobile) {
          final needsMoreMenu = items.length > 5;
          final List<AppNavItem> primaryItems;
          final List<AppNavItem> overflowItems;

          if (!needsMoreMenu) {
            primaryItems = items;
            overflowItems = const <AppNavItem>[];
          } else {
            final preferred = <AppNavItem>[];
            if (mobilePrimaryIds != null && mobilePrimaryIds!.isNotEmpty) {
              for (final id in mobilePrimaryIds!) {
                for (final item in items) {
                  if (item.id == id &&
                      !preferred.any((e) => e.id == item.id) &&
                      preferred.length < 4) {
                    preferred.add(item);
                  }
                }
              }
            }
            for (final item in items) {
              if (preferred.length >= 4) break;
              if (!preferred.any((e) => e.id == item.id)) {
                preferred.add(item);
              }
            }
            primaryItems = preferred;
            final primarySet = preferred.map((e) => e.id).toSet();
            overflowItems = items
                .where((item) => !primarySet.contains(item.id))
                .toList(growable: false);
          }

          final isOverflowSelected = overflowItems.any(
            (item) => item.id == selectedId,
          );

          final bottomItems = needsMoreMenu
              ? <AppNavItem>[
                  ...primaryItems,
                  const AppNavItem(
                    id: _moreNavId,
                    label: 'More',
                    icon: Icons.more_horiz_rounded,
                    activeIcon: Icons.apps_rounded,
                  ),
                ]
              : primaryItems;

          return Scaffold(
            key: _scaffoldKey,
            appBar: shellAppBar,
            drawer: Drawer(
              width: 280,
              backgroundColor: Colors.transparent,
              surfaceTintColor: Colors.transparent,
              child: SafeArea(
                child: AppSidebarNav(
                  items: items,
                  selectedId: selectedId,
                  onItemSelected: (id) {
                    _scaffoldKey.currentState?.closeDrawer();
                    onItemSelected(id);
                  },
                  header: header,
                  footer: footer,
                  width: 280,
                ),
              ),
            ),
            body: contentWithTicker,
            bottomNavigationBar: AppBottomNav(
              items: bottomItems,
              selectedId: isOverflowSelected ? _moreNavId : selectedId,
              onItemSelected: (id) {
                if (id == _moreNavId) {
                  _showMoreSheet(context, overflowItems);
                } else {
                  onItemSelected(id);
                }
              },
            ),
            floatingActionButton: floatingActionButton,
          );
        } else if (screenType == AppScreenType.tablet) {
          return Scaffold(
            appBar: shellAppBar,
            body: Row(
              children: [
                AppNavigationRailNav(
                  items: items,
                  selectedId: selectedId,
                  onItemSelected: onItemSelected,
                  header: header,
                  footer: footer,
                ),
                Expanded(child: contentWithTicker),
              ],
            ),
            floatingActionButton: floatingActionButton,
          );
        } else {
          return Scaffold(
            appBar: shellAppBar,
            body: Row(
              children: [
                AnimatedContainer(
                  duration: const Duration(milliseconds: 220),
                  curve: Curves.easeInOut,
                  width: _isDesktopSidebarCollapsed ? 72 : 260,
                  onEnd: _onDesktopSidebarAnimationEnd,
                  child: AppSidebarNav(
                    items: items,
                    selectedId: selectedId,
                    onItemSelected: onItemSelected,
                    header: _desktopSidebarHeader(),
                    footer: footer,
                    width: _isDesktopSidebarCollapsed ? 72 : 260,
                    compact: _isDesktopSidebarCompact,
                  ),
                ),
                Expanded(child: contentWithTicker),
              ],
            ),
            floatingActionButton: floatingActionButton,
          );
        }
      },
    );
  }

  PreferredSizeWidget? _appBarFor(AppScreenType screenType) {
    final configuredAppBar = appBar;
    if (configuredAppBar is! AppBar) {
      return configuredAppBar;
    }

    final isMobile = screenType == AppScreenType.mobile;
    return AppBar(
      key: configuredAppBar.key,
      title: configuredAppBar.title,
      backgroundColor: Colors.transparent,
      flexibleSpace: const AppNavGlass(child: SizedBox.expand()),
      actions: configuredAppBar.actions,
      titleSpacing: isMobile ? 0 : null,
      leadingWidth: isMobile ? 56 : null,
      automaticallyImplyLeading: false,
      leading: isMobile
          ? IconButton(
              tooltip: 'Open navigation menu',
              icon: const Icon(Icons.menu_rounded),
              onPressed: () => _scaffoldKey.currentState?.openDrawer(),
            )
          : null,
    );
  }

  Widget _desktopSidebarHeader() {
    final toggle = IconButton(
      tooltip: _isDesktopSidebarCollapsed
          ? 'Expand navigation'
          : 'Collapse navigation',
      icon: Icon(
        _isDesktopSidebarCollapsed
            ? Icons.chevron_right_rounded
            : Icons.chevron_left_rounded,
      ),
      onPressed: () => _setDesktopSidebarCollapsed(!_isDesktopSidebarCollapsed),
    );

    if (_isDesktopSidebarCompact) return Center(child: toggle);
    return Row(
      mainAxisAlignment: MainAxisAlignment.end,
      children: [
        if (header != null) Expanded(child: header!),
        toggle,
      ],
    );
  }

  Future<void> _showMoreSheet(
    BuildContext context,
    List<AppNavItem> overflowItems,
  ) async {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    await showModalBottomSheet<void>(
      context: context,
      backgroundColor: palette.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (sheetContext) {
        return SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.s16,
              vertical: AppSpacing.s16,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'More Workspaces',
                        style: theme.textTheme.titleMedium?.copyWith(
                          color: palette.textPrimary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    IconButton(
                      icon: const Icon(Icons.close_rounded),
                      tooltip: 'Close menu',
                      onPressed: () => Navigator.of(sheetContext).pop(),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.s8),
                for (final item in overflowItems)
                  Padding(
                    padding: const EdgeInsets.only(bottom: AppSpacing.s8),
                    child: Material(
                      color: item.id == selectedId
                          ? palette.interactiveContainer
                          : palette.surfaceSubtle,
                      shape: RoundedRectangleBorder(
                        borderRadius: AppRadius.mediumAll,
                        side: BorderSide(
                          color: item.id == selectedId
                              ? palette.interactivePrimary
                              : palette.border,
                        ),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: InkWell(
                        onTap: item.enabled
                            ? () {
                                Navigator.of(sheetContext).pop();
                                onItemSelected(item.id);
                              }
                            : null,
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: AppSpacing.s16,
                            vertical: AppSpacing.s12,
                          ),
                          child: Row(
                            children: [
                              Icon(
                                item.id == selectedId
                                    ? (item.activeIcon ?? item.icon)
                                    : item.icon,
                                color: item.id == selectedId
                                    ? palette.onInteractiveContainer
                                    : palette.textPrimary,
                              ),
                              const SizedBox(width: AppSpacing.s12),
                              Expanded(
                                child: Text(
                                  item.label,
                                  style: theme.textTheme.bodyLarge?.copyWith(
                                    color: item.id == selectedId
                                        ? palette.onInteractiveContainer
                                        : palette.textPrimary,
                                    fontWeight: item.id == selectedId
                                        ? FontWeight.w600
                                        : FontWeight.w500,
                                  ),
                                ),
                              ),
                              if (item.id == selectedId)
                                Icon(
                                  Icons.check_circle_rounded,
                                  size: 18,
                                  color: palette.interactivePrimary,
                                ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}
