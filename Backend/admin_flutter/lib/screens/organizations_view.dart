import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import '../services/api_client.dart';
import '../theme/glass_theme.dart';

class OrganizationsView extends StatefulWidget {
  final AdminApiClient api;
  final List<Map<String, dynamic>> organizations;
  final int? selectedOrgId;
  final ValueChanged<int?> onSelectOrg;
  final Future<void> Function() onReloadOrgs;

  const OrganizationsView({
    super.key,
    required this.api,
    required this.organizations,
    required this.selectedOrgId,
    required this.onSelectOrg,
    required this.onReloadOrgs,
  });

  @override
  State<OrganizationsView> createState() => _OrganizationsViewState();
}

class _OrganizationsViewState extends State<OrganizationsView> {
  String _search = '';
  bool _loadingDetail = false;
  Map<String, dynamic>? _orgDetail;
  List<Map<String, dynamic>> _members = const [];
  List<Map<String, dynamic>> _orgBrokers = const [];
  List<Map<String, dynamic>> _orgExchanges = const [];
  List<Map<String, dynamic>> _orgInstruments = const [];
  List<Map<String, dynamic>> _orgPlans = const [];
  List<Map<String, dynamic>> _orgDisclosures = const [];
  List<Map<String, dynamic>> _orgSettings = const [];
  List<Map<String, dynamic>> _orgRecommendations = const [];
  List<Map<String, dynamic>> _orgResearch = const [];
  List<Map<String, dynamic>> _orgLogs = const [];
  String? _error;

  final _editNameCtrl = TextEditingController();
  final _editContactCtrl = TextEditingController();
  final _editDescCtrl = TextEditingController();
  bool _editIsActive = true;
  bool _savingOrg = false;

  final _settingKeyCtrl = TextEditingController();
  final _settingValCtrl = TextEditingController(text: '{"value": 10}');
  bool _savingSetting = false;

  @override
  void initState() {
    super.initState();
    if (widget.selectedOrgId != null) {
      _loadDetail(widget.selectedOrgId!);
    }
  }

