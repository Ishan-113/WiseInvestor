import 'dart:ui';
import 'package:material_ui/material_ui.dart';
import '../services/api_client.dart';
import '../theme/glass_theme.dart';
import 'brokers_view.dart';
import 'dashboard_view.dart';
import 'organizations_view.dart';
import 'users_and_modules_view.dart';

class AdminShell extends StatefulWidget {
  final AdminApiClient api;

  const AdminShell({super.key, required this.api});

  @override
  State<AdminShell> createState() => _AdminShellState();
}

class _AdminShellState extends State<AdminShell> {
  String _section = 'dashboard';
  int? _selectedOrgId;
  String _navFilter = '';
  bool _sidebarCollapsed = false;
  bool _loading = true;

  List<Map<String, dynamic>> _organizations = const [];
  List<Map<String, dynamic>> _brokers = const [];
  List<Map<String, dynamic>> _users = const [];
  List<Map<String, dynamic>> _recommendations = const [];
  List<Map<String, dynamic>> _recentLogs = const [];

  static const _navItems = [
    ('dashboard', 'Dashboard', Icons.dashboard_rounded),
    ('organizations', 'Organizations', Icons.apartment_rounded),
    ('brokers', 'Brokers', Icons.account_balance_rounded),
    ('users', 'Users & Profiles', Icons.people_alt_rounded),
    ('instruments', 'Instruments', Icons.candlestick_chart_rounded),
    ('subscriptions', 'Subscriptions & Plans', Icons.workspace_premium_rounded),
    ('recommendations', 'Recommendations', Icons.auto_graph_rounded),
    ('research', 'Research Articles', Icons.article_rounded),
    ('audit', 'Audit Logs', Icons.fact_check_rounded),
    ('settings', 'System Settings', Icons.tune_rounded),
  ];

  @override
  void initState() {
    super.initState();
    _loadOverview();
  }

