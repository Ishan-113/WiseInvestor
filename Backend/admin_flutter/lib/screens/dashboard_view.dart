import 'package:material_ui/material_ui.dart';
import '../services/api_client.dart';
import '../theme/glass_theme.dart';

class DashboardView extends StatelessWidget {
  final AdminApiClient api;
  final List<Map<String, dynamic>> organizations;
  final List<Map<String, dynamic>> brokers;
  final List<Map<String, dynamic>> users;
  final List<Map<String, dynamic>> recommendations;
  final bool loading;
  final VoidCallback onRefresh;
  final ValueChanged<int> onOpenOrganization;
  final ValueChanged<String> onNavigateSection;

  const DashboardView({
    super.key,
    required this.api,
    required this.organizations,
    required this.brokers,
    required this.users,
    required this.recommendations,
    required this.loading,
    required this.onRefresh,
    required this.onOpenOrganization,
    required this.onNavigateSection,
  });

  @override
  Widget build(BuildContext context) {
    final activeOrgs =
        organizations.where((o) => o['is_active'] == true).length;
    final activeUsers = users.where((u) => u['is_active'] == true).length;
    final activeBrokers = brokers.where((b) => b['is_active'] == true).length;
    final platformOrgs =
        organizations.where((o) => o['is_platform_org'] == true).length;
    final inactiveOrgs = organizations.length - activeOrgs;
    final superadminOrg = organizations
        .cast<Map<String, dynamic>?>()
        .firstWhere((o) => o?['is_platform_org'] == true, orElse: () => null);

    return RefreshIndicator(
      onRefresh: () async => onRefresh(),
      child: ListView(
        padding: const EdgeInsets.all(24),
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            runAlignment: WrapAlignment.center,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 12,
            runSpacing: 12,
            children: [
              const Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Dashboard',
                    style: TextStyle(
                      fontSize: 25,
                      fontWeight: FontWeight.w700,
                      color: GlassColors.textPrimary,
                      letterSpacing: -0.4,
                    ),
                  ),
                  SizedBox(height: 2),
                  Text(
                    'Platform overview, multi-tenant analytics, and organization operations',
                    style: TextStyle(
                      fontSize: 13,
                      color: GlassColors.textMuted,
                    ),
                  ),
                ],
              ),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  OutlinedButton.icon(
                    onPressed: loading ? null : onRefresh,
                    icon: const Icon(Icons.refresh, size: 17),
                    label: const Text('Refresh'),
                    style: OutlinedButton.styleFrom(
                      backgroundColor: Colors.white.withValues(alpha: 0.7),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(11),
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  FilledButton.icon(
                    onPressed: () => onNavigateSection('organizations'),
                    icon: const Icon(Icons.apartment_outlined, size: 17),
                    label: const Text('Manage Organizations'),
                    style: FilledButton.styleFrom(
                      backgroundColor: GlassColors.blue,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(11),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
          if (superadminOrg != null) ...[
            const SizedBox(height: 18),
            GlassCard(
              borderAccentLeft: GlassColors.purple,
              child: Wrap(
                alignment: WrapAlignment.spaceBetween,
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: 12,
                runSpacing: 12,
                children: [
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const GlassBadge(
                        label: 'SUPERADMIN ORGANIZATION',
                        color: GlassColors.purple,
                      ),
                      const SizedBox(height: 6),
                      Text(
                        '${superadminOrg['name']} (${superadminOrg['code']})',
                        style: const TextStyle(
                          fontSize: 16.5,
                          fontWeight: FontWeight.w700,
                          color: GlassColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        '${superadminOrg['description'] ?? ''} | Contact: ${superadminOrg['contact_email'] ?? '—'}',
                        style: const TextStyle(
                          fontSize: 12.5,
                          color: GlassColors.textMuted,
                        ),
                      ),
                    ],
                  ),
                  FilledButton.icon(
                    onPressed: () =>
                        onOpenOrganization(superadminOrg['id'] as int),
                    icon: const Icon(Icons.arrow_forward, size: 17),
                    label: const Text('Open SuperAdmin Org'),
                    style: FilledButton.styleFrom(
                      backgroundColor: GlassColors.blue,
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 20),
          LayoutBuilder(
            builder: (context, constraints) {
              final width = constraints.maxWidth;
              final cols = width >= 1100
                  ? 4
                  : width >= 680
                      ? 2
                      : 1;
              final cardWidth = (width - (cols - 1) * 16) / cols;
              return Wrap(
                spacing: 16,
                runSpacing: 16,
                children: [
                  SizedBox(
                    width: cardWidth,
                    child: StatKpiCard(
                      label: 'Organizations',
                      value: '${organizations.length}',
                      badgeText: '$activeOrgs active tenants',
                      icon: Icons.apartment_rounded,
                      accent: GlassColors.blue,
                      trend: [
                        2,
                        3,
                        3,
                        4,
                        organizations.length.toDouble().clamp(1, 50)
                      ],
                    ),
                  ),
                  SizedBox(
                    width: cardWidth,
                    child: StatKpiCard(
                      label: 'Brokers',
                      value: '${brokers.length}',
                      badgeText: '$activeBrokers active adapters',
                      icon: Icons.account_balance_rounded,
                      accent: GlassColors.green,
                      trend: [
                        5,
                        8,
                        10,
                        12,
                        brokers.length.toDouble().clamp(1, 100)
                      ],
                    ),
                  ),
                  SizedBox(
                    width: cardWidth,
                    child: StatKpiCard(
                      label: 'Platform Users',
                      value: '${users.length}',
                      badgeText: '$activeUsers active accounts',
                      icon: Icons.people_alt_rounded,
                      accent: GlassColors.purple,
                      trend: [
                        2,
                        3,
                        4,
                        5,
                        users.length.toDouble().clamp(1, 100)
                      ],
                    ),
                  ),
                  SizedBox(
                    width: cardWidth,
                    child: StatKpiCard(
                      label: 'Recommendations',
                      value: '${recommendations.length}',
                      badgeText: 'Tenant advisory signals',
                      icon: Icons.auto_graph_rounded,
                      accent: GlassColors.orange,
                      trend: [
                        1,
                        2,
                        2,
                        3,
                        recommendations.length.toDouble().clamp(1, 50)
                      ],
                    ),
                  ),
                ],
              );
            },
          ),
          const SizedBox(height: 18),
          LayoutBuilder(
            builder: (context, constraints) {
              final wide = constraints.maxWidth >= 920;
              final analyticsCard = GlassCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Platform Growth & Tenant Activity',
                              style: TextStyle(
                                fontSize: 15.5,
                                fontWeight: FontWeight.w700,
                                color: GlassColors.textPrimary,
                              ),
                            ),
                            Text(
                              'Organizations & active accounts overview',
                              style: TextStyle(
                                fontSize: 12,
                                color: GlassColors.textMuted,
                              ),
                            ),
                          ],
                        ),
                        GlassBadge(label: 'Live API', color: GlassColors.blue),
                      ],
                    ),
                    const SizedBox(height: 16),
                    SizedBox(
                      height: 205,
                      child: AnalyticsLineChart(
                        primarySeries: [
                          2,
                          4,
                          5,
                          6,
                          users.length.toDouble().clamp(2, 100),
                          (users.length + brokers.length)
                              .toDouble()
                              .clamp(4, 120),
                        ],
                        secondarySeries: [
                          1,
                          2,
                          2,
                          3,
                          organizations.length.toDouble().clamp(1, 50),
                          (organizations.length + activeOrgs)
                              .toDouble()
                              .clamp(2, 80),
                        ],
                        labels: const ['M1', 'M2', 'M3', 'M4', 'M5', 'Now'],
                      ),
                    ),
                  ],
                ),
              );

              final distributionCard = GlassCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Organization Distribution',
                      style: TextStyle(
                        fontSize: 15.5,
                        fontWeight: FontWeight.w700,
                        color: GlassColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    const Text(
                      'Active vs Platform vs Inactive',
                      style: TextStyle(
                        fontSize: 12,
                        color: GlassColors.textMuted,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Center(
                      child: DistributionDonutChart(
                        centerValue: '${organizations.length}',
                        centerLabel: 'Orgs',
                        slices: [
                          DistributionSlice(
                            'Tenant Active',
                            (activeOrgs - platformOrgs)
                                .clamp(0, 999)
                                .toDouble(),
                            GlassColors.blue,
                          ),
                          DistributionSlice(
                            'Platform Org',
                            platformOrgs.toDouble(),
                            GlassColors.purple,
                          ),
                          DistributionSlice(
                            'Inactive',
                            inactiveOrgs.toDouble(),
                            GlassColors.orange,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              );

              if (wide) {
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(flex: 7, child: analyticsCard),
                    const SizedBox(width: 16),
                    Expanded(flex: 4, child: distributionCard),
                  ],
                );
              }
              return Column(
                children: [
                  analyticsCard,
                  const SizedBox(height: 16),
                  distributionCard,
                ],
              );
            },
          ),
          const SizedBox(height: 18),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    const Text(
                      'Quick Actions',
                      style: TextStyle(
                        fontSize: 15.5,
                        fontWeight: FontWeight.w700,
                        color: GlassColors.textPrimary,
                      ),
                    ),
                    Text(
                      'Connected to ${api.baseUrl}',
                      style: const TextStyle(
                        fontSize: 11.5,
                        color: GlassColors.textMuted,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 12,
                  runSpacing: 12,
                  children: [
                    _QuickActionChip(
                      icon: Icons.apartment_outlined,
                      title: 'Organizations',
                      subtitle: 'Add & inspect orgs',
                      color: GlassColors.blue,
                      onTap: () => onNavigateSection('organizations'),
                    ),
                    _QuickActionChip(
                      icon: Icons.account_balance_outlined,
                      title: 'Brokers',
                      subtitle: 'Filter by Org & Admin',
                      color: GlassColors.green,
                      onTap: () => onNavigateSection('brokers'),
                    ),
                    _QuickActionChip(
                      icon: Icons.people_outline,
                      title: 'Users',
                      subtitle: 'Roles & account status',
                      color: GlassColors.purple,
                      onTap: () => onNavigateSection('users'),
                    ),
                    _QuickActionChip(
                      icon: Icons.fact_check_outlined,
                      title: 'Audit Logs',
                      subtitle: 'Admin activity trail',
                      color: GlassColors.orange,
                      onTap: () => onNavigateSection('audit'),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Recent Organizations',
                  style: TextStyle(
                    fontSize: 15.5,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 12),
                if (organizations.isEmpty)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 16),
                    child: Text(
                      'No organizations loaded yet.',
                      style: TextStyle(color: GlassColors.textMuted),
                    ),
                  )
                else
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: DataTable(
                      columns: const [
                        DataColumn(label: Text('NAME')),
                        DataColumn(label: Text('CODE')),
                        DataColumn(label: Text('MEMBERS')),
                        DataColumn(label: Text('STATUS')),
                        DataColumn(label: Text('OPEN')),
                      ],
                      rows: organizations.take(8).map((org) {
                        final id = org['id'] as int;
                        final isActive = org['is_active'] == true;
                        final isPlatform = org['is_platform_org'] == true;
                        return DataRow(
                          cells: [
                            DataCell(
                              Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Text(
                                    (org['name'] ?? '').toString(),
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                  if (isPlatform) ...[
                                    const SizedBox(width: 8),
                                    const GlassBadge(
                                      label: 'SUPERADMIN',
                                      color: GlassColors.purple,
                                    ),
                                  ],
                                ],
                              ),
                            ),
                            DataCell(Text((org['code'] ?? '').toString())),
                            DataCell(Text('${org['member_count'] ?? 0}')),
                            DataCell(
                              GlassBadge(
                                label: isActive ? 'Active' : 'Inactive',
                                color: isActive
                                    ? GlassColors.green
                                    : GlassColors.red,
                              ),
                            ),
                            DataCell(
                              TextButton(
                                onPressed: () => onOpenOrganization(id),
                                child: const Text('Inspect →'),
                              ),
                            ),
                          ],
                        );
                      }).toList(),
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _QuickActionChip extends StatelessWidget {
  final IconData icon;
  final String title;
  final String subtitle;
  final Color color;
  final VoidCallback onTap;

  const _QuickActionChip({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.color,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Container(
        width: 215,
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.72),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Colors.white.withValues(alpha: 0.88)),
        ),
        child: Row(
          children: [
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                color: color.withValues(alpha: 0.14),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(icon, color: color, size: 20),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: const TextStyle(
                      fontSize: 13.5,
                      fontWeight: FontWeight.w700,
                      color: GlassColors.textPrimary,
                    ),
                  ),
                  Text(
                    subtitle,
                    style: const TextStyle(
                      fontSize: 11.5,
                      color: GlassColors.textMuted,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
