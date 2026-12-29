"""Server-owned questionnaire and conservative strategy matching.

A match is a product access screen, not a guarantee of investment suitability.
Only V55 has an approved matching rule; new strategies fail closed until reviewed.
"""
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.views import APIView
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from apps.subscriptions.strategy_access import HasStrategyPlan
from common.utilities import success_response
from .strategy_models import StrategyDefinition, StrategyPreference

V55 = "v55-long"
VERSION = 3
MAX_MATCHES = 2
QUESTIONS = [
    {"id":"experience","title":"How much trading experience do you have?","options":[
        {"id":"new","label":"New to investing or trading"},
        {"id":"cash","label":"Experience with cash-equity intraday trading"},
        {"id":"derivatives","label":"Experience with intraday equities and derivatives"}]},
    {"id":"capital","title":"What capital can you comfortably set aside for trading?","options":[
        {"id":"limited","label":"Under INR 20,000"},
        {"id":"allocated","label":"INR 20,000 or more, separate from essential expenses"},
        {"id":"uncertain","label":"Not sure or funds needed for essentials"}]},
    {"id":"loss","title":"How do you feel about trading losses?","options":[
        {"id":"avoid","label":"I cannot afford to lose trading capital"},
        {"id":"uncertain","label":"I am not sure how much I can afford to lose"},
        {"id":"risk","label":"I understand losses can exceed planned risk; I can afford to lose the capital allocated"}]},
    {"id":"market","title":"Which markets do you understand and want to trade?","selection":"multiple","exclusive":["unsure"],"options":[
        {"id":"equity","label":"NSE cash equities"},
        {"id":"options","label":"Futures or options"},
        {"id":"unsure","label":"Unsure / learning"}]},
    {"id":"availability","title":"Can you monitor intraday trades during NSE market hours?","options":[
        {"id":"monitor","label":"Yes, including market open and exits"},
        {"id":"limited","label":"Only occasionally or after market hours"}]},
]


def v55_selected(user, org_id):
    pref = StrategyPreference.objects.filter(membership__user=user, membership__organization_id=org_id,
        membership__is_active=True).first()
    # Existing members retain their established access until they opt in.
    return pref is None or (pref.completed and V55 in pref.codes)


def validate_answers(answers):
    if not isinstance(answers, dict) or set(answers) != {q["id"] for q in QUESTIONS}:
        raise ValidationError("Answer every question before reviewing a match.")
    for q in QUESTIONS:
        value=answers[q["id"]]
        allowed={o["id"] for o in q["options"]}
        if q.get("selection") == "multiple":
            if not isinstance(value, list) or not value or any(not isinstance(v,str) or v not in allowed for v in value) or len(set(value)) != len(value):
                raise ValidationError("Invalid multiple-choice response.")
            if len(value) > 1 and set(value).intersection(q.get("exclusive", [])):
                raise ValidationError("An undecided answer cannot be combined with other choices.")
        elif not isinstance(value, str) or value not in allowed:
            raise ValidationError("Invalid questionnaire response.")
    return answers


def v55_match(member, answers):
    blockers = []
    if answers["experience"] not in ("cash", "derivatives"):
        blockers.append("Prior cash-equity intraday experience is required for this initial matching rule.")
    if answers["capital"] != "allocated":
        blockers.append("A separate trading allocation of at least INR 20,000 is required for this initial matching rule.")
    if answers["loss"] != "risk":
        blockers.append("The investor must understand loss risk and be able to afford losses.")
    if "equity" not in answers["market"]:
        blockers.append("No approved matching rule is available for that market preference.")
    if answers["availability"] != "monitor":
        blockers.append("V55 requires the ability to monitor entries and intraday exits.")
    explicit = StrategyDefinition.objects.filter(organization=member.organization, code=V55).first()
    if explicit and (not explicit.enabled or not explicit.assignments.filter(membership=member, enabled=True).exists()):
        blockers.append("V55 is not currently available to this membership.")
    if blockers:
        return {"code": None, "name": "No available match", "reasons": blockers}
    return {"code": V55, "name": "V55 Long", "score": 5, "reasons": [
        "Cash-equity intraday experience and market preference align.",
        "The stated trading allocation, loss understanding and availability meet the initial access screen."
    ]}


# Each future model must register an independently reviewed suitability rule.
# No strategy is admitted just because an administrator enabled its catalog row.
MATCH_RULES=(v55_match,)


def evaluate(member, answers):
    outcomes=[rule(member,answers) for rule in MATCH_RULES]
    candidates=[row for row in outcomes if row.get("code") and (
        row["code"]==V55 or StrategyDefinition.objects.filter(organization=member.organization,
            code=row["code"],enabled=True,assignments__membership=member,assignments__enabled=True).exists())]
    candidates.sort(key=lambda row:(-row["score"], row["code"]))
    unique={row["code"]:row for row in reversed(candidates)}
    matches=sorted(unique.values(),key=lambda row:(-row["score"],row["code"]))[:MAX_MATCHES]
    if not matches:
        reasons=list(dict.fromkeys(reason for row in outcomes for reason in row.get("reasons",[])))
        return {"code":None,"name":"No available match","reasons":reasons,"matches":[]}
    return {**matches[0],"matches":matches}


