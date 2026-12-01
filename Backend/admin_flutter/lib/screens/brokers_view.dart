import 'package:material_ui/material_ui.dart';
import '../services/api_client.dart';
import '../theme/glass_theme.dart';

class BrokersView extends StatefulWidget {
  final AdminApiClient api;
  final List<Map<String, dynamic>> organizations;
  final ValueChanged<int> onOpenOrganization;

  const BrokersView({
    super.key,
    required this.api,
    required this.organizations,
    required this.onOpenOrganization,
  });

  @override
  State<BrokersView> createState() => _BrokersViewState();
}

class _BrokersViewState extends State<BrokersView> {
  int? _selectedOrgId;
  int? _selectedAdminUserId;
  bool _loading = false;
  List<Map<String, dynamic>> _brokers = const [];
  List<Map<String, dynamic>> _orgAdmins = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final futures = <Future<dynamic>>[
        widget.api.fetchBrokers(organizationId: _selectedOrgId),
      ];
      if (_selectedOrgId != null) {
        futures.add(widget.api.fetchOrganizationMembers(_selectedOrgId!));
      }
      final results = await Future.wait(futures);
      final loadedBrokers = results[0] as List<Map<String, dynamic>>;
      List<Map<String, dynamic>> admins = const [];
      if (_selectedOrgId != null && results.length > 1) {
        final members = results[1] as List<Map<String, dynamic>>;
        admins = members
            .where((m) =>
                m['is_active'] == true &&
                (m['role_name'] ?? '').toString() == 'ADMIN')
            .toList();
      }
      if (!mounted) return;
      setState(() {
        _brokers = loadedBrokers;
        _orgAdmins = admins;
        if (_selectedAdminUserId != null &&
            !admins.any((a) => a['user_id'] == _selectedAdminUserId)) {
          _selectedAdminUserId = null;
        }
      });
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        const Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Brokers',
              style: TextStyle(
                fontSize: 24,
                fontWeight: FontWeight.w700,
                color: GlassColors.textPrimary,
              ),
            ),
            SizedBox(height: 2),
            Text(
              'Select an Organization to load its Admins beside it and filter brokers',
              style: TextStyle(fontSize: 13, color: GlassColors.textMuted),
            ),
          ],
        ),
        const SizedBox(height: 16),
        GlassCard(
          padding: const EdgeInsets.all(16),
          child: Wrap(
            spacing: 16,
            runSpacing: 12,
            crossAxisAlignment: WrapCrossAlignment.end,
            children: [
              SizedBox(
                width: 280,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Organization',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: GlassColors.textMuted,
                      ),
                    ),
                    const SizedBox(height: 6),
                    DropdownButtonFormField<int?>(
                      key: const Key('brokerOrgDropdown'),
                      initialValue: _selectedOrgId,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        isDense: true,
                        prefixIcon: Icon(Icons.apartment_outlined, size: 18),
                      ),
                      items: [
                        const DropdownMenuItem<int?>(
                          value: null,
                          child: Text('All Organizations'),
                        ),
                        ...widget.organizations.map(
                          (org) => DropdownMenuItem<int?>(
                            value: org['id'] as int,
                            child: Text(
                              '${org['name']} (${org['code']})',
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                      onChanged: (val) {
                        setState(() {
                          _selectedOrgId = val;
                          _selectedAdminUserId = null;
                          _orgAdmins = const [];
                        });
                        _loadData();
                      },
                    ),
                  ],
                ),
              ),
              SizedBox(
                width: 300,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 6,
                      runSpacing: 4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        const Text(
                          'Organization Admin',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: GlassColors.textMuted,
                          ),
                        ),
                        if (_selectedOrgId != null)
                          GlassBadge(
                            label: '${_orgAdmins.length} admin(s)',
                            color: GlassColors.blue,
                          ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    DropdownButtonFormField<int?>(
                      key: const Key('brokerAdminDropdown'),
                      initialValue: _selectedAdminUserId,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        isDense: true,
                        prefixIcon: Icon(Icons.admin_panel_settings_outlined, size: 18),
                      ),
                      items: [
                        DropdownMenuItem<int?>(
                          value: null,
                          child: Text(
                            _selectedOrgId == null
                                ? 'Select an organization first'
                                : (_orgAdmins.isEmpty
                                    ? 'No admins assigned'
                                    : 'All Admins in Organization'),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        ..._orgAdmins.map(
                          (adm) => DropdownMenuItem<int?>(
                            value: adm['user_id'] as int,
                            child: Text(
                              (adm['user_email'] ?? '').toString(),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                      onChanged: _orgAdmins.isEmpty
                          ? null
                          : (val) => setState(() => _selectedAdminUserId = val),
                    ),
                  ],
                ),
              ),
              if (_selectedOrgId != null || _selectedAdminUserId != null)
                OutlinedButton.icon(
                  onPressed: () {
                    setState(() {
                      _selectedOrgId = null;
                      _selectedAdminUserId = null;
                      _orgAdmins = const [];
                    });
                    _loadData();
                  },
                  icon: const Icon(Icons.close, size: 16),
                  label: const Text('Clear'),
                ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        if (_loading)
          const GlassCard(
            child: Center(
              child: Padding(
                padding: EdgeInsets.all(28),
                child: CircularProgressIndicator(),
              ),
            ),
          )
        else if (_error != null)
          GlassCard(
            borderAccentLeft: GlassColors.red,
            child: Text(_error!, style: const TextStyle(color: GlassColors.red)),
          )
        else
          GlassCard(
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: DataTable(
                columns: const [
                  DataColumn(label: Text('ID')),
                  DataColumn(label: Text('ORGANIZATION')),
                  DataColumn(label: Text('CODE')),
                  DataColumn(label: Text('BROKER NAME')),
                  DataColumn(label: Text('ORDERS')),
                  DataColumn(label: Text('QUOTES')),
                  DataColumn(label: Text('WEBSOCKET')),
                  DataColumn(label: Text('STATUS')),
                  DataColumn(label: Text('ORG PORTAL')),
                ],
                rows: _brokers.map((b) {
                  final active = b['is_active'] == true;
                  final orgId = b['organization_id'] as int?;
                  final orgCode = (b['organization_code'] ?? '—').toString();
                  return DataRow(
                    cells: [
                      DataCell(Text('#${b['id']}')),
                      DataCell(GlassBadge(label: orgCode, color: GlassColors.blue)),
                      DataCell(Text((b['broker_code'] ?? '').toString())),
                      DataCell(
                        Text(
                          (b['broker_name'] ?? '').toString(),
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                      ),
                      DataCell(Text(b['supports_orders'] == true ? 'Yes' : 'No')),
                      DataCell(Text(b['supports_quotes'] == true ? 'Yes' : 'No')),
                      DataCell(Text(b['supports_websocket'] == true ? 'Yes' : 'No')),
                      DataCell(
                        GlassBadge(
                          label: active ? 'Active' : 'Inactive',
                          color: active ? GlassColors.green : GlassColors.red,
                        ),
                      ),
                      DataCell(
                        orgId == null
                            ? const Text('—')
                            : TextButton(
                                onPressed: () => widget.onOpenOrganization(orgId),
                                child: const Text('Open Org →'),
                              ),
                      ),
                    ],
                  );
                }).toList(),
              ),
            ),
          ),
      ],
    );
  }
}