  @override
  void dispose() {
    _editNameCtrl.dispose();
    _editContactCtrl.dispose();
    _editDescCtrl.dispose();
    _settingKeyCtrl.dispose();
    _settingValCtrl.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant OrganizationsView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.selectedOrgId != oldWidget.selectedOrgId) {
      if (widget.selectedOrgId != null) {
        _loadDetail(widget.selectedOrgId!);
      } else {
        setState(() {
          _orgDetail = null;
          _members = const [];
          _orgBrokers = const [];
          _orgExchanges = const [];
          _orgInstruments = const [];
          _orgPlans = const [];
          _orgDisclosures = const [];
          _orgSettings = const [];
          _orgRecommendations = const [];
          _orgResearch = const [];
          _orgLogs = const [];
        });
      }
    }
  }

  Future<void> _loadDetail(int orgId) async {
    setState(() {
      _loadingDetail = true;
      _error = null;
    });
    try {
      final results = await Future.wait([
        widget.api.fetchOrganizationDetail(orgId),
        widget.api.fetchOrganizationMembers(orgId),
        widget.api.fetchBrokers(organizationId: orgId),
        widget.api.fetchExchanges(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchInstruments(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchSubscriptionPlans(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchDisclosures(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchSettings(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchRecommendations(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchResearchArticles(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
        widget.api.fetchAuditLogs(organizationId: orgId).catchError((_) => <Map<String, dynamic>>[]),
      ]);
      if (!mounted) return;
      final detail = results[0] as Map<String, dynamic>;
      _editNameCtrl.text = (detail['name'] ?? '').toString();
      _editContactCtrl.text = (detail['contact_email'] ?? '').toString();
      _editDescCtrl.text = (detail['description'] ?? '').toString();
      _editIsActive = detail['is_active'] == true;
      setState(() {
        _orgDetail = detail;
        _members = results[1] as List<Map<String, dynamic>>;
        _orgBrokers = results[2] as List<Map<String, dynamic>>;
        _orgExchanges = results[3] as List<Map<String, dynamic>>;
        _orgInstruments = results[4] as List<Map<String, dynamic>>;
        _orgPlans = results[5] as List<Map<String, dynamic>>;
        _orgDisclosures = results[6] as List<Map<String, dynamic>>;
        _orgSettings = results[7] as List<Map<String, dynamic>>;
        _orgRecommendations = results[8] as List<Map<String, dynamic>>;
        _orgResearch = results[9] as List<Map<String, dynamic>>;
        _orgLogs = results[10] as List<Map<String, dynamic>>;
      });
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loadingDetail = false);
    }
  }

  void _showSnack(String msg, {bool isError = false}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(msg),
        backgroundColor: isError ? GlassColors.red : GlassColors.green,
      ),
    );
  }

  Future<void> _saveOrgDetails(int orgId) async {
    if (_editNameCtrl.text.trim().isEmpty) {
      _showSnack('Organization name is required.', isError: true);
      return;
    }
    setState(() => _savingOrg = true);
    try {
      await widget.api.updateOrganization(orgId, {
        'name': _editNameCtrl.text.trim(),
        'contact_email': _editContactCtrl.text.trim(),
        'description': _editDescCtrl.text.trim(),
        if (widget.api.isPlatformSuperAdmin &&
            _orgDetail?['is_platform_org'] != true)
          'is_active': _editIsActive,
      });
      await widget.onReloadOrgs();
      await _loadDetail(orgId);
      _showSnack('Organization details updated.');
    } catch (e) {
      _showSnack(e.toString(), isError: true);
    } finally {
      if (mounted) setState(() => _savingOrg = false);
    }
  }

  Future<void> _upsertOrgSetting(int orgId) async {
    final key = _settingKeyCtrl.text.trim();
    if (key.isEmpty) {
      _showSnack('Setting key is required.', isError: true);
      return;
    }
    dynamic parsed;
    final raw = _settingValCtrl.text.trim();
    try {
      parsed = jsonDecode(raw.isEmpty ? '{}' : raw);
    } catch (_) {
      parsed = {'value': raw};
    }
    setState(() => _savingSetting = true);
    try {
      await widget.api.upsertSetting(
        organizationId: orgId,
        settingKey: key,
        settingValue: parsed,
      );
      _settingKeyCtrl.clear();
      await _loadDetail(orgId);
      _showSnack("Saved setting '$key'.");
    } catch (e) {
      _showSnack(e.toString(), isError: true);
    } finally {
      if (mounted) setState(() => _savingSetting = false);
    }
  }

  Future<void> _showCreateOrganizationDialog() async {
    final nameCtrl = TextEditingController();
    final codeCtrl = TextEditingController();
    final slugCtrl = TextEditingController();
    final contactCtrl = TextEditingController();
    final descCtrl = TextEditingController();
    final admFirstCtrl = TextEditingController();
    final admLastCtrl = TextEditingController();
    final emailCtrl = TextEditingController();
    final passCtrl = TextEditingController();
    String? dlgError;
    bool saving = false;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDlg) => AlertDialog(
          title: const Text('Create New Organization & Admin Account'),
          content: SingleChildScrollView(
            child: SizedBox(
              width: 460,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (dlgError != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: Text(
                        dlgError!,
                        style: const TextStyle(color: GlassColors.red),
                      ),
                    ),
                  TextField(
                    controller: nameCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Organization Name *',
                      hintText: 'Acme Wealth Advisors',
                    ),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: codeCtrl,
                          decoration: const InputDecoration(
                            labelText: 'Code *',
                            hintText: 'ACME',
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: slugCtrl,
                          decoration: const InputDecoration(
                            labelText: 'Slug (optional)',
                            hintText: 'acme-wealth',
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: contactCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Contact Email',
                      hintText: 'support@acme.com',
                    ),
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: descCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Description',
                      hintText: 'SEBI-registered advisory tenant',
                    ),
                  ),
                  const SizedBox(height: 14),
                  const Text(
                    'Dedicated Organization Admin Account',
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: admFirstCtrl,
                          decoration: const InputDecoration(labelText: 'First Name'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: admLastCtrl,
                          decoration: const InputDecoration(labelText: 'Last Name'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: emailCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Admin Email *',
                      hintText: 'admin@acme.com',
                    ),
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: passCtrl,
                    obscureText: true,
                    decoration: const InputDecoration(
                      labelText: 'Admin Password (min 8 chars)',
                    ),
                  ),
                ],
              ),
            ),
          ),
          actions: [
            TextButton(
              onPressed: saving ? null : () => Navigator.pop(ctx),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: saving
                  ? null
                  : () async {
                      if (nameCtrl.text.trim().isEmpty ||
                          codeCtrl.text.trim().isEmpty ||
                          emailCtrl.text.trim().isEmpty) {
                        setDlg(() => dlgError =
                            'Organization Name, Code, and Admin Email are required.');
                        return;
                      }
                      setDlg(() {
                        saving = true;
                        dlgError = null;
                      });
                      try {
                        final created = await widget.api.createOrganization({
                          'name': nameCtrl.text.trim(),
                          'code': codeCtrl.text.trim().toUpperCase(),
                          if (slugCtrl.text.trim().isNotEmpty)
                            'slug': slugCtrl.text.trim(),
                          'description': descCtrl.text.trim(),
                          'contact_email': contactCtrl.text.trim().isEmpty
                              ? emailCtrl.text.trim()
                              : contactCtrl.text.trim(),
                          'admin_first_name': admFirstCtrl.text.trim(),
                          'admin_last_name': admLastCtrl.text.trim(),
                          'admin_email': emailCtrl.text.trim(),
                          'admin_password': passCtrl.text,
                        });
                        await widget.onReloadOrgs();
                        if (ctx.mounted) Navigator.pop(ctx);
                        if (created['id'] is int) {
                          widget.onSelectOrg(created['id'] as int);
                        }
                      } catch (e) {
                        setDlg(() {
                          saving = false;
                          dlgError = e.toString();
                        });
                      }
                    },
              child: saving
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Create Organization'),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showAddMemberDialog(int orgId) async {
    final emailCtrl = TextEditingController();
    final firstCtrl = TextEditingController();
    final lastCtrl = TextEditingController();
    final passCtrl = TextEditingController();
    String roleName = 'ADMIN';
    bool isDefault = false;
    String? dlgError;
    bool saving = false;

    await showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDlg) => AlertDialog(
          title: const Text('Add / Provision Member or Org Admin'),
          content: SingleChildScrollView(
            child: SizedBox(
              width: 420,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (dlgError != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: Text(
                        dlgError!,
                        style: const TextStyle(color: GlassColors.red),
                      ),
                    ),
                  TextField(
                    controller: emailCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Member Email *',
                      hintText: 'orgadmin@company.com',
                    ),
                  ),
                  const SizedBox(height: 10),
                  DropdownButtonFormField<String>(
                    initialValue: roleName,
                    decoration: const InputDecoration(labelText: 'Role'),
                    items: const [
                      DropdownMenuItem(value: 'ADMIN', child: Text('ADMIN')),
                      DropdownMenuItem(
                        value: 'RESEARCH_ANALYST',
                        child: Text('RESEARCH_ANALYST'),
                      ),
                      DropdownMenuItem(value: 'SUPPORT', child: Text('SUPPORT')),
                      DropdownMenuItem(value: 'USER', child: Text('USER')),
                    ],
                    onChanged: (v) => setDlg(() => roleName = v ?? 'ADMIN'),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: firstCtrl,
                          decoration:
                              const InputDecoration(labelText: 'First Name'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          controller: lastCtrl,
                          decoration:
                              const InputDecoration(labelText: 'Last Name'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: passCtrl,
                    obscureText: true,
                    decoration: const InputDecoration(
                      labelText: 'Password (required only for new user)',
                    ),
                  ),
                  const SizedBox(height: 8),
                  CheckboxListTile(
                    value: isDefault,
                    contentPadding: EdgeInsets.zero,
                    title: const Text(
                      "Set as user's default organization",
                      style: TextStyle(fontSize: 13),
                    ),
                    onChanged: (v) => setDlg(() => isDefault = v ?? false),
                  ),
                ],
              ),
            ),
          ),
          actions: [
            TextButton(
              onPressed: saving ? null : () => Navigator.pop(ctx),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: saving
                  ? null
                  : () async {
                      if (emailCtrl.text.trim().isEmpty) {
                        setDlg(() => dlgError = 'Member email is required.');
                        return;
                      }
                      setDlg(() {
                        saving = true;
                        dlgError = null;
                      });
                      try {
                        await widget.api.upsertOrganizationMember(orgId, {
                          'email': emailCtrl.text.trim(),
                          'role_name': roleName,
                          if (firstCtrl.text.trim().isNotEmpty)
                            'first_name': firstCtrl.text.trim(),
                          if (lastCtrl.text.trim().isNotEmpty)
                            'last_name': lastCtrl.text.trim(),
                          if (passCtrl.text.isNotEmpty) 'password': passCtrl.text,
                          if (isDefault) 'is_default': true,
                        });
                        if (ctx.mounted) Navigator.pop(ctx);
                        await _loadDetail(orgId);
                        _showSnack('Member saved.');
                      } catch (e) {
                        setDlg(() {
                          saving = false;
                          dlgError = e.toString();
                        });
                      }
                    },
              child: const Text('Save Member'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (widget.selectedOrgId != null) {
      return _buildDetailScreen(widget.selectedOrgId!);
    }

    final filtered = widget.organizations.where((org) {
      if (_search.isEmpty) return true;
      final q = _search.toLowerCase();
      return (org['name'] ?? '').toString().toLowerCase().contains(q) ||
          (org['code'] ?? '').toString().toLowerCase().contains(q);
    }).toList();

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
                  'Organizations',
                  style: TextStyle(
                    fontSize: 24,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
                Text(
                  'Multi-tenant organizations and dedicated admin provisioning',
                  style: TextStyle(fontSize: 13, color: GlassColors.textMuted),
                ),
              ],
            ),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                SizedBox(
                  width: 220,
                  child: TextField(
                    onChanged: (v) => setState(() => _search = v),
                    decoration: const InputDecoration(
                      hintText: 'Search org name or code...',
                      prefixIcon: Icon(Icons.search, size: 18),
                      isDense: true,
                    ),
                  ),
                ),
                if (widget.api.isPlatformSuperAdmin) ...[
                  const SizedBox(width: 10),
                  FilledButton.icon(
                    onPressed: _showCreateOrganizationDialog,
                    icon: const Icon(Icons.add, size: 18),
                    label: const Text('New Organization'),
                    style: FilledButton.styleFrom(
                      backgroundColor: GlassColors.blue,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 16,
                        vertical: 14,
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ],
        ),
        const SizedBox(height: 18),
        GlassCard(
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: DataTable(
              columns: const [
                DataColumn(label: Text('ID')),
                DataColumn(label: Text('NAME')),
                DataColumn(label: Text('CODE')),
                DataColumn(label: Text('SLUG')),
                DataColumn(label: Text('MEMBERS')),
                DataColumn(label: Text('STATUS')),
                DataColumn(label: Text('ACTIONS')),
              ],
              rows: filtered.map((org) {
                final id = org['id'] as int;
                final isActive = org['is_active'] == true;
                final isPlatform = org['is_platform_org'] == true;
                return DataRow(
                  cells: [
                    DataCell(Text('#$id')),
                    DataCell(
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            (org['name'] ?? '').toString(),
                            style: const TextStyle(fontWeight: FontWeight.w600),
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
                    DataCell(Text((org['slug'] ?? '').toString())),
                    DataCell(Text('${org['member_count'] ?? 0}')),
                    DataCell(
                      GlassBadge(
                        label: isActive ? 'Active' : 'Inactive',
                        color: isActive ? GlassColors.green : GlassColors.red,
                      ),
                    ),
                    DataCell(
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          TextButton(
                            onPressed: () => widget.onSelectOrg(id),
                            child: const Text('Open Detail →'),
                          ),
                          if (widget.api.isPlatformSuperAdmin && !isPlatform)
                            TextButton(
                              onPressed: () async {
                                await widget.api.updateOrganization(
                                  id,
                                  {'is_active': !isActive},
                                );
                                await widget.onReloadOrgs();
                              },
                              child: Text(isActive ? 'Deactivate' : 'Activate'),
                            ),
                        ],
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

  Widget _buildDetailScreen(int orgId) {
    final org = _orgDetail;
    return ListView(
      padding: const EdgeInsets.all(24),
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 12,
          runSpacing: 12,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                OutlinedButton.icon(
                  onPressed: () => widget.onSelectOrg(null),
                  icon: const Icon(Icons.arrow_back, size: 17),
                  label: const Text('All Organizations'),
                ),
                const SizedBox(width: 12),
                Text(
                  org != null
                      ? '${org['name']} (${org['code']})'
                      : 'Organization #$orgId',
                  style: const TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                    color: GlassColors.textPrimary,
                  ),
                ),
              ],
            ),
            FilledButton.icon(
              onPressed: () => _showAddMemberDialog(orgId),
              icon: const Icon(Icons.person_add_alt_1, size: 17),
              label: const Text('Add Member / Admin'),
              style: FilledButton.styleFrom(backgroundColor: GlassColors.blue),
            ),
          ],
        ),
        const SizedBox(height: 16),
        if (_loadingDetail)
          const GlassCard(
            child: Center(
              child: Padding(
                padding: EdgeInsets.all(32),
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
          if (org != null)
            GlassCard(
              borderAccentLeft: GlassColors.blue,
              child: Wrap(
                spacing: 24,
                runSpacing: 10,
                children: [
                  _MetaItem('ID', '#${org['id']}'),
                  _MetaItem('Slug', (org['slug'] ?? '').toString()),
                  _MetaItem('Members', '${_members.length}'),
                  _MetaItem('Brokers', '${_orgBrokers.length}'),
                  _MetaItem('Exchanges', '${_orgExchanges.length}'),
                  _MetaItem('Instruments', '${_orgInstruments.length}'),
                  _MetaItem('Plans', '${_orgPlans.length}'),
                  _MetaItem('Recommendations', '${_orgRecommendations.length}'),
                ],
              ),
            ),
          const SizedBox(height: 16),
          LayoutBuilder(
            builder: (ctx, constraints) {
              final editForm = GlassCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Organization Details',
                      style: TextStyle(
                        fontSize: 15.5,
                        fontWeight: FontWeight.w700,
                        color: GlassColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _editNameCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Name',
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      controller: _editContactCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Contact Email',
                        isDense: true,
                      ),
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      controller: _editDescCtrl,
                      maxLines: 2,
                      decoration: const InputDecoration(
                        labelText: 'Description',
                        isDense: true,
                      ),
                    ),
                    if (widget.api.isPlatformSuperAdmin &&
                        org?['is_platform_org'] != true)
                      SwitchListTile(
                        value: _editIsActive,
                        contentPadding: EdgeInsets.zero,
                        title: const Text(
                          'Organization is Active',
                          style: TextStyle(fontSize: 13),
                        ),
                        onChanged: (v) => setState(() => _editIsActive = v),
                      ),
                    const SizedBox(height: 10),
                    FilledButton(
                      onPressed:
                          _savingOrg ? null : () => _saveOrgDetails(orgId),
                      style: FilledButton.styleFrom(
                        backgroundColor: GlassColors.blue,
                      ),
                      child: Text(
                        _savingOrg ? 'Saving...' : 'Save Organization',
                      ),
                    ),
                  ],
                ),
              );

              final donutCard = GlassCard(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Master Breakdown',
                      style: TextStyle(
                        fontSize: 15.5,
                        fontWeight: FontWeight.w700,
                        color: GlassColors.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 12),
                    Center(
                      child: DistributionDonutChart(
                        centerValue:
                            '${_members.length + _orgBrokers.length + _orgInstruments.length}',
                        centerLabel: 'Records',
                        slices: [
                          DistributionSlice(
                            'Members',
                            _members.length.toDouble(),
                            GlassColors.blue,
                          ),
                          DistributionSlice(
                            'Brokers',
                            _orgBrokers.length.toDouble(),
                            GlassColors.green,
                          ),
                          DistributionSlice(
                            'Instruments',
                            _orgInstruments.length.toDouble(),
                            GlassColors.purple,
                          ),
                          DistributionSlice(
                            'Recommendations',
                            _orgRecommendations.length.toDouble(),
                            GlassColors.orange,
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              );

              if (constraints.maxWidth >= 900) {
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(flex: 6, child: editForm),
                    const SizedBox(width: 16),
                    Expanded(flex: 5, child: donutCard),
                  ],
                );
              }
              return Column(
                children: [editForm, const SizedBox(height: 16), donutCard],
              );
            },
          ),
          const SizedBox(height: 16),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Organization Members & Admins (${_members.length})',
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
                      DataColumn(label: Text('EMAIL')),
                      DataColumn(label: Text('NAME')),
                      DataColumn(label: Text('ROLE')),
                      DataColumn(label: Text('STATUS')),
                      DataColumn(label: Text('ACTIONS')),
                    ],
                    rows: _members.map((m) {
                      final userId = m['user_id'] as int;
                      final role = (m['role_name'] ?? 'USER').toString();
                      final active = m['is_active'] == true;
                      return DataRow(
                        cells: [
                          DataCell(Text((m['user_email'] ?? '').toString())),
                          DataCell(Text((m['user_full_name'] ?? '').toString())),
                          DataCell(
                            DropdownButton<String>(
                              value: role,
                              underline: const SizedBox.shrink(),
                              items: const [
                                DropdownMenuItem(value: 'ADMIN', child: Text('ADMIN')),
                                DropdownMenuItem(
                                  value: 'RESEARCH_ANALYST',
                                  child: Text('RESEARCH_ANALYST'),
                                ),
                                DropdownMenuItem(value: 'SUPPORT', child: Text('SUPPORT')),
                                DropdownMenuItem(value: 'USER', child: Text('USER')),
                              ],
                              onChanged: (newRole) async {
                                if (newRole == null || newRole == role) return;
                                try {
                                  await widget.api.updateOrganizationMember(
                                    orgId,
                                    userId,
                                    {'role_name': newRole},
                                  );
                                  await _loadDetail(orgId);
                                  _showSnack('Updated role to $newRole.');
                                } catch (e) {
                                  _showSnack(e.toString(), isError: true);
                                }
                              },
                            ),
                          ),
                          DataCell(
                            GlassBadge(
                              label: active ? 'Active' : 'Inactive',
                              color: active
                                  ? GlassColors.green
                                  : GlassColors.red,
                            ),
                          ),
                          DataCell(
                            Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                TextButton(
                                  onPressed: () async {
                                    try {
                                      await widget.api.updateOrganizationMember(
                                        orgId,
                                        userId,
                                        {'is_active': !active},
                                      );
                                      await _loadDetail(orgId);
                                    } catch (e) {
                                      _showSnack(e.toString(), isError: true);
                                    }
                                  },
                                  child: Text(active ? 'Disable' : 'Enable'),
                                ),
                                TextButton(
                                  onPressed: () async {
                                    try {
                                      await widget.api.removeOrganizationMember(
                                        orgId,
                                        userId,
                                      );
                                      await _loadDetail(orgId);
                                      _showSnack('Member removed.');
                                    } catch (e) {
                                      _showSnack(e.toString(), isError: true);
                                    }
                                  },
                                  style: TextButton.styleFrom(
                                    foregroundColor: GlassColors.red,
                                  ),
                                  child: const Text('Remove'),
                                ),
                              ],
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
          const SizedBox(height: 16),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'System Settings (${_orgSettings.length})',
                  style: const TextStyle(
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
                        controller: _settingKeyCtrl,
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
                        controller: _settingValCtrl,
                        decoration: const InputDecoration(
                          labelText: 'JSON Value',
                          hintText: '{"value": 10}',
                          isDense: true,
                        ),
                      ),
                    ),
                    FilledButton(
                      onPressed:
                          _savingSetting ? null : () => _upsertOrgSetting(orgId),
                      style: FilledButton.styleFrom(
                        backgroundColor: GlassColors.blue,
                      ),
                      child: Text(_savingSetting ? 'Saving...' : 'Save Setting'),
                    ),
                  ],
                ),
                if (_orgSettings.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: DataTable(
                      columns: const [
                        DataColumn(label: Text('KEY')),
                        DataColumn(label: Text('VALUE')),
                        DataColumn(label: Text('UPDATED AT')),
                      ],
                      rows: _orgSettings
                          .map(
                            (s) => DataRow(
                              cells: [
                                DataCell(Text((s['setting_key'] ?? '').toString())),
                                DataCell(Text((s['setting_value'] ?? '').toString())),
                                DataCell(Text((s['updated_at'] ?? '').toString())),
                              ],
                            ),
                          )
                          .toList(),
                    ),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 16),
          _ScopedSummaryCard(
            title: 'Brokers (${_orgBrokers.length})',
            columns: const ['CODE', 'BROKER', 'ORDERS', 'QUOTES', 'STATUS'],
            rows: _orgBrokers
                .map((b) => [
                      (b['broker_code'] ?? '').toString(),
                      (b['broker_name'] ?? '').toString(),
                      b['supports_orders'] == true ? 'Yes' : 'No',
                      b['supports_quotes'] == true ? 'Yes' : 'No',
                      b['is_active'] == true ? 'Active' : 'Inactive',
                    ])
                .toList(),
          ),
          const SizedBox(height: 16),
          _ScopedSummaryCard(
            title:
                'Subscription Plans (${_orgPlans.length}) & Risk Disclosures (${_orgDisclosures.length})',
            columns: const ['PLAN / DISCLOSURE', 'DETAIL', 'ACTIVE'],
            rows: [
              ..._orgPlans.map((p) => [
                    (p['name'] ?? p['plan_code'] ?? '').toString(),
                    'Price: ${p['price'] ?? '—'}',
                    p['is_active'] == true ? 'Active' : 'Inactive',
                  ]),
              ..._orgDisclosures.map((d) => [
                    (d['title'] ?? d['version'] ?? '').toString(),
                    'Version: ${d['version'] ?? '—'}',
                    d['is_active'] == true ? 'Active' : 'Inactive',
                  ]),
            ],
          ),
          const SizedBox(height: 16),
          _ScopedSummaryCard(
            title:
                'Recommendations (${_orgRecommendations.length}) & Research (${_orgResearch.length})',
            columns: const ['TYPE', 'TITLE', 'STATUS / CATEGORY'],
            rows: [
              ..._orgRecommendations.map((r) => [
                    'Recommendation',
                    (r['title'] ?? '').toString(),
                    '${r['direction'] ?? ''} (${r['status'] ?? ''})',
                  ]),
              ..._orgResearch.map((a) => [
                    'Research',
                    (a['title'] ?? '').toString(),
                    (a['category'] ?? a['status'] ?? '').toString(),
                  ]),
            ],
          ),
          const SizedBox(height: 16),
          _ScopedSummaryCard(
            title: 'Recent Audit Logs (${_orgLogs.length})',
            columns: const ['ACTOR', 'ACTION', 'ENTITY', 'CREATED AT'],
            rows: _orgLogs
                .map((l) => [
                      (l['actor_email'] ?? '—').toString(),
                      (l['action'] ?? '').toString(),
                      '${l['entity_type'] ?? ''}#${l['entity_id'] ?? ''}',
                      (l['created_at'] ?? '').toString(),
                    ])
                .toList(),
          ),
        ],
      ],
    );
  }
}

class _ScopedSummaryCard extends StatelessWidget {
  final String title;
  final List<String> columns;
  final List<List<String>> rows;

  const _ScopedSummaryCard({
    required this.title,
    required this.columns,
    required this.rows,
  });

  @override
  Widget build(BuildContext context) {
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(
              fontSize: 15.5,
              fontWeight: FontWeight.w700,
              color: GlassColors.textPrimary,
            ),
          ),
          const SizedBox(height: 8),
          if (rows.isEmpty)
            const Text(
              'No records for this organization.',
              style: TextStyle(fontSize: 13, color: GlassColors.textMuted),
            )
          else
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: DataTable(
                columns:
                    columns.map((c) => DataColumn(label: Text(c))).toList(),
                rows: rows
                    .take(25)
                    .map(
                      (r) => DataRow(
                        cells: r
                            .map(
                              (cell) => DataCell(
                                ConstrainedBox(
                                  constraints:
                                      const BoxConstraints(maxWidth: 260),
                                  child: Text(
                                    cell,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ),
                              ),
                            )
                            .toList(),
                      ),
                    )
                    .toList(),
              ),
            ),
        ],
      ),
    );
  }
}

class _MetaItem extends StatelessWidget {
  final String label;
  final String value;
  const _MetaItem(this.label, this.value);

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          label,
          style: const TextStyle(fontSize: 11.5, color: GlassColors.textMuted),
        ),
        Text(
          value,
          style: const TextStyle(
            fontSize: 14,
            fontWeight: FontWeight.w700,
            color: GlassColors.textPrimary,
          ),
        ),
      ],
    );
  }
}
