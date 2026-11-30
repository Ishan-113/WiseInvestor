import 'package:material_ui/material_ui.dart';

import '../../themes/app_theme_foundation.dart';
import '../components.dart';

/// Development-only component gallery showcasing the complete WiseInvestor shared UI component library.
class ComponentGalleryScreen extends StatefulWidget {
  const ComponentGalleryScreen({super.key});

  @override
  State<ComponentGalleryScreen> createState() => _ComponentGalleryScreenState();
}

class _ComponentGalleryScreenState extends State<ComponentGalleryScreen> {
  bool _isDark = false;
  String _selectedNavId = 'dashboard';
  bool _checkboxVal = true;
  String? _dropdownVal = 'USD';
  String _radioVal = 'option1';
  bool _switchVal = true;
  final TextEditingController _textController = TextEditingController(text: 'Sample Input');
  final TextEditingController _searchController = TextEditingController();

  @override
  void dispose() {
    _textController.dispose();
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = AppThemeFoundation.buildTheme(
      brightness: _isDark ? Brightness.dark : Brightness.light,
    );

    final navItems = [
      const AppNavItem(id: 'dashboard', label: 'Dashboard', icon: Icons.dashboard_outlined, activeIcon: Icons.dashboard),
      const AppNavItem(id: 'portfolios', label: 'Portfolios', icon: Icons.folder_outlined, activeIcon: Icons.folder, badgeCount: 3),
      const AppNavItem(id: 'analytics', label: 'Analytics', icon: Icons.bar_chart_outlined, activeIcon: Icons.bar_chart),
      const AppNavItem(id: 'settings', label: 'Settings', icon: Icons.settings_outlined, activeIcon: Icons.settings, badgeText: 'New'),
    ];

    return MaterialApp(
      title: 'WiseInvestor Component Gallery',
      theme: theme,
      debugShowCheckedModeBanner: false,
      home: AppResponsiveNav(
        items: navItems,
        selectedId: _selectedNavId,
        onItemSelected: (id) => setState(() => _selectedNavId = id),
        header: Padding(
          padding: const EdgeInsets.all(16.0),
          child: Row(
            children: [
              const Icon(Icons.show_chart, color: Color(0xFF2563EB)),
              const SizedBox(width: 8),
              Text(
                'WiseInvestor',
                style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
              ),
            ],
          ),
        ),
        footer: Padding(
          padding: const EdgeInsets.all(16.0),
          child: AppButton(
            text: _isDark ? 'Light Mode' : 'Dark Mode',
            variant: AppButtonVariant.secondary,
            isFullWidth: true,
            icon: Icon(_isDark ? Icons.light_mode : Icons.dark_mode),
            onPressed: () => setState(() => _isDark = !_isDark),
          ),
        ),
        appBar: AppBar(
          title: const Text('Component Gallery'),
          actions: [
            IconButton(
              icon: Icon(_isDark ? Icons.light_mode : Icons.dark_mode),
              tooltip: 'Toggle Theme',
              onPressed: () => setState(() => _isDark = !_isDark),
            ),
          ],
        ),
        body: SingleChildScrollView(
          padding: const EdgeInsets.all(24.0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const AppPageHeader(
                title: 'Design System Gallery',
                subtitle: 'Comprehensive showcase of WiseInvestor shared UI components',
              ),
              const AppDivider(),
              const SizedBox(height: 16),

              // Feedback Banners
              const AppFeedbackBanner(
                variant: AppFeedbackVariant.info,
                title: 'Market Update',
                message: 'All major stock exchanges are operating normally.',
              ),
              const SizedBox(height: 16),

              // Section 1: Buttons & Icon Buttons
              const AppSectionHeader(title: '1. Buttons & Icon Buttons'),
              const SizedBox(height: 12),
              Wrap(
                spacing: 12,
                runSpacing: 12,
                children: [
                  AppButton(text: 'Primary', onPressed: () {}),
                  AppButton(text: 'Secondary', variant: AppButtonVariant.secondary, onPressed: () {}),
                  AppButton(text: 'Outlined', variant: AppButtonVariant.outlined, onPressed: () {}),
                  AppButton(text: 'Text', variant: AppButtonVariant.text, onPressed: () {}),
                  AppButton(text: 'Loading', isLoading: true, onPressed: () {}),
                  AppButton(text: 'Disabled', enabled: false, onPressed: () {}),
                  AppIconButton(icon: const Icon(Icons.settings), tooltip: 'Settings', onPressed: () {}),
                ],
              ),
              const SizedBox(height: 24),

              // Section 2: Inputs & Text Fields
              const AppSectionHeader(title: '2. Inputs & Text Fields'),
              const SizedBox(height: 12),
              AppTextField(
                controller: _textController,
                label: 'Standard Input',
                isRequired: true,
                helperText: 'Enter your account display name',
              ),
              const SizedBox(height: 16),
              const AppPasswordTextField(
                label: 'Password Input',
                isRequired: true,
              ),
              const SizedBox(height: 16),
              AppSearchTextField(
                controller: _searchController,
                hintText: 'Search portfolios, symbols...',
              ),
              const SizedBox(height: 24),

              // Section 3: Selection Controls
              const AppSectionHeader(title: '3. Selection Controls'),
              const SizedBox(height: 12),
              AppDropdown<String>(
                label: 'Base Currency',
                value: _dropdownVal,
                isRequired: true,
                items: const [
                  DropdownMenuItem(value: 'USD', child: Text('US Dollar')),
                  DropdownMenuItem(value: 'EUR', child: Text('Euro')),
                  DropdownMenuItem(value: 'GBP', child: Text('British Pound')),
                ],
                onChanged: (val) => setState(() => _dropdownVal = val),
              ),
              const SizedBox(height: 12),
              AppCheckbox(
                value: _checkboxVal,
                label: 'Receive weekly performance reports',
                onChanged: (val) => setState(() => _checkboxVal = val ?? false),
              ),
              AppRadio<String>(
                value: 'option1',
                groupValue: _radioVal,
                label: 'Active Portfolio Rebalancing',
                onChanged: (val) => setState(() => _radioVal = val!),
              ),
              AppRadio<String>(
                value: 'option2',
                groupValue: _radioVal,
                label: 'Conservative Buy-and-Hold',
                onChanged: (val) => setState(() => _radioVal = val!),
              ),
              const SizedBox(height: 12),
              AppSwitch(
                value: _switchVal,
                label: 'Two-Factor Authentication',
                subtitle: 'Enhance account security with OTP',
                onChanged: (val) => setState(() => _switchVal = val),
              ),
              const SizedBox(height: 24),

              // Section 4: Cards, Headers & Display
              const AppSectionHeader(title: '4. Cards, Headers & Financial Displays'),
              const SizedBox(height: 12),
              AppCard(
                header: const AppSectionHeader(title: 'Portfolio Valuation'),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const AppFinancialValue(
                      label: 'Total Net Asset Value',
                      value: '2,845,900.00',
                      prefix: '\$',
                      state: AppFinancialValueState.positive,
                      supportingText: 'Updated 2 minutes ago',
                    ),
                    const SizedBox(height: 16),
                    Row(
                      children: [
                        const AppGainLossIndicator(
                          text: '+\$12,450.00 (+4.8%)',
                          direction: AppGainLossDirection.positive,
                        ),
                        const SizedBox(width: 16),
                        const AppStatusBadge(
                          label: 'Verified',
                          variant: AppStatusVariant.success,
                          icon: Icon(Icons.check),
                        ),
                      ],
                    ),
                    const AppDivider(),
                    const AppInfoRow(label: 'Custodian Bank', value: 'JPMorgan Chase'),
                    const AppInfoRow(label: 'Account Type', value: 'Institutional Custody'),
                  ],
                ),
              ),
              const SizedBox(height: 24),

              // Section 5: Financial Data Table & Feedback
              const AppSectionHeader(title: '5. Financial Data Table & Feedback'),
              const SizedBox(height: 12),
              AppDataTable<Map<String, String>>(
                columns: const [
                  AppDataColumn(label: 'Asset'),
                  AppDataColumn(label: 'Allocation', numeric: true),
                  AppDataColumn(label: 'Return', numeric: true),
                ],
                rows: const [
                  {'asset': 'US Equities', 'allocation': '55.0%', 'return': '+12.4%'},
                  {'asset': 'Fixed Income', 'allocation': '30.0%', 'return': '+4.1%'},
                  {'asset': 'Cash & Equivalents', 'allocation': '15.0%', 'return': '+1.8%'},
                ],
                cellBuilder: (context, item, rowIndex, columnIndex) {
                  return Text(columnIndex == 0
                      ? item['asset']!
                      : columnIndex == 1
                          ? item['allocation']!
                          : item['return']!);
                },
              ),
              const SizedBox(height: 24),
              const AppLoadingIndicator(message: 'Loading financial feeds...'),
              const SizedBox(height: 24),
              const AppEmptyState(
                title: 'No Transactions Found',
                description: 'Transactions will appear here once executed.',
              ),
              const SizedBox(height: 24),
              AppErrorState(
                title: 'Gateway Timeout',
                description: 'Failed to retrieve real-time quotes.',
                onRetry: () {},
              ),
            ],
          ),
        ),
      ),
    );
  }
}
