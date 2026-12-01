import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import '../services/api_client.dart';
import '../theme/glass_theme.dart';

class UsersView extends StatefulWidget {
  final AdminApiClient api;
  final List<Map<String, dynamic>> organizations;

  const UsersView({
    super.key,
    required this.api,
    required this.organizations,
  });

  @override
  State<UsersView> createState() => _UsersViewState();
}

class _UsersViewState extends State<UsersView> {
  int? _orgFilter;
  String _roleFilter = '';
  String _search = '';
  int _page = 1;
  int _totalPages = 1;
  int _totalCount = 0;
  bool _loading = false;
  List<Map<String, dynamic>> _users = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadUsers();
  }

  Future<void> _loadUsers({int? targetPage}) async {
    final nextPage = targetPage ?? _page;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final result = await widget.api.fetchUsersPaginated(
        organizationId: _orgFilter,
        search: _search,
        role: _roleFilter,
        page: nextPage,
      );
      if (mounted) {
        setState(() {
          _users = result.items;
          _page = result.currentPage;
          _totalPages = result.totalPages;
          _totalCount = result.count;
        });
      }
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
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          runSpacing: 12,
          children: [
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Users & Accounts ($_totalCount)',
                  style: const TextStyle(
                    fontSize: 24,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                const Text(
                  'Manage platform users, organization roles, and active status',
                  style: TextStyle(fontSize: 13, color: GlassColors.textMuted),
                ),
              ],
            ),
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                SizedBox(
                  width: 210,
                  child: DropdownButtonFormField<int?>(
                    initialValue: _orgFilter,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      isDense: true,
                      labelText: 'Organization',
                    ),
                    items: [
                      const DropdownMenuItem<int?>(
                        value: null,
                        child: Text('All Organizations'),
                      ),
                      ...widget.organizations.map(
                        (o) => DropdownMenuItem<int?>(
                          value: o['id'] as int,
                          child: Text(
                            '${o['code']} — ${o['name']}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ),
                    ],
                    onChanged: (v) {
                      setState(() {
                        _orgFilter = v;
                        _page = 1;
                      });
                      _loadUsers(targetPage: 1);
                    },
                  ),
                ),
                SizedBox(
                  width: 170,
                  child: DropdownButtonFormField<String>(
                    key: const Key('usersRoleFilter'),
                    initialValue: _roleFilter,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      isDense: true,
                      labelText: 'Org Role',
                    ),
                    items: const [
                      DropdownMenuItem(value: '', child: Text('All Roles')),
                      DropdownMenuItem(value: 'ADMIN', child: Text('ADMIN')),
                      DropdownMenuItem(
                        value: 'RESEARCH_ANALYST',
                        child: Text('RESEARCH_ANALYST'),
                      ),
                      DropdownMenuItem(value: 'SUPPORT', child: Text('SUPPORT')),
                      DropdownMenuItem(value: 'USER', child: Text('USER')),
                    ],
                    onChanged: (v) {
                      setState(() {
                        _roleFilter = v ?? '';
                        _page = 1;
                      });
                      _loadUsers(targetPage: 1);
                    },
                  ),
                ),
                SizedBox(
                  width: 200,
                  child: TextField(
                    onChanged: (v) => _search = v,
                    onSubmitted: (_) => _loadUsers(targetPage: 1),
                    decoration: InputDecoration(
                      hintText: 'Search email...',
                      isDense: true,
                      suffixIcon: IconButton(
                        onPressed: () => _loadUsers(targetPage: 1),
                        icon: const Icon(Icons.search, size: 18),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ],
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
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: DataTable(
                    columns: const [
                      DataColumn(label: Text('ID')),
                      DataColumn(label: Text('EMAIL')),
                      DataColumn(label: Text('NAME')),
                      DataColumn(label: Text('ROLES')),
                      DataColumn(label: Text('ORGANIZATIONS')),
                      DataColumn(label: Text('VERIFIED')),
                      DataColumn(label: Text('STATUS')),
                      DataColumn(label: Text('ACTION')),
                    ],
                    rows: _users.map((u) {
                      final id = u['id'] as int;
                      final active = u['is_active'] == true;
                      final verified = u['is_verified'] == true;
                      final roles =
                          (u['roles'] as List?)?.join(', ') ?? 'USER';
                      final orgs = ((u['organizations'] as List?) ?? [])
                          .map((o) =>
                              '${o['organization_code']}(${o['role_name']})')
                          .join(', ');
                      return DataRow(
                        cells: [
                          DataCell(Text('#$id')),
                          DataCell(
                            Text(
                              (u['email'] ?? '').toString(),
                              style:
                                  const TextStyle(fontWeight: FontWeight.w600),
                            ),
                          ),
                          DataCell(Text((u['full_name'] ?? '').toString())),
                          DataCell(Text(roles.isEmpty ? 'USER' : roles)),
                          DataCell(Text(orgs.isEmpty ? '—' : orgs)),
                          DataCell(
                            GlassBadge(
                              label: verified ? 'Verified' : 'Pending',
                              color: verified
                                  ? GlassColors.blue
                                  : GlassColors.orange,
                            ),
                          ),
                          DataCell(
                            GlassBadge(
                              label: active ? 'Active' : 'Disabled',
                              color:
                                  active ? GlassColors.green : GlassColors.red,
                            ),
                          ),
                          DataCell(
                            TextButton(
                              onPressed: () async {
                                await widget.api.toggleUserActive(
                                  id,
                                  organizationId: _orgFilter,
                                  isActive: !active,
                                );
                                await _loadUsers();
                              },
                              child: Text(active ? 'Disable' : 'Enable'),
                            ),
                          ),
                        ],
                      );
                    }).toList(),
                  ),
                ),
                if (_totalPages > 1) ...[
                  const SizedBox(height: 12),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      OutlinedButton(
                        onPressed:
                            _page > 1 ? () => _loadUsers(targetPage: _page - 1) : null,
                        child: const Text('Previous'),
                      ),
                      const SizedBox(width: 12),
                      Text(
                        'Page $_page of $_totalPages',
                        style: const TextStyle(
                          fontSize: 12.5,
                          color: GlassColors.textMuted,
                        ),
                      ),
                      const SizedBox(width: 12),
                      OutlinedButton(
                        onPressed: _page < _totalPages
                            ? () => _loadUsers(targetPage: _page + 1)
                            : null,
                        child: const Text('Next'),
                      ),
                    ],
                  ),
                ],
              ],
            ),
          ),
      ],
    );
  }
}

