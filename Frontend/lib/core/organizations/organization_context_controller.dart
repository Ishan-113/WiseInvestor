import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../authentication/auth_session.dart';
import '../network/api_exception.dart';
import 'organization_api_service.dart';
import 'organization_model.dart';

class OrganizationContextController extends ChangeNotifier {
  OrganizationContextController({
    this.apiService,
    this.scopeSlug,
    Future<SharedPreferences> Function()? preferencesLoader,
    List<OrganizationSummary>? initialOrganizations,
    OrganizationSummary? initialSelectedOrganization,
  }) : _preferencesLoader = preferencesLoader ?? SharedPreferences.getInstance,
       _organizations = initialOrganizations == null
           ? const <OrganizationSummary>[]
           : List<OrganizationSummary>.unmodifiable(initialOrganizations),
       _hasLoaded = initialOrganizations != null,
       _selectedOrganization = initialSelectedOrganization;

  static const String preferenceKey = 'selected_organization_slug';

  final OrganizationApiService? apiService;
  final String? scopeSlug;
  final Future<SharedPreferences> Function() _preferencesLoader;

  List<OrganizationSummary> _organizations;
  OrganizationSummary? _selectedOrganization;
  bool _isLoading = false;
  bool _hasLoaded;
  String? _error;
  int _loadGeneration = 0;
  int _selectionEpoch = 0;
  bool _isDisposed = false;

  List<OrganizationSummary> get organizations => _organizations;
  OrganizationSummary? get selectedOrganization => _selectedOrganization;
  String? get selectedSlug => _selectedOrganization?.slug;
  bool get isLoading => _isLoading;
  bool get hasLoaded => _hasLoaded;
  String? get error => _error;
  bool get canLoad => apiService != null;

  @override
  void dispose() {
    _isDisposed = true;
    super.dispose();
  }

  Future<void> ensureLoaded() {
    if (_hasLoaded || _isLoading || apiService == null) {
      return Future<void>.value();
    }
    return loadOrganizations();
  }

  Future<void> loadOrganizations({bool force = false}) async {
    final service = apiService;
    if (service == null) return;
    if (!force && (_isLoading || _hasLoaded)) return;

    final generation = ++_loadGeneration;
    final selectionEpochAtStart = _selectionEpoch;

    _isLoading = true;
    _error = null;
    notifyListeners();

    try {
      final fetched = await service.fetchOrganizations();
      if (_isDisposed || generation != _loadGeneration) return;

      _organizations = List<OrganizationSummary>.unmodifiable(fetched);
      _hasLoaded = true;
      _error = null;

      await _reconcileSelectionAfterLoad(
        fetched,
        selectionEpochAtStart: selectionEpochAtStart,
      );
      if (_isDisposed || generation != _loadGeneration) return;
    } catch (err) {
      if (_isDisposed || generation != _loadGeneration) return;
      _error = _friendlyLoadError(err);
    } finally {
      if (!_isDisposed && generation == _loadGeneration) {
        _isLoading = false;
        notifyListeners();
      }
    }
  }

  Future<void> _reconcileSelectionAfterLoad(
    List<OrganizationSummary> fetched, {
    required int selectionEpochAtStart,
  }) async {
    final current = _selectedOrganization;
    if (current != null) {
      final matched = _findBySlugOrId(
        fetched,
        slug: current.slug,
        id: current.id,
      );
      if (matched != null) {
        _selectedOrganization = matched;
      } else {
        _selectedOrganization = null;
        await _persistSlug(null);
      }
      return;
    }

    if (_selectionEpoch != selectionEpochAtStart) {
      return;
    }

    final savedSlug = await _readPersistedSlug();
    if (_isDisposed || _selectionEpoch != selectionEpochAtStart) return;
    if (savedSlug == null || savedSlug.isEmpty) return;

    final matched = _findBySlugOrId(fetched, slug: savedSlug);
    if (matched != null) {
      _selectedOrganization = matched;
    } else {
      await _persistSlug(null);
    }
  }

