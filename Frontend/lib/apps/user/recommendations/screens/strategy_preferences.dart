import 'package:material_ui/material_ui.dart';

/// Question text, options, matching, and saved answers all come from Django.
/// This widget holds only the in-progress, unsaved form in memory.
class StrategyPreferencesPicker extends StatefulWidget {
  const StrategyPreferencesPicker({
    super.key,
    required this.load,
    required this.save,
    required this.onSaved,
    this.onAlreadyCompleted,
    this.immersive = true,
    this.forceRetake = false,
    this.onExit,
    this.exitLabel = "Close",
    this.organizationName,
  });
  final Future<Map<String, dynamic>> Function() load;
  final Future<Map<String, dynamic>> Function(Map<String, dynamic>) save;
  final VoidCallback onSaved;
  final VoidCallback? onAlreadyCompleted;
  final bool immersive, forceRetake;
  final VoidCallback? onExit;
  final String exitLabel;
  final String? organizationName;

  @override
  State<StrategyPreferencesPicker> createState() =>
      _StrategyPreferencesPickerState();
}

class _StrategyPreferencesPickerState extends State<StrategyPreferencesPicker> {
  Map<String, dynamic>? data;
  Map<String, dynamic>? match;
  final selectedCodes = <String>{};
  List<Map> get matchedStrategies {
    if (match == null) return [];
    final rows = match!['matches'];
    if (rows is List) return rows.whereType<Map>().take(2).toList();
    return match!['code'] == null ? [] : [match!];
  }

  final answers = <String, dynamic>{};
  int step = 0;
  final _pageScroll = ScrollController();

  @override
  void dispose() {
    _pageScroll.dispose();
    super.dispose();
  }