class SystemSettingsView extends StatefulWidget {
  final AdminApiClient api;
  final List<Map<String, dynamic>> organizations;

  const SystemSettingsView({
    super.key,
    required this.api,
    required this.organizations,
  });

  @override
  State<SystemSettingsView> createState() => _SystemSettingsViewState();
}

class _SystemSettingsViewState extends State<SystemSettingsView> {
  int? _orgFilter;
  bool _loading = false;
  bool _saving = false;
  List<Map<String, dynamic>> _settings = const [];
  List<Map<String, dynamic>> _disclosures = const [];
  String? _error;

  final _keyCtrl = TextEditingController();
  final _valCtrl = TextEditingController(text: '{"value": 10}');

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _keyCtrl.dispose();
    _valCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final results = await Future.wait([
        widget.api.fetchSettings(organizationId: _orgFilter),
        widget.api
            .fetchDisclosures(organizationId: _orgFilter)
            .catchError((_) => <Map<String, dynamic>>[]),
      ]);
      if (mounted) {
        setState(() {
          _settings = results[0];
          _disclosures = results[1];
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _saveSetting() async {
    final key = _keyCtrl.text.trim();
    if (key.isEmpty) return;
    dynamic parsed;
    try {
      parsed = jsonDecode(_valCtrl.text.trim().isEmpty ? '{}' : _valCtrl.text);
    } catch (_) {
      parsed = {'value': _valCtrl.text.trim()};
    }
    setState(() => _saving = true);
    try {
      await widget.api.upsertSetting(
        organizationId: _orgFilter,
        settingKey: key,
        settingValue: parsed,
      );
      _keyCtrl.clear();
      await _load();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text("Saved setting '$key'."),
            backgroundColor: GlassColors.green,
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(e.toString()), backgroundColor: GlassColors.red),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          runSpacing: 12,
          children: [
            const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Configuration & Settings',
                  style: TextStyle(
                    fontSize: 24,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                Text(
                  'System settings and risk disclosures scoped by organization',
                  style: TextStyle(fontSize: 13, color: GlassColors.textMuted),
                ),
              ],
            ),
            SizedBox(
              width: 240,
              child: DropdownButtonFormField<int?>(
                initialValue: _orgFilter,
                isExpanded: true,
                decoration: const InputDecoration(
                  isDense: true,
                  labelText: 'Organization Scope',
                ),
                items: [
                  const DropdownMenuItem<int?>(
                    value: null,
                    child: Text('All / Global'),
                  ),
                  ...widget.organizations.map(
                    (o) => DropdownMenuItem<int?>(
                      value: o['id'] as int,
                      child: Text(
                        '${o['code']} — ${o['name']}',
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ),
                ],
                onChanged: (v) {
                  setState(() => _orgFilter = v);
                  _load();
                },
              ),
            ),
          ],
        ),
        const SizedBox(height: 16),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Upsert System Setting',
                style: TextStyle(
                  fontSize: 15.5,
                  fontWeight: FontWeight.w700,
                  color: GlassColors.textPrimary,
                ),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                crossAxisAlignment: WrapCrossAlignment.end,
                children: [
                  SizedBox(
                    width: 240,
                    child: TextField(
                      controller: _keyCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Setting Key',
                        hintText: 'max_recommendation_legs',
                        isDense: true,
                      ),
                    ),
                  ),
                  SizedBox(
                    width: 280,
                    child: TextField(
                      controller: _valCtrl,
                      decoration: const InputDecoration(
                        labelText: 'JSON Value',
                        isDense: true,
                      ),
                    ),
                  ),
                  FilledButton(
                    onPressed: _saving ? null : _saveSetting,
                    style: FilledButton.styleFrom(
                      backgroundColor: GlassColors.blue,
                    ),
                    child: Text(_saving ? 'Saving...' : 'Save Setting'),
                  ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        if (_loading)
          const GlassCard(
            child: Center(
              child: Padding(
                padding: EdgeInsets.all(24),
                child: CircularProgressIndicator(),
              ),
            ),
          )
        else if (_error != null)
          GlassCard(
            borderAccentLeft: GlassColors.red,
            child: Text(_error!, style: const TextStyle(color: GlassColors.red)),
          )
        else ...[
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Settings (${_settings.length})',
                  style: const TextStyle(
                    fontSize: 15.5,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 10),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: DataTable(
                    columns: const [
                      DataColumn(label: Text('ID')),
                      DataColumn(label: Text('ORG')),
                      DataColumn(label: Text('KEY')),
                      DataColumn(label: Text('VALUE')),
                      DataColumn(label: Text('UPDATED AT')),
                    ],
                    rows: _settings
                        .map(
                          (s) => DataRow(
                            cells: [
                              DataCell(Text('#${s['id']}')),
                              DataCell(Text(
                                  (s['organization_code'] ?? 'GLOBAL').toString())),
                              DataCell(Text((s['setting_key'] ?? '').toString())),
                              DataCell(
                                  Text((s['setting_value'] ?? '').toString())),
                              DataCell(Text((s['updated_at'] ?? '').toString())),
                            ],
                          ),
                        )
                        .toList(),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Risk Disclosures (${_disclosures.length})',
                  style: const TextStyle(
                    fontSize: 15.5,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 10),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: DataTable(
                    columns: const [
                      DataColumn(label: Text('VERSION')),
                      DataColumn(label: Text('TITLE')),
                      DataColumn(label: Text('EFFECTIVE FROM')),
                      DataColumn(label: Text('ACTIVE')),
                    ],
                    rows: _disclosures
                        .map(
                          (d) => DataRow(
                            cells: [
                              DataCell(Text((d['version'] ?? '').toString())),
                              DataCell(Text((d['title'] ?? '').toString())),
                              DataCell(
                                  Text((d['effective_from'] ?? '').toString())),
                              DataCell(
                                GlassBadge(
                                  label: d['is_active'] == true
                                      ? 'Active'
                                      : 'Inactive',
                                  color: d['is_active'] == true
                                      ? GlassColors.green
                                      : GlassColors.red,
                                ),
                              ),
                            ],
                          ),
                        )
                        .toList(),
                  ),
                ),
              ],
            ),
          ),
        ],
      ],
    );
  }
}