  Future<void> selectOrganization(OrganizationSummary? organization) async {
    if (_isDisposed ||
        (scopeSlug != null &&
            organization != null &&
            organization.slug != scopeSlug))
      return;
    _selectionEpoch++;
    // Same tenant identity can carry newer logo, copy or brand color.
    if (identical(_selectedOrganization, organization)) return;
    _selectedOrganization = organization;
    notifyListeners();
    await _persistSlug(organization?.slug);
  }

  Future<void> selectBySlug(String? slug) async {
    final normalized = slug?.trim() ?? '';
    if (normalized.isEmpty) {
      await clearSelection();
      return;
    }
    final match = _findBySlugOrId(_organizations, slug: normalized);
    await selectOrganization(match);
  }

  Future<void> clearSelection() => selectOrganization(null);

  void syncFromAuthenticatedSession(AuthSession session) {
    if (_isDisposed || !session.isAuthenticated) return;
    final rawMemberships = session.user?['organizations'];
    if (rawMemberships is! List || rawMemberships.isEmpty) return;

    final membershipOrgs = <OrganizationSummary>[];
    OrganizationSummary? defaultOrg;
    for (final entry in rawMemberships) {
      if (entry is! Map) continue;
      final map = Map<String, dynamic>.from(entry);
      final parsed = OrganizationSummary.fromMembershipJson(map);
      if (parsed == null ||
          map['is_active'] == false ||
          (scopeSlug != null && parsed.slug != scopeSlug))
        continue;
      membershipOrgs.add(parsed);
      if (map['is_default'] == true) {
        defaultOrg = parsed;
      }
    }
    if (membershipOrgs.isEmpty) return;

    final current = _selectedOrganization;
    if (current != null) {
      final matched = _findBySlugOrId(
        membershipOrgs,
        slug: current.slug,
        id: current.id,
      );
      if (matched != null) {
        if (matched != current) {
          _selectedOrganization = matched;
          notifyListeners();
        }
        return;
      }
    }

    final chosen = defaultOrg ?? membershipOrgs.first;
    _selectedOrganization = chosen;
    if (_organizations.isEmpty) {
      _organizations = List<OrganizationSummary>.unmodifiable(membershipOrgs);
    }
    notifyListeners();
    _persistSlug(chosen.slug);
  }

  OrganizationSummary? _findBySlugOrId(
    List<OrganizationSummary> list, {
    String? slug,
    int? id,
  }) {
    final normalizedSlug = slug?.trim().toLowerCase();
    for (final org in list) {
      if (normalizedSlug != null &&
          normalizedSlug.isNotEmpty &&
          org.slug.toLowerCase() == normalizedSlug) {
        return org;
      }
      if (id != null && org.id == id) {
        return org;
      }
    }
    return null;
  }

  Future<String?> _readPersistedSlug() async {
    if (scopeSlug != null) return scopeSlug;
    try {
      final prefs = await _preferencesLoader();
      return prefs.getString(preferenceKey)?.trim();
    } catch (_) {
      return null;
    }
  }

  Future<void> _persistSlug(String? slug) async {
    if (scopeSlug != null)
      return; // No global selected-org writes by scoped tabs.
    try {
      final prefs = await _preferencesLoader();
      if (slug == null || slug.trim().isEmpty) {
        await prefs.remove(preferenceKey);
      } else {
        await prefs.setString(preferenceKey, slug.trim());
      }
    } catch (_) {
      // Selection remains active in memory when platform preferences fail.
    }
  }

  static String _friendlyLoadError(Object error) {
    if (error is ApiException) {
      if (error.code == 'NETWORK_ERROR' || error.code == 'TIMEOUT_ERROR') {
        return 'Unable to load organizations. Check your connection and try again.';
      }
      if (error.message.trim().isNotEmpty) {
        return error.message.trim();
      }
    }
    return 'Unable to load organizations right now. Please try again.';
  }
}