  void _scrollTop() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _pageScroll.hasClients) _pageScroll.jumpTo(0);
    });
  }

  void _goTo(int value) {
    setState(() => step = value);
    _scrollTop();
  }

  bool loading = true, editing = false, saving = false, failed = false;
  bool get _brokerRequired => data?['broker_required'] == true;

  @override
  void initState() {
    super.initState();
    fetch(retake: widget.forceRetake);
  }

  List<Map> get questions =>
      (data?['questions'] as List? ?? []).whereType<Map>().toList();

  Future<void> fetch({bool retake = false}) async {
    setState(() {
      loading = true;
      failed = false;
    });
    try {
      final value = await widget.load();
      if (!mounted) return;
      if ((value['questions'] as List?)?.isNotEmpty != true)
        throw StateError('No questionnaire');
      setState(() {
        data = value;
        match = null;
        step = 0;
        answers.clear();
        editing = retake || value['completed'] != true;
      });
      if (!editing && !retake) widget.onAlreadyCompleted?.call();
    } catch (_) {
      if (mounted) setState(() => failed = true);
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> submit({required bool confirm}) async {
    if (_brokerRequired || saving || answers.length != questions.length) return;
    setState(() {
      saving = true;
      failed = false;
    });
    try {
      final value = await widget.save({
        'action': confirm ? 'confirm' : 'preview',
        'questionnaire_version': data!['questionnaire_version'],
        'answers': Map<String, dynamic>.of(answers),
        if (confirm) 'selected_codes': selectedCodes.toList(),
        if (confirm)
          'match_code': selectedCodes.length == 1 ? selectedCodes.single : null,
      });
      if (!mounted) return;
      if (confirm) {
        if (value['completed'] != true)
          throw StateError('Confirmation missing');
        setState(() {
          data = value;
          editing = false;
          match = null;
        });
        widget.onSaved();
      } else {
        final result = value['match'];
        if (result is! Map) throw StateError('Match missing');
        setState(() {
          match = Map<String, dynamic>.from(result);
          selectedCodes.clear();
          selectedCodes.addAll(
            matchedStrategies.map((item) => item['code'].toString()),
          );
        });
        _scrollTop();
      }
    } catch (_) {
      if (mounted)
        setState(() {
          failed = true;
          if (confirm) match = null;
        });
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  static const _background = Color(0xff1e1f22);
  static const _panel = Color(0xff2b2d31);
  static const _card = Color(0xff35373c);
  static const _ink = Color(0xfff2f3f5);
  static const _muted = Color(0xffb5bac1);
  static const _accent = Color(0xff5865f2);

  Duration _duration(BuildContext context) =>
      MediaQuery.of(context).disableAnimations
      ? Duration.zero
      : const Duration(milliseconds: 240);

  Future<void> _openFlow() async {
    if (_brokerRequired) return;
    final saved = await Navigator.of(context).push<bool>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (routeContext) => Scaffold(
          backgroundColor: _background,
          body: SafeArea(
            child: StrategyPreferencesPicker(
              organizationName: widget.organizationName,
              load: widget.load,
              save: widget.save,
              forceRetake: true,
              onSaved: () => Navigator.of(routeContext).pop(true),
              onExit: () => Navigator.of(routeContext).pop(false),
            ),
          ),
        ),
      ),
    );
    if (mounted && saved == true) {
      widget.onSaved();
      await fetch();
    }
  }

  Widget _brokerSetupRequired(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Strategy setup pending',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 10),
          const Text(
            'Connect and authorize a supported broker in Connected Brokers before starting your strategy questionnaire.',
          ),
          TextButton(
            onPressed: () => fetch(),
            child: const Text('Check broker status'),
          ),
        ],
      ),
    ),
  );

  Widget _embedded(BuildContext context) {
    final theme = Theme.of(context);
    if (loading) return const LinearProgressIndicator();
    if (data == null || questions.isEmpty) {
      return TextButton(
        onPressed: () => fetch(),
        child: const Text('Retry strategy onboarding'),
      );
    }
    if (_brokerRequired) return _brokerSetupRequired(context);
    final complete = data!['completed'] == true;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final info = Row(
              children: [
                Container(
                  width: 48,
                  height: 48,
                  decoration: BoxDecoration(
                    color: _accent.withAlpha(30),
                    borderRadius: BorderRadius.circular(14),
                  ),
                  child: const Icon(Icons.tune_rounded, color: _accent),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        complete ? 'Your strategy' : 'Find your strategy',
                        style: theme.textTheme.titleMedium,
                      ),
                      Text(
                        complete
                            ? data!['selected_name']?.toString() ??
                                  'No strategy assigned'
                            : 'Personalize your signal access',
                        style: theme.textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
              ],
            );
            final action = FilledButton.icon(
              onPressed: _openFlow,
              icon: Icon(
                complete ? Icons.edit_outlined : Icons.arrow_forward_rounded,
              ),
              label: Text(
                complete ? 'Retake questionnaire' : 'Start onboarding',
                textAlign: TextAlign.center,
              ),
            );
            if (constraints.maxWidth < 700) {
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [info, const SizedBox(height: 14), action],
              );
            }
            return Row(
              children: [
                Expanded(child: info),
                const SizedBox(width: 18),
                action,
              ],
            );
          },
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (!widget.immersive) return _embedded(context);
    final duration = _duration(context);
    return LayoutBuilder(
      builder: (context, constraints) {
        final compact = constraints.maxWidth < 600;
        final header = Padding(
          padding: EdgeInsets.fromLTRB(
            compact ? 20 : 38,
            18,
            compact ? 20 : 38,
            10,
          ),
          child: Row(
            children: [
              Container(
                width: 38,
                height: 38,
                decoration: BoxDecoration(
                  color: _accent,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Icon(
                  Icons.insights_rounded,
                  size: 23,
                  color: Colors.white,
                ),
              ),
              const SizedBox(width: 11),
              Expanded(
                child: Text(
                  widget.organizationName ?? 'Strategy preferences',
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 13,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 1.3,
                  ),
                ),
              ),
              if (widget.onExit != null)
                TextButton.icon(
                  onPressed: saving ? null : widget.onExit,
                  style: TextButton.styleFrom(foregroundColor: _muted),
                  icon: const Icon(Icons.close_rounded, size: 20),
                  label: Text(widget.exitLabel),
                ),
            ],
          ),
        );
        final ready = !loading && data != null && questions.isNotEmpty;
        final content = _brokerRequired && !loading
            ? _brokerSetupRequired(context)
            : !ready
            ? loading
                  ? const Padding(
                      padding: EdgeInsets.all(60),
                      child: Center(
                        child: CircularProgressIndicator(color: _accent),
                      ),
                    )
                  : Center(
                      child: TextButton(
                        onPressed: () => fetch(retake: widget.forceRetake),
                        child: const Text('Retry strategy onboarding'),
                      ),
                    )
            : Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 740),
                  child: Padding(
                    padding: EdgeInsets.fromLTRB(
                      compact ? 16 : 32,
                      compact ? 12 : 22,
                      compact ? 16 : 32,
                      10,
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (editing) ...[
                          _progress(duration),
                          const SizedBox(height: 22),
                        ],
                        AnimatedSwitcher(
                          duration: duration,
                          switchInCurve: Curves.easeOutCubic,
                          switchOutCurve: Curves.easeInCubic,
                          transitionBuilder: (child, animation) =>
                              FadeTransition(
                                opacity: animation,
                                child: SlideTransition(
                                  position: Tween<Offset>(
                                    begin: const Offset(0.035, 0.045),
                                    end: Offset.zero,
                                  ).animate(animation),
                                  child: child,
                                ),
                              ),
                          child: KeyedSubtree(
                            key: ValueKey(
                              !editing
                                  ? 'complete'
                                  : match != null
                                  ? 'match'
                                  : 'question-$step',
                            ),
                            child: !editing
                                ? _finished()
                                : match != null
                                ? _result(compact)
                                : _question(compact, duration),
                          ),
                        ),
                        if (failed)
                          const Padding(
                            padding: EdgeInsets.only(top: 14),
                            child: Text(
                              'Unable to complete the request. Please try again.',
                              style: TextStyle(color: Color(0xfffa777c)),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              );
        final footer = Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 740),
            child: Padding(
              padding: EdgeInsets.fromLTRB(
                compact ? 16 : 32,
                12,
                compact ? 16 : 32,
                16,
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (ready && editing) _actions(),
                  const SizedBox(height: 12),
                  const Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(Icons.lock_outline_rounded, color: _muted, size: 14),
                      SizedBox(width: 6),
                      Flexible(
                        child: Text(
                          'Your responses are saved privately to your account.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: _muted, fontSize: 12),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        );
        return DecoratedBox(
          decoration: const BoxDecoration(
            color: _background,
            gradient: RadialGradient(
              center: Alignment(0, -0.8),
              radius: 1.2,
              colors: [Color(0xff292a40), _background],
              stops: [0, 0.85],
            ),
          ),
          child: constraints.hasBoundedHeight
              ? Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    header,
                    const Divider(color: Color(0xff34363d), height: 1),
                    Expanded(
                      child: SingleChildScrollView(
                        controller: _pageScroll,
                        child: content,
                      ),
                    ),
                    DecoratedBox(
                      decoration: const BoxDecoration(
                        color: _background,
                        border: Border(
                          top: BorderSide(color: Color(0xff34363d)),
                        ),
                      ),
                      child: footer,
                    ),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [header, content, footer],
                ),
        );
      },
    );
  }

  Widget _actions() {
    if (match != null) {
      return _navigation(
        back: saving
            ? null
            : () {
                setState(() {
                  match = null;
                  step = 0;
                });
                _scrollTop();
              },
        label: saving
            ? 'Saving...'
            : selectedCodes.isEmpty
            ? 'Continue without a strategy'
            : selectedCodes.length == 1
            ? 'Confirm my match'
            : 'Confirm my matches',
        next: saving ? null : () => submit(confirm: true),
      );
    }
    final id = questions[step]['id'].toString();
    return _navigation(
      back: step == 0 || saving ? null : () => _goTo(step - 1),
      label: saving
          ? 'Checking...'
          : step + 1 == questions.length
          ? 'Find my match'
          : 'Next',
      next: saving || !answers.containsKey(id)
          ? null
          : () {
              if (step + 1 < questions.length) {
                _goTo(step + 1);
              } else {
                submit(confirm: false);
              }
            },
    );
  }

  Widget _progress(Duration duration) {
    final count = questions.length + 1;
    final current = match == null ? step : questions.length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const Expanded(
              child: Text(
                'PERSONALIZE YOUR EXPERIENCE',
                style: TextStyle(
                  color: _muted,
                  fontWeight: FontWeight.w700,
                  fontSize: 11,
                  letterSpacing: 1.2,
                ),
              ),
            ),
            const SizedBox(width: 10),
            Text(
              '${current + 1} of $count',
              style: const TextStyle(
                color: _muted,
                fontSize: 12,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            for (var i = 0; i < count; i++)
              Expanded(
                child: AnimatedContainer(
                  duration: duration,
                  margin: EdgeInsets.only(right: i == count - 1 ? 0 : 6),
                  height: 5,
                  decoration: BoxDecoration(
                    color: i <= current ? _accent : const Color(0xff42444c),
                    borderRadius: BorderRadius.circular(4),
                  ),
                ),
              ),
          ],
        ),
      ],
    );
  }

  Widget _question(bool compact, Duration duration) {
    final q = questions[step];
    final id = q['id'].toString();
    final options = (q['options'] as List).whereType<Map>().toList();
    final multiple = q['selection'] == 'multiple';
    final exclusive = (q['exclusive'] as List? ?? [])
        .whereType<String>()
        .toSet();
    bool isSelected(String value) => multiple
        ? (answers[id] as List? ?? []).contains(value)
        : answers[id] == value;
    void choose(String value) {
      setState(() {
        if (!multiple) {
          answers[id] = value;
          return;
        }
        final picked = (answers[id] as List? ?? []).whereType<String>().toSet();
        if (picked.remove(value)) {
          if (picked.isEmpty) {
            answers.remove(id);
          } else {
            answers[id] = picked.toList();
          }
          return;
        }
        if (exclusive.contains(value)) {
          picked.clear();
        } else {
          picked.removeAll(exclusive);
        }
        picked.add(value);
        answers[id] = picked.toList();
      });
    }

    const icons = [
      Icons.auto_graph_rounded,
      Icons.account_balance_wallet_outlined,
      Icons.shield_outlined,
      Icons.candlestick_chart_rounded,
      Icons.schedule_rounded,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Center(child: _hero(icons[step % icons.length])),
        const SizedBox(height: 16),
        const Text(
          'Find your strategy',
          textAlign: TextAlign.center,
          style: TextStyle(
            color: _muted,
            fontSize: 14,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 10),
        Text(
          q['title'].toString(),
          textAlign: TextAlign.center,
          style: TextStyle(
            color: _ink,
            fontSize: compact ? 27 : 34,
            height: 1.15,
            fontWeight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 10),
        Text(
          multiple
              ? 'Select all that apply.'
              : 'Select the answer that best describes you.',
          textAlign: TextAlign.center,
          style: const TextStyle(color: _muted, fontSize: 14, height: 1.4),
        ),
        SizedBox(height: compact ? 22 : 32),
        for (var i = 0; i < options.length; i++) ...[
          _choice(
            options[i],
            selected: isSelected(options[i]['id'].toString()),
            multiple: multiple,
            index: i,
            duration: duration,
            onTap: saving ? null : () => choose(options[i]['id'].toString()),
          ),
          const SizedBox(height: 10),
        ],
        const SizedBox(height: 14),
      ],
    );
  }

  Widget _hero(IconData icon) => Stack(
    alignment: Alignment.center,
    children: [
      Container(
        width: 94,
        height: 94,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: _accent.withAlpha(20),
        ),
      ),
      Transform.rotate(
        angle: -0.14,
        child: Container(
          width: 70,
          height: 70,
          decoration: BoxDecoration(
            color: _accent.withAlpha(65),
            borderRadius: BorderRadius.circular(18),
          ),
        ),
      ),
      Container(
        width: 64,
        height: 64,
        decoration: BoxDecoration(
          gradient: const LinearGradient(colors: [_accent, Color(0xff858bff)]),
          borderRadius: BorderRadius.circular(18),
        ),
        child: Icon(icon, size: 34, color: Colors.white),
      ),
      const Positioned(
        right: 1,
        top: 5,
        child: Icon(Icons.auto_awesome, size: 19, color: Color(0xffc2c5ff)),
      ),
    ],
  );

  Widget _choice(
    Map option, {
    required bool selected,
    bool multiple = false,
    required int index,
    required Duration duration,
    required VoidCallback? onTap,
  }) {
    return Semantics(
      selected: selected,
      button: true,
      child: AnimatedContainer(
        duration: duration,
        curve: Curves.easeOut,
        decoration: BoxDecoration(
          color: selected ? const Color(0xff35395a) : _card,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(
            color: selected ? _accent : const Color(0xff42454c),
            width: 2,
          ),
        ),
        child: Material(
          color: Colors.transparent,
          child: InkWell(
            onTap: onTap,
            borderRadius: BorderRadius.circular(10),
            hoverColor: Colors.white.withAlpha(10),
            focusColor: _accent.withAlpha(45),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 18),
              child: Row(
                children: [
                  AnimatedContainer(
                    duration: duration,
                    height: 38,
                    width: 38,
                    decoration: BoxDecoration(
                      color: selected ? _accent : const Color(0xff464950),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    alignment: Alignment.center,
                    child: Text(
                      String.fromCharCode(65 + index),
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 15,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Text(
                      option['label'].toString(),
                      style: const TextStyle(
                        color: _ink,
                        fontSize: 15,
                        height: 1.35,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  AnimatedSwitcher(
                    duration: duration,
                    child: Icon(
                      selected
                          ? Icons.check_circle_rounded
                          : Icons.radio_button_unchecked_rounded,
                      key: ValueKey(selected),
                      color: selected ? const Color(0xffa4aaff) : _muted,
                      size: 24,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _navigation({
    VoidCallback? back,
    required String label,
    required VoidCallback? next,
  }) => LayoutBuilder(
    builder: (context, constraints) {
      final primary = FilledButton(
        onPressed: next,
        style: FilledButton.styleFrom(
          backgroundColor: _accent,
          foregroundColor: Colors.white,
          disabledBackgroundColor: const Color(0xff42455d),
          disabledForegroundColor: _muted,
          minimumSize: const Size(148, 48),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(9)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: Text(
                label,
                textAlign: TextAlign.center,
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
            const SizedBox(width: 8),
            const Icon(Icons.arrow_forward_rounded, size: 19),
          ],
        ),
      );
      final previous = TextButton.icon(
        onPressed: back,
        icon: const Icon(Icons.arrow_back_rounded, size: 19),
        label: const Text('Back'),
        style: TextButton.styleFrom(foregroundColor: _ink),
      );
      if (constraints.maxWidth < 440) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [primary, if (back != null) previous],
        );
      }
      return Row(
        children: [
          if (back != null) previous,
          const Spacer(),
          Flexible(child: primary),
        ],
      );
    },
  );

  Widget _result(bool compact) {
    final matches = matchedStrategies;
    final found = matches.isNotEmpty;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Center(
          child: _hero(
            found ? Icons.check_rounded : Icons.info_outline_rounded,
          ),
        ),
        const SizedBox(height: 16),
        Text(
          found
              ? (matches.length == 1
                    ? 'Meet your strategy'
                    : 'Meet your strategies')
              : 'No suitable strategy right now',
          textAlign: TextAlign.center,
          style: TextStyle(
            color: _ink,
            fontSize: compact ? 27 : 34,
            height: 1.15,
            fontWeight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 12),
        if (found)
          const Text(
            'Select up to two of your matched strategies. You may choose fewer.',
            textAlign: TextAlign.center,
            style: TextStyle(color: _muted, fontSize: 14),
          ),
        const SizedBox(height: 12),
        for (final item in found ? matches : [match!])
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: _matchCard(item, found),
          ),
        const Text(
          'This is a rule-based access match, not a guarantee of suitability or returns.',
          textAlign: TextAlign.center,
          style: TextStyle(color: _muted, fontSize: 12, height: 1.4),
        ),
        const SizedBox(height: 14),
      ],
    );
  }

  Widget _matchCard(Map item, bool found) {
    final code = item['code']?.toString();
    final chosen = found && selectedCodes.contains(code);
    return Container(
      decoration: BoxDecoration(
        color: chosen ? const Color(0xff35395a) : _panel,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: chosen ? _accent : const Color(0xff42454c)),
      ),
      padding: const EdgeInsets.all(18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (found)
            Material(
              color: Colors.transparent,
              child: CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                activeColor: _accent,
                checkColor: Colors.white,
                value: chosen,
                onChanged: saving
                    ? null
                    : (value) => setState(() {
                        if (value == true && selectedCodes.length < 2)
                          selectedCodes.add(code!);
                        else
                          selectedCodes.remove(code);
                      }),
                title: Text(
                  item['name'].toString(),
                  style: const TextStyle(
                    color: _ink,
                    fontSize: 22,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            )
          else
            Text(
              item['name'].toString(),
              style: const TextStyle(
                color: _ink,
                fontSize: 22,
                fontWeight: FontWeight.w800,
              ),
            ),
          const SizedBox(height: 10),
          for (final reason in (item['reasons'] as List? ?? []))
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    found ? Icons.check_circle_outline : Icons.info_outline,
                    color: found ? const Color(0xffa4aaff) : _muted,
                    size: 20,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      reason.toString(),
                      style: const TextStyle(
                        color: _ink,
                        height: 1.45,
                        fontSize: 14,
                      ),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _finished() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Center(child: _hero(Icons.check_rounded)),
      const SizedBox(height: 20),
      const Text(
        'Your strategy',
        textAlign: TextAlign.center,
        style: TextStyle(
          color: _ink,
          fontSize: 30,
          fontWeight: FontWeight.w800,
        ),
      ),
      const SizedBox(height: 10),
      Text(
        data!['selected_name']?.toString() ?? 'No strategy assigned',
        textAlign: TextAlign.center,
        style: const TextStyle(color: _muted, fontSize: 18),
      ),
      const SizedBox(height: 20),
      Center(
        child: TextButton(
          onPressed: () => fetch(retake: true),
          style: TextButton.styleFrom(foregroundColor: const Color(0xffa4aaff)),
          child: const Text('Retake questionnaire'),
        ),
      ),
    ],
  );
}