  Future<void> _loadOverview() async {
    setState(() => _loading = true);
    try {
      final results = await Future.wait([
        widget.api.fetchOrganizations().catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchBrokers().catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchUsers().catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchRecommendations().catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchAuditLogs().catchError((_) => <Map<String, dynamic>>[]),
      ]);
      if (!mounted) return;
      setState(() {
        _organizations = results[0];
        _brokers = results[1];
        _users = results[2];
        _recommendations = results[3];
        _recentLogs = results[4];
      });
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _navigate(String section, {int? orgId}) {
    setState(() {
      _section = section;
      _selectedOrgId = orgId;
    });
  }

  Widget _buildBody() {
    switch (_section) {
      case 'organizations':
        return OrganizationsView(
          api: widget.api,
          organizations: _organizations,
          selectedOrgId: _selectedOrgId,
          onSelectOrg: (id) => setState(() => _selectedOrgId = id),
          onReloadOrgs: _loadOverview,
        );
      case 'brokers':
        return BrokersView(
          api: widget.api,
          organizations: _organizations,
          onOpenOrganization: (id) => _navigate('organizations', orgId: id),
        );
      case 'users':
        return UsersView(api: widget.api, organizations: _organizations);
      case 'instruments':
        return GenericModuleView(
          title: 'Exchanges & Instruments',
          subtitle: 'Tradable instruments and symbols scoped per organization',
          organizations: _organizations,
          loader: (orgId) => widget.api.fetchInstruments(organizationId: orgId),
          columns: const ['ID', 'SYMBOL', 'NAME', 'SEGMENT', 'TYPE'],
          keys: const ['id', 'trading_symbol', 'name', 'segment', 'instrument_type'],
        );
      case 'subscriptions':
        return GenericModuleView(
          title: 'Subscriptions & Plans',
          subtitle: 'Advisory plans configured per organization',
          organizations: _organizations,
          loader: (orgId) =>
              widget.api.fetchSubscriptionPlans(organizationId: orgId),
          columns: const ['ID', 'NAME', 'PRICE', 'DURATION DAYS', 'ACTIVE'],
          keys: const ['id', 'name', 'price', 'duration_days', 'is_active'],
        );
      case 'recommendations':
        return GenericModuleView(
          title: 'Recommendations',
          subtitle: 'Advisory signals and lifecycle statuses',
          organizations: _organizations,
          loader: (orgId) =>
              widget.api.fetchRecommendations(organizationId: orgId),
          columns: const ['ID', 'TITLE', 'DIRECTION', 'STATUS', 'CREATED AT'],
          keys: const ['id', 'title', 'direction', 'status', 'created_at'],
        );
      case 'research':
        return GenericModuleView(
          title: 'Research Articles',
          subtitle: 'Published market research scoped by organization',
          organizations: _organizations,
          loader: (orgId) =>
              widget.api.fetchResearchArticles(organizationId: orgId),
          columns: const ['ID', 'TITLE', 'CATEGORY', 'PUBLISHED AT'],
          keys: const ['id', 'title', 'category', 'published_at'],
        );
      case 'audit':
        return GenericModuleView(
          title: 'Audit Logs',
          subtitle: 'Admin and tenant action audit trail',
          organizations: _organizations,
          loader: (orgId) => widget.api.fetchAuditLogs(organizationId: orgId),
          columns: const ['ID', 'ORG', 'ACTOR', 'ACTION', 'ENTITY', 'CREATED AT'],
          keys: const [
            'id',
            'organization_code',
            'actor_email',
            'action',
            'entity_type',
            'created_at',
          ],
        );
      case 'settings':
        return SystemSettingsView(
          api: widget.api,
          organizations: _organizations,
        );
      case 'dashboard':
      default:
        return DashboardView(
          api: widget.api,
          organizations: _organizations,
          brokers: _brokers,
          users: _users,
          recommendations: _recommendations,
          loading: _loading,
          onRefresh: _loadOverview,
          onOpenOrganization: (id) => _navigate('organizations', orgId: id),
          onNavigateSection: (s) => _navigate(s),
        );
    }
  }

  Widget _buildSidebar({required bool isDrawer}) {
    final visibleItems = _navItems.where((item) {
      if (_navFilter.trim().isEmpty) return true;
      return item.$2.toLowerCase().contains(_navFilter.trim().toLowerCase());
    }).toList();

    return ClipRect(
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 20, sigmaY: 20),
        child: Container(
          width: 264,
          color: GlassColors.sidebarBg,
          child: SafeArea(
            child: Column(
              children: [
                Container(
                  padding: const EdgeInsets.fromLTRB(18, 18, 18, 14),
                  decoration: const BoxDecoration(
                    border: Border(
                      bottom: BorderSide(color: Color(0x18FFFFFF)),
                    ),
                  ),
                  child: Row(
                    children: [
                      Container(
                        width: 34,
                        height: 34,
                        decoration: BoxDecoration(
                          color: const Color(0x473B82F6),
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(color: const Color(0x5593C5FD)),
                        ),
                        child: const Icon(
                          Icons.shield_outlined,
                          color: Color(0xFF93C5FD),
                          size: 18,
                        ),
                      ),
                      const SizedBox(width: 10),
                      const Expanded(
                        child: Text(
                          'Django Admin',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 15.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
                  child: TextField(
                    onChanged: (v) => setState(() => _navFilter = v),
                    style: const TextStyle(color: Colors.white, fontSize: 12.5),
                    decoration: InputDecoration(
                      hintText: 'Filter navigation...',
                      hintStyle: const TextStyle(
                        color: GlassColors.sidebarMuted,
                        fontSize: 12.5,
                      ),
                      prefixIcon: const Icon(
                        Icons.search,
                        size: 16,
                        color: GlassColors.sidebarMuted,
                      ),
                      filled: true,
                      fillColor: const Color(0x14FFFFFF),
                      isDense: true,
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: Color(0x24FFFFFF)),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: Color(0x24FFFFFF)),
                      ),
                    ),
                  ),
                ),
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 6,
                    ),
                    children: visibleItems.map((item) {
                      final active = _section == item.$1;
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 4),
                        child: Material(
                          color: active
                              ? GlassColors.sidebarActive
                              : Colors.transparent,
                          borderRadius: BorderRadius.circular(10),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(10),
                            onTap: () {
                              _navigate(item.$1);
                              if (isDrawer) Navigator.pop(context);
                            },
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 10,
                              ),
                              decoration: active
                                  ? BoxDecoration(
                                      borderRadius: BorderRadius.circular(10),
                                      border: Border.all(
                                        color: const Color(0x4060A5FA),
                                      ),
                                    )
                                  : null,
                              child: Row(
                                children: [
                                  Icon(
                                    item.$3,
                                    size: 18,
                                    color: active
                                        ? Colors.white
                                        : const Color(0xFF60A5FA),
                                  ),
                                  const SizedBox(width: 11),
                                  Expanded(
                                    child: Text(
                                      item.$2,
                                      overflow: TextOverflow.ellipsis,
                                      style: TextStyle(
                                        color: active
                                            ? Colors.white
                                            : GlassColors.sidebarText,
                                        fontSize: 13.5,
                                        fontWeight: active
                                            ? FontWeight.w600
                                            : FontWeight.w500,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      );
                    }).toList(),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final isWide = MediaQuery.of(context).size.width >= 992;

    return Scaffold(
      drawer: isWide ? null : Drawer(child: _buildSidebar(isDrawer: true)),
      body: AmbientGlassCanvas(
        child: Row(
          children: [
            if (isWide && !_sidebarCollapsed) _buildSidebar(isDrawer: false),
            Expanded(
              child: Column(
                children: [
                  ClipRect(
                    child: BackdropFilter(
                      filter: ImageFilter.blur(sigmaX: 16, sigmaY: 16),
                      child: Container(
                        height: 66,
                        padding: const EdgeInsets.symmetric(horizontal: 20),
                        decoration: BoxDecoration(
                          color: Colors.white.withValues(alpha: 0.72),
                          border: Border(
                            bottom: BorderSide(
                              color: Colors.white.withValues(alpha: 0.8),
                            ),
                          ),
                        ),
                        child: Row(
                          children: [
                            Builder(
                              builder: (ctx) => IconButton(
                                onPressed: () {
                                  if (isWide) {
                                    setState(
                                      () => _sidebarCollapsed =
                                          !_sidebarCollapsed,
                                    );
                                  } else {
                                    Scaffold.of(ctx).openDrawer();
                                  }
                                },
                                icon: const Icon(Icons.menu_rounded),
                              ),
                            ),
                            const SizedBox(width: 10),
                            if (isWide)
                              SizedBox(
                                width: 260,
                                child: TextField(
                                  onChanged: (v) => setState(() => _navFilter = v),
                                  decoration: const InputDecoration(
                                    hintText: 'Search navigation...',
                                    prefixIcon: Icon(Icons.search, size: 17),
                                    isDense: true,
                                    contentPadding: EdgeInsets.symmetric(
                                      horizontal: 12,
                                      vertical: 8,
                                    ),
                                  ),
                                ),
                              ),
                            const Spacer(),
                            GlassBadge(
                              label: widget.api.isPlatformSuperAdmin
                                  ? 'SuperAdmin'
                                  : 'Org Admin',
                              color: widget.api.isPlatformSuperAdmin
                                  ? GlassColors.purple
                                  : GlassColors.blue,
                            ),
                            const SizedBox(width: 8),
                            PopupMenuButton<String>(
                              tooltip: 'Recent Activity',
                              onSelected: (v) {
                                if (v == 'audit') _navigate('audit');
                              },
                              itemBuilder: (_) => [
                                const PopupMenuItem(
                                  enabled: false,
                                  child: Text(
                                    'Recent Audit Activity',
                                    style: TextStyle(fontWeight: FontWeight.w700),
                                  ),
                                ),
                                const PopupMenuDivider(),
                                if (_recentLogs.isEmpty)
                                  const PopupMenuItem(
                                    enabled: false,
                                    child: Text('No recent activity'),
                                  )
                                else
                                  ..._recentLogs.take(5).map(
                                        (l) => PopupMenuItem(
                                          value: 'audit',
                                          child: Text(
                                            '${l['action']} · ${l['entity_type'] ?? ''}',
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                        ),
                                      ),
                              ],
                              child: Container(
                                width: 38,
                                height: 38,
                                decoration: BoxDecoration(
                                  color: Colors.white.withValues(alpha: 0.78),
                                  borderRadius: BorderRadius.circular(11),
                                  border: Border.all(color: GlassColors.border),
                                ),
                                child: const Icon(
                                  Icons.notifications_none_rounded,
                                  size: 20,
                                  color: GlassColors.textPrimary,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            PopupMenuButton<String>(
                              onSelected: (value) {
                                if (value == 'logout') {
                                  widget.api.logout();
                                } else if (value == 'refresh') {
                                  _loadOverview();
                                }
                              },
                              itemBuilder: (_) => [
                                PopupMenuItem(
                                  enabled: false,
                                  child: Text(widget.api.userEmail),
                                ),
                                const PopupMenuDivider(),
                                const PopupMenuItem(
                                  value: 'refresh',
                                  child: Text('Refresh Data'),
                                ),
                                const PopupMenuItem(
                                  value: 'logout',
                                  child: Text('Sign Out'),
                                ),
                              ],
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                  vertical: 5,
                                ),
                                decoration: BoxDecoration(
                                  color: Colors.white.withValues(alpha: 0.78),
                                  borderRadius: BorderRadius.circular(999),
                                  border: Border.all(color: GlassColors.border),
                                ),
                                child: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    CircleAvatar(
                                      radius: 14,
                                      backgroundColor:
                                          GlassColors.blue.withValues(alpha: 0.14),
                                      child: Text(
                                        widget.api.userDisplayName.isEmpty
                                            ? 'A'
                                            : widget.api.userDisplayName[0]
                                                .toUpperCase(),
                                        style: const TextStyle(
                                          color: GlassColors.blue,
                                          fontWeight: FontWeight.w700,
                                          fontSize: 12.5,
                                        ),
                                      ),
                                    ),
                                    const SizedBox(width: 8),
                                    Text(
                                      widget.api.userDisplayName,
                                      style: const TextStyle(
                                        fontSize: 13,
                                        fontWeight: FontWeight.w600,
                                        color: GlassColors.textPrimary,
                                      ),
                                    ),
                                    const Icon(Icons.arrow_drop_down, size: 18),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                  Expanded(child: _buildBody()),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