class GenericModuleView extends StatefulWidget {
  final String title;
  final String subtitle;
  final Future<List<Map<String, dynamic>>> Function(int? orgId) loader;
  final List<Map<String, dynamic>> organizations;
  final List<String> columns;
  final List<String> keys;

  const GenericModuleView({
    super.key,
    required this.title,
    required this.subtitle,
    required this.loader,
    required this.organizations,
    required this.columns,
    required this.keys,
  });

  @override
  State<GenericModuleView> createState() => _GenericModuleViewState();
}

class _GenericModuleViewState extends State<GenericModuleView> {
  int? _orgFilter;
  bool _loading = false;
  List<Map<String, dynamic>> _rows = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant GenericModuleView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.title != widget.title) {
      _load();
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final data = await widget.loader(_orgFilter);
      if (mounted) setState(() => _rows = data);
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
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          runSpacing: 12,
          children: [
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  widget.title,
                  style: const TextStyle(
                    fontSize: 24,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                Text(
                  widget.subtitle,
                  style: const TextStyle(
                    fontSize: 13,
                    color: GlassColors.textMuted,
                  ),
                ),
              ],
            ),
            SizedBox(
              width: 240,
              child: DropdownButtonFormField<int?>(
                initialValue: _orgFilter,
                isExpanded: true,
                decoration: const InputDecoration(
                  isDense: true,
                  labelText: 'Filter by Organization',
                ),
                items: [
                  const DropdownMenuItem<int?>(
                    value: null,
                    child: Text('All Accessible Orgs'),
                  ),
                  ...widget.organizations.map(
                    (o) => DropdownMenuItem<int?>(
                      value: o['id'] as int,
                      child: Text(
                        '${o['code']} — ${o['name']}',
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                  ),
                ],
                onChanged: (v) {
                  setState(() => _orgFilter = v);
                  _load();
                },
              ),
            ),
          ],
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
        else if (_rows.isEmpty)
          const GlassCard(
            child: Padding(
              padding: EdgeInsets.all(20),
              child: Text(
                'No records returned for the current scope.',
                style: TextStyle(color: GlassColors.textMuted),
              ),
            ),
          )
        else
          GlassCard(
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: DataTable(
                columns: widget.columns
                    .map((c) => DataColumn(label: Text(c)))
                    .toList(),
                rows: _rows.map((row) {
                  return DataRow(
                    cells: widget.keys
                        .map(
                          (k) => DataCell(
                            ConstrainedBox(
                              constraints: const BoxConstraints(maxWidth: 260),
                              child: Text(
                                (row[k] ?? '—').toString(),
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                          ),
                        )
                        .toList(),
                  );
                }).toList(),
              ),
            ),
          ),
      ],
    );
  }
}