def state(member):
    pref = StrategyPreference.objects.filter(membership=member).first()
    selected = pref.codes[:MAX_MATCHES] if pref and pref.completed else []
    names=dict(StrategyDefinition.objects.filter(organization=member.organization,code__in=selected).values_list("code","name"))
    names[V55]="V55 Long"
    return {"questions": QUESTIONS, "questionnaire_version": VERSION, "selected": selected,
        "selected_name": " / ".join(names.get(code,code) for code in selected) or None,
        "completed": bool(pref and pref.completed), "max_selections": MAX_MATCHES,
        "legacy_access": pref is None, "broker_required": broker_required(member)}


def pending(member):
    return StrategyPreference.objects.filter(membership=member, completed=False).exists()


def broker_required(member):
    """Only incomplete first-time onboarding requires a usable same-tenant broker."""
    if not pending(member):
        return False
    return not usable_broker_accounts(
        user_id=member.user_id, organization_id=member.organization_id,
    ).exists()


def usable_broker_accounts(*, user_id, organization_id):
    """Exact same-user, same-tenant live-connection predicate for onboarding."""
    from apps.brokers.models import Broker, UserBrokerAccount

    return UserBrokerAccount.objects.filter(
        user_id=user_id, organization_id=organization_id,
        status=UserBrokerAccount.Status.CONNECTED, is_connected=True, broker__is_active=True,
    ).exclude(broker__broker_code__iexact="MOCK").exclude(broker__connection_mode=Broker.ConnectionMode.DEMO).filter(
        Q(token_expiry__isnull=True) | Q(token_expiry__gt=timezone.now())
    )


def response(data):
    result=success_response(data=data)
    result["Cache-Control"]="private, no-store"
    return result


STRATEGY_PREFERENCES = schema.success("StrategyPreferences",
    questions=serializers.ListField(child=serializers.DictField()),
    questionnaire_version=serializers.IntegerField(),
    selected=serializers.ListField(child=serializers.CharField()),
    selected_name=serializers.CharField(allow_null=True),
    completed=serializers.BooleanField(),
    max_selections=serializers.IntegerField(),
    legacy_access=serializers.BooleanField(),
    broker_required=serializers.BooleanField(),
    match=serializers.DictField(required=False))


class StrategyPreferences(APIView):
    permission_classes = [IsVerifiedUser, HasStrategyPlan]

    def member(self, request):
        org = resolve_request_organization(request, required=True)
        member = OrganizationMembership.objects.filter(organization=org, organization__is_active=True,
            user=request.user, is_active=True).first()
        if not member or member.signup_plan == OrganizationMembership.SignupPlan.PENDING:
            raise PermissionDenied("Complete your organization and plan setup first.")
        return member

    @extend_schema(
        responses={200: STRATEGY_PREFERENCES},
    )
    def get(self, request):
        return response(state(self.member(request)))

    @extend_schema(
        request=inline_serializer(name="StrategyAnswers", fields={
            "action": serializers.CharField(),
            "questionnaire_version": serializers.IntegerField(),
            "answers": serializers.DictField(),
            "selected_codes": serializers.ListField(child=serializers.CharField(), required=False),
            "match_code": serializers.CharField(allow_null=True, required=False),
        }),
        responses={200: STRATEGY_PREFERENCES},
    )
    @transaction.atomic
    def post(self, request):
        member = OrganizationMembership.objects.select_for_update().get(pk=self.member(request).pk)
        if broker_required(member):
            raise PermissionDenied("Connect a broker in this organization before completing strategy onboarding.")
        data=request.data
        if not isinstance(data, dict) or data.get("action") not in ("preview","confirm"):
            raise ValidationError("Complete the questionnaire and review the match first.")
        if data.get("questionnaire_version") != VERSION:
            raise ValidationError("The questionnaire changed. Reload and review it again.")
        answers=validate_answers(data.get("answers"))
        match=evaluate(member, answers)
        if data["action"] == "preview":
            return response({**state(member), "match": match})
        allowed={item["code"] for item in match["matches"]}
        # Legacy UI is safe only for a single returned candidate.
        if "selected_codes" in data:
            chosen=data["selected_codes"]
        elif len(allowed)<=1 and "match_code" in data and data["match_code"]==match["code"]:
            chosen=[data["match_code"]] if data["match_code"] else []
        else:
            raise ValidationError("Your match changed. Review the questionnaire result again.")
        if (not isinstance(chosen,list) or len(chosen)>MAX_MATCHES
                or any(not isinstance(code,str) or code not in allowed for code in chosen)
                or len(set(chosen)) != len(chosen)):
            raise ValidationError("Select at most two of your current eligible matches.")
        pref, _=StrategyPreference.objects.get_or_create(membership=member,
            defaults={"codes": [], "completed": False})
        record={"version":VERSION, "answers":answers, "match":match,"selected_codes":chosen}
        if not pref.initial_answers:
            pref.initial_answers=record
        pref.answers=record
        pref.codes=chosen
        pref.completed=True
        pref.save(update_fields=["initial_answers","answers","codes","completed","updated_at"])
        return response(state(member))
