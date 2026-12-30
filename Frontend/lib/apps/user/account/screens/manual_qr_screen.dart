import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:file_selector/file_selector.dart';
import 'package:material_ui/material_ui.dart';

import '../../../../core/network/api_client.dart';
import '../../../../core/network/api_exception.dart';
import '../../shared/signup_plan_gate.dart';

class ManualQrScreen extends StatefulWidget {
  const ManualQrScreen({
    super.key,
    required this.client,
    required this.slug,
    required this.organization,
    required this.tier,
    required this.initial,
    this.pickImage,
  });
  final ApiClient client;
  final String slug, organization, tier;
  final Map<String, dynamic> initial;
  final Future<XFile?> Function()? pickImage;

  @override
  State<ManualQrScreen> createState() => _ManualQrScreenState();
}

class _ManualQrScreenState extends State<ManualQrScreen> {
  static const _base = '/payments/manual-qr/';
  static const _max = 2 * 1024 * 1024;
  final _utr = TextEditingController();
  late final int _generation;
  late String? _reference = widget.initial['gateway'] == 'MANUAL_QR'
      ? widget.initial['reference']
      : null;
  String get _path => '${_base}proof/$_reference/';
  bool get _current =>
      widget.client.authService.isAuthenticated &&
      widget.client.authService.sessionGeneration == _generation;
  Timer? _deadline;
  Map<String, dynamic>? _receipt;
  Uint8List? _image, _code;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _generation = widget.client.authService.sessionGeneration;
    if (_reference != null) _run(_refresh);
  }

  @override
  void dispose() {
    _deadline?.cancel();
    _utr.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() task) async {
    if (_busy || !_current) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await task();
    } catch (e) {
      if (mounted) {
        _error = e is ApiException
            ? e.message
            : 'Could not confirm the update. Check status or contact support.';
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _accept(Map<String, dynamic> row) {
    if (!mounted || !_current) return;
    if (row['gateway'] != 'MANUAL_QR' ||
        row['currency'] != 'INR' ||
        row['reference'] == null ||
        (_reference != null && row['reference'] != _reference) ||
        row['tier'] !=
            (widget.initial['gateway'] == 'MANUAL_QR'
                ? widget.initial['tier']
                : widget.tier)) {
      throw const ApiException(
        message: 'Unexpected receipt. Contact billing support.',
      );
    }
    _deadline?.cancel();
    _code = null;
    _reference = row['reference'];
    _receipt = row;
    if (row['status'] == 'PENDING' && row['qr_png_base64'] != null) {
      final remaining = DateTime.parse(row['expires_at'])
          .difference(DateTime.now());
      if (!remaining.isNegative) {
        _code = base64Decode(row['qr_png_base64']);
        _deadline = Timer(remaining, () => setState(() => _code = null));
      }
    } else if (row['proof_submitted'] == true) {
      _image = null;
      _utr.clear();
    }
  }

  Future<void> _refresh() async {
    _accept(
      await widget.client.get(
        _path,
        queryParameters: {'organization_slug': widget.slug},
      ),
    );
  }

  Future<void> _pick() async {
    const images = XTypeGroup(
      label: 'Screenshot',
      extensions: ['png', 'jpg', 'jpeg'],
      mimeTypes: ['image/png', 'image/jpeg'],
    );
    final file =
        await (widget.pickImage?.call() ??
            openFile(acceptedTypeGroups: [images]));
    if (file == null) return;
    if (await file.length() > _max)
      throw const ApiException(message: 'Choose an image up to 2 MB.');
    final bytes = await file.readAsBytes();
    if (bytes.isEmpty || bytes.length > _max)
      throw const ApiException(message: 'Choose a PNG or JPEG up to 2 MB.');
    if (mounted && _current) _image = bytes;
  }

  Future<void> _submit() async {
    if (!RegExp(r'^[0-9]{12}$').hasMatch(_utr.text.trim()) || _image == null) {
      throw const ApiException(
        message: 'Enter the 12-digit UTR and attach your screenshot.',
      );
    }
    _code = null;
    _accept(
      await widget.client.uploadPaymentProof(
        _reference!,
        widget.slug,
        _utr.text.trim(),
        _image!,
      ),
    );
  }

  Future<void> _closeUnpaid() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Close unpaid request?'),
        content: const Text(
          'Only close if you made no payment. If a transfer is pending, keep this request open.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Keep open'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('I did not pay'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted || !_current) return;
    final result = await widget.client.post(
      _path,
      body: {
        'organization_slug': widget.slug,
        'action': 'close_unpaid',
        'unpaid': true,
      },
    );
    if (mounted && _current && result['closed'] == true) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final row = _receipt;
    final tier = row?['tier'] ?? widget.tier;
    final amount = row?['amount'] ?? widget.initial['prices']?[tier];
    final status = row?['status'];
    final upload = status == 'PENDING' || status == 'EXPIRED';
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Subscription payment')),
      body: ListenableBuilder(
        listenable: widget.client.authService,
        builder: (context, _) {
          if (!_current)
            return const Center(
              child: Text('Session changed. Reopen checkout.'),
            );
          return SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 460),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 14,
                  children: [
                    Text(
                      '${widget.organization}  /  $tier',
                      style: theme.textTheme.labelLarge,
                    ),
                    if (amount != null)
                      Text(
                        'INR $amount',
                        style: theme.textTheme.headlineMedium,
                      ),
                    if (tier != widget.tier)
                      const Text(
                        'An earlier request is still open. Review its plan before continuing.',
                      ),
                    if (_reference == null) ...[
                      const Text(
                        'Confirm the plan and amount. Your subscription starts after billing verifies the credit.',
                      ),
                      FilledButton(
                        onPressed: _busy || amount == null
                            ? null
                            : () => _run(() async {
                                _accept(
                                  await widget.client.post(
                                    '${_base}start/',
                                    body: {
                                      'tier': widget.tier,
                                      'organization_slug': widget.slug,
                                    },
                                  ),
                                );
                              }),
                        child: const Text('Show payment QR'),
                      ),
                    ],
                    if (row != null)
                      Text(
                        'Payee · ${row["payee"]}',
                        style: theme.textTheme.titleMedium,
                      ),
                    if (_code != null) ...[
                      Image.memory(
                        _code!,
                        height: 192,
                        semanticLabel: 'Merchant payment QR',
                        filterQuality: FilterQuality.none,
                      ),
                      Text(
                        'Scan before ${TimeOfDay.fromDateTime(DateTime.parse(row!["expires_at"]).toLocal()).format(context)}. Verify the payee and exact amount in your UPI app.',
                      ),
                    ] else if (upload)
                      const Text(
                        'QR unavailable or expired. If you paid, send proof here for manual reconciliation.',
                      ),
                    if (upload) ...[
                      const Text(
                        'Already paid? Do not pay again. Share only the transaction receipt. Never include a PIN or OTP.',
                      ),
                      TextField(
                        controller: _utr,
                        enabled: !_busy,
                        keyboardType: TextInputType.number,
                        decoration: const InputDecoration(
                          labelText: '12-digit UPI reference (UTR)',
                          border: OutlineInputBorder(),
                        ),
                      ),
                      OutlinedButton.icon(
                        onPressed: _busy ? null : () => _run(_pick),
                        icon: const Icon(Icons.attach_file),
                        label: Text(
                          _image == null
                              ? 'Attach screenshot'
                              : 'Screenshot attached · Replace',
                        ),
                      ),
                      const Text(
                        'Private upload · PNG or JPEG · Up to 2 MB and 4 megapixels',
                      ),
                      FilledButton(
                        onPressed: _busy ? null : () => _run(_submit),
                        child: const Text('Submit for review'),
                      ),
                      if (status == 'EXPIRED' && row?['closed'] != true)
                        TextButton(
                          onPressed: _busy ? null : () => _run(_closeUnpaid),
                          child: const Text('Close unpaid request'),
                        ),
                    ],
                    if (status == 'REVIEW_REQUIRED' ||
                        status == 'LATE_REVIEW') ...[
                      Text(
                        row?['late'] == true
                            ? 'Late proof received'
                            : 'Proof received',
                        style: theme.textTheme.titleLarge,
                      ),
                      const Text(
                        'Billing is checking the receiving ledger. Do not pay again. Return here to check your receipt.',
                      ),
                    ],
                    if (status == 'CANCELLED')
                      const Text(
                        'Proof rejected. Contact support with your request number. Do not pay again.',
                      ),
                    if (status == 'CAPTURED') ...[
                      Text(
                        'Payment verified',
                        style: theme.textTheme.titleLarge,
                      ),
                      Text('Receipt · ${row?["paid_at"]}'),
                      if (row?['current_tier'] == tier)
                        FilledButton(
                          onPressed: _busy
                              ? null
                              : () => _run(() async {
                                  await _refresh();
                                  if (mounted &&
                                      _current &&
                                      _receipt?['status'] == 'CAPTURED' &&
                                      _receipt?['current_tier'] == tier) {
                                    applySignupTier(
                                      widget.client.authService,
                                      widget.slug,
                                      tier,
                                      _receipt!,
                                    );
                                    Navigator.pop(context);
                                  }
                                }),
                          child: const Text('Continue'),
                        ),
                    ],
                    if (_busy) const LinearProgressIndicator(),
                    if (_error != null)
                      Semantics(
                        liveRegion: true,
                        child: Text(
                          _error!,
                          style: TextStyle(color: theme.colorScheme.error),
                        ),
                      ),
                    if (_reference != null) ...[
                      SelectableText(
                        'Request · $_reference',
                        style: theme.textTheme.bodySmall,
                      ),
                      TextButton(
                        onPressed: _busy ? null : () => _run(_refresh),
                        child: const Text('Check payment status'),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}
