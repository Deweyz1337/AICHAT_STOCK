from __future__ import annotations
import copy, hashlib, importlib.util, json, sys, unicodedata
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping
from ai_chat.domain.contracts import Answer, EvidenceReceipt
ROOT=Path(r"D:\VSCode\AICHAT_STOCK")
BASE=ROOT/"output/r3_g2_ui_20261008/full_runtime_enable001/tc07_mml_current_chat_product_candidate002"
PRODUCT=BASE/"data/tc07_mml_underwriter_current_chat_manifest001.json"
PRODUCT_SHA="923f04ad76b282b86c308f2726a7befe093c762b34de8e9923ae94ee357abcfc"
AUTH=ROOT/"output/r3_g2_ui_20261007/full_runtime_enable001/root_tc07_one_sqlite_stage_contract_authorization001.json"
AUTH_SHA="6cf14d2c675544741ff67c9ec9a88171bfe52c7f5522cb04de6864c86befe35c"
DATA_DIR=ROOT/"output/r3_g2_ui_20261007/full_runtime_enable001/tc07_mml_underwriter_chat_candidate001"
DATA_MANIFEST=DATA_DIR/"data/candidate_tc07_mml_best_efforts_underwriter_chat_manifest001.json"
DATA_SHA="78a7884dbef166f7d40eaf39d0e53bb9f4c0bfcdb845d7359bb5a68257579ce1"
DATA_ADAPTER=ROOT/"output/r3_g2_ui_20261006/full_runtime_enable001/tc07_mml_underwriter_chat_adapter_candidate001/tc07_mml_underwriter_paired_receipt_adapter001.py"
DATA_ADAPTER_SHA="b5cb40415746e9cd7c9e47c0eca26db0d90af1bd32a2c96297b1782cea33dc21"
DATA_HELPER=DATA_DIR/"helper/tc07_mml_underwriter_chat_contract001.py"
DATA_HELPER_SHA="91dd1aedb5d918e609b3c6e7a9e17bc41dbd5b4c6870528f91a0212ec9cea2e2"
DATA_REVIEW=DATA_DIR/"root_independent_data_helper_review001.json"
DATA_REVIEW_SHA="416f94ddd80e483a957512cf71418f33318f4bc22175c5f9f1e84ed13c90d922"
SEMANTIC=ROOT/"output/r3_g2_ui_20261008/full_runtime_enable001/tc07_mml_source_correct_semantic_candidate001/tc07_source_correct_semantic_contract001.py"
SEMANTIC_SHA="982b0200bc76a31e9293f4946fb1fde0ca2be3d1aa15e9e0c89085ea4a15bba7"
CONCEPT_ID="g2_tc07_mml_named_best_efforts_underwriter"
OBLIGATION_ID="tc07-source-underwriter-1"
TEXT="Theo thông báo chào bán trái phiếu ra công chúng của Công Ty Cổ Phần Masan MEATLife, tổ chức nào được nêu là tổ chức bảo lãnh phát hành theo phương thức cố gắng tối đa cho Trái Phiếu MMLB2126001?"
_HTTP_PAYLOAD_KEYS=frozenset({"text","ticker","known_as_of","capability_id","locale","idempotency_key","conversation_id"})
class TC07ContractError(ValueError): pass
def _need(ok, code):
    if not ok: raise TC07ContractError(code)
def _sha(raw): return hashlib.sha256(raw).hexdigest()
def _json(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def _copy(value): return json.loads(_json(value).decode())
def _same_typed_value(left, right):
    """Compare a loaded pinned profile without erasing bytes or container types."""
    if type(left) is not type(right):
        return False
    if isinstance(left, Mapping):
        return (len(left) == len(right)
                and all(key in right and _same_typed_value(value, right[key])
                        for key, value in left.items()))
    if isinstance(left, (list, tuple)):
        return len(left) == len(right) and all(
            _same_typed_value(a, b) for a, b in zip(left, right)
        )
    if isinstance(left, (bytes, bytearray)):
        return bytes(left) == bytes(right)
    return left == right
def _norm(value): return " ".join(unicodedata.normalize("NFKC",str(value or "")).casefold().split())
def _read(path,sha,label):
    raw=Path(path).read_bytes(); _need(_sha(raw)==sha,label+"_pin_mismatch")
    obj=json.loads(raw.decode("utf-8")); _need(isinstance(obj,dict),label+"_not_object"); return obj
def _module(path,sha,name):
    raw=Path(path).read_bytes(); _need(_sha(raw)==sha,name+"_pin_mismatch")
    mod=sys.modules.get(name)
    if mod is None:
        spec=importlib.util.spec_from_file_location(name,path); _need(spec and spec.loader,name+"_load_failed")
        mod=importlib.util.module_from_spec(spec); sys.modules[name]=mod; spec.loader.exec_module(mod)
    return mod
def _registry():
    from ai_chat.infrastructure.g2_ui_manifest_registry import approved_chat_unit_rules_for_code
    matches=[r for r in approved_chat_unit_rules_for_code(business_code="TC07") if isinstance(r,dict) and r.get("g2_tc07_mml_underwriter_chat") is True]
    _need(len(matches)==1,"tc07_registry_missing_or_ambiguous"); return matches[0]
def load_registered_profile():
    manifest=_read(PRODUCT,PRODUCT_SHA,"tc07_product")
    auth=_read(AUTH,AUTH_SHA,"tc07_auth")
    _need(auth.get("schema")=="g2-root-tc07-one-bounded-sqlite-stage-contract-authorization/v1" and auth.get("status")=="AUTHORIZED_SCOPED_PRODUCT_IMPLEMENTATION_AND_ONE_PENDING_ENVELOPE_AFTER_ROOT_EXACT_REVIEW","tc07_auth_invalid")
    _need(auth.get("source_ticker")=="MML" and auth.get("native_query_ticker")=="MML" and auth.get("source_document_partition_is_role_entity_alias") is False,"tc07_document_filter_semantics_invalid")
    _need(auth.get("source_reporting_scope")=="unknown" and auth.get("source_native_artifact_change_authorized") is False and auth.get("general_schema_or_migration_authorized") is False,"tc07_scope_expanded")
    _need(manifest.get("current_chat_accepted") is False and manifest.get("staging_authorized") is False and manifest.get("registry_approved") is False,"tc07_enabled_before_root_gate")
    _need(manifest.get("storage_partition")==auth.get("storage_partition") and manifest.get("ticker")=="TC07" and manifest.get("source_ticker")=="MML" and manifest.get("native_ticker") is None and manifest.get("native_query_ticker")=="MML","tc07_storage_ticker_semantics_changed")
    _need(manifest.get("source_reporting_scope")=="unknown" and manifest.get("source_authority_status")=="NOT_VERIFIED" and manifest.get("factual_authority_verified") is False and manifest.get("human_direct_fact_approval") is False and manifest.get("coverage_status")=="partial" and manifest.get("complete_source_coverage") is False,"tc07_authority_or_coverage_promoted")
    for k in ("period_end","observed_as_of","source_known_as_of","official_known_as_of","publication_at","valid_from","valid_to"):
        _need(k in manifest and manifest[k] is None,"tc07_clock_promoted_"+k)
    rule=_registry()
    _need(rule.get("manifest_path")==str(PRODUCT) and rule.get("sha256")==PRODUCT_SHA and rule.get("ticker")=="TC07" and rule.get("source_ticker")=="MML" and rule.get("native_ticker") is None and rule.get("native_query_ticker")=="MML","tc07_registry_rule_changed")
    adapter=_module(DATA_ADAPTER,DATA_ADAPTER_SHA,"tc07_paired_adapter_pinned")
    profile=adapter.load_verified_profile()
    _need(profile.get("manifest_sha256")==DATA_SHA,"tc07_data_profile_changed")
    base=profile["manifest"]
    _need(manifest.get("approved_native_query")==base.get("approved_native_query")==manifest.get("queries",[None])[0],"tc07_native_query_changed")
    _need(manifest.get("source_projection",{}).get("canonical_raw_sha256")==base.get("source_projection",{}).get("canonical_raw_sha256"),"tc07_source_canonical_pin_changed")
    canonical=profile["artifacts"]["source_canonical"]
    _need(len(canonical.get("documents",[]))==1 and canonical["documents"][0].get("ticker")=="MML","tc07_source_document_ticker_changed")
    assertion=canonical.get("assertions",[{}])[0]
    _need(len(canonical.get("assertions",[]))==1 and assertion.get("predicate")=="UNDERWRITES_ISSUANCE" and assertion.get("ticker") in (None,"") and assertion.get("native_ticker") in (None,""),"tc07_role_assertion_identity_changed")
    return manifest,{"rule":rule,"auth":auth,"adapter":adapter,"data_profile":profile,"manifest_sha256":PRODUCT_SHA,"stage_auth_sha256":AUTH_SHA}
def validate_original_caller(raw_request:Mapping[str,Any],prior_context=None):
    _need(isinstance(raw_request,Mapping),"tc07_request_missing")
    manifest,support=load_registered_profile()
    allowed={"text","ticker","known_as_of","capability_id","requested_tickers","tickers","locale","idempotency_key","conversation_id"}
    _need(set(raw_request).issubset(allowed),"tc07_extra_selector")
    _need(isinstance(raw_request.get("text"),str) and _norm(raw_request["text"])==_norm(manifest["caller_contract"]["approved_text"]),"tc07_question_mismatch")
    _need(raw_request.get("ticker") in (None,"","MML"),"tc07_ticker_not_document_filter")
    _need(raw_request.get("known_as_of") in (None,"") and raw_request.get("capability_id") in (None,""),"tc07_cutoff_or_capability_added")
    _need(raw_request.get("requested_tickers") in (None,"",(),[]) and raw_request.get("tickers") in (None,"",(),[]),"tc07_party_selector_added")
    _need(prior_context in (None,{}),"tc07_context_selector_added")
    return {"query":manifest["approved_native_query"],"manifest":manifest,"support":support}

def is_tc07_candidate_text(value: Any) -> bool:
    """Identify only the locked Source question before the HTTP view drops fields."""
    if not isinstance(value, str):
        return False
    try:
        manifest, _support = load_registered_profile()
        approved = manifest["caller_contract"]["approved_text"]
    except Exception:
        # Keep recognizing this exact question if a pinned dependency is
        # unavailable so the view can fail closed instead of losing selectors.
        approved = TEXT
    return _norm(value) == _norm(approved)

def validate_http_payload(
    payload: Mapping[str, Any], *, header_idempotency_key: Any = None,
    header_locale: Any = None,
) -> bool | None:
    """Close the raw browser payload before create_turn_view builds TurnRequest.

    ``None`` means another question. ``False`` means this exact TC07 caller
    carried a selector or malformed value that the view would otherwise drop.
    """
    if not isinstance(payload, Mapping) or not is_tc07_candidate_text(payload.get("text")):
        return None
    try:
        manifest, _support = load_registered_profile()
        approved = manifest["caller_contract"]["approved_text"]
        _need(type(payload.get("text")) is str and _norm(payload["text"]) == _norm(approved), "tc07_http_text_invalid")
        _need(set(payload).issubset(_HTTP_PAYLOAD_KEYS), "tc07_http_extra_selector")
        if "ticker" in payload:
            ticker = payload["ticker"]
            _need(ticker is None or (type(ticker) is str and ticker in ("", "MML")), "tc07_http_ticker_invalid")
        # The current UI omits capability/cutoff fields. Their explicit
        # presence would be lost or normalized by TurnRequest construction.
        _need("capability_id" not in payload, "tc07_http_capability_selector_invalid")
        _need("known_as_of" not in payload, "tc07_http_cutoff_invalid")
        if "locale" in payload:
            _need(type(payload["locale"]) is str and payload["locale"] in ("vi", "vi-VN"), "tc07_http_locale_invalid")
        if header_locale not in (None, ""):
            _need(type(header_locale) is str and header_locale in ("vi", "vi-VN"), "tc07_http_header_locale_invalid")
            if payload.get("locale") is not None:
                _need(payload["locale"] == header_locale, "tc07_http_locale_conflict")
        if "conversation_id" in payload:
            conversation_id = payload["conversation_id"]
            _need(conversation_id is None or (type(conversation_id) is str and bool(conversation_id.strip())), "tc07_http_conversation_invalid")
        if "idempotency_key" in payload:
            key = payload["idempotency_key"]
            _need(type(key) is str and bool(key.strip()) and key == key.strip() and len(key) <= 160, "tc07_http_idempotency_invalid")
            if header_idempotency_key not in (None, ""):
                _need(type(header_idempotency_key) is str and key == header_idempotency_key.strip(), "tc07_http_idempotency_conflict")
        return True
    except Exception:
        return False

def exact_original_caller_packet(*,text,explicit_payload_ticker=None,known_as_of=None,prior_context=None,explicit_payload_capability_id=None,explicit_payload_requested_tickers=None,payload=None):
    try:
        raw={"text":text}
        if explicit_payload_ticker is not None: raw["ticker"]=explicit_payload_ticker
        if known_as_of not in (None,""): raw["known_as_of"]=known_as_of
        if explicit_payload_capability_id not in (None,""): raw["capability_id"]=explicit_payload_capability_id
        if explicit_payload_requested_tickers not in (None,"",(),[]): raw["requested_tickers"]=explicit_payload_requested_tickers
        if payload is not None:
            _need(isinstance(payload,Mapping),"tc07_payload_invalid")
            allowed={"text","ticker","known_as_of","capability_id","requested_tickers","tickers","locale","idempotency_key","conversation_id","service_plan"}
            _need(set(payload).issubset(allowed),"tc07_payload_extra_selector")
            p={k:v for k,v in payload.items() if k!="service_plan"}
            if p.get("text") not in (None,""): _need(_norm(p["text"])==_norm(text),"tc07_payload_text_mismatch")
            raw={k:v for k,v in p.items() if k!="service_plan"}; raw.setdefault("text",text)
        checked=validate_original_caller(raw,prior_context=prior_context)
        return checked["manifest"],checked["support"]
    except Exception: return None
def source_tickerless_context_profile(request):
    try:
        c=request.context if isinstance(getattr(request,"context",None),Mapping) else {}
        _need(c.get("g2_tc07_source_underwriter") is True and c.get("g2_tc07_product_manifest_sha256")==PRODUCT_SHA,"tc07_server_marker_missing")
        _need(c.get("g2_tc07_original_payload_ticker") in (None,"","MML") and c.get("g2_tc07_original_known_as_of") in (None,""),"tc07_original_selector_changed")
        _need(c.get("intent_context") in (None,{}) and c.get("resolved_query_text") in (None,"") and c.get("requested_tickers") in (None,"",(),[]),"tc07_inherited_selector")
        _need(getattr(request,"ticker",None) in (None,"") and getattr(request,"known_as_of",None) in (None,"") and getattr(request,"capability_id",None) in (None,""),"tc07_request_selector_changed")
        validate_original_caller({"text":request.text,"ticker":c.get("g2_tc07_original_payload_ticker")},prior_context={})
        return load_registered_profile()
    except Exception: return None

def build_source_obligation(request):
    """Build the exact one-obligation plan from the pinned Source contract."""
    manifest, support = load_registered_profile()
    context = request.context if isinstance(getattr(request, "context", None), Mapping) else {}
    _need(context.get("g2_tc07_source_underwriter") is True
          and context.get("g2_tc07_product_manifest_sha256") == PRODUCT_SHA,
          "tc07_server_marker_missing")
    _need(source_tickerless_context_profile(request) is not None,
          "tc07_request_context_invalid")
    semantic = _module(SEMANTIC, SEMANTIC_SHA, "tc07_semantic_candidate")
    obligation, notes = semantic.build_source_obligation(request)
    _need(obligation.obligation_id == OBLIGATION_ID
          and obligation.concept_id == CONCEPT_ID
          and obligation.kind == "document_fact"
          and obligation.entities == ()
          and obligation.period is None
          and obligation.operation == "lookup"
          and obligation.fetch_all is False
          and obligation.query_text == request.text
          and _norm(obligation.query_text) == _norm(manifest["caller_contract"]["approved_text"]),
          "tc07_normalized_obligation_changed")
    return obligation, notes
def validate_normalized_obligation(obligation,*,text,ticker=None):
    try:
        manifest,support=load_registered_profile()
        validate_original_caller({"text":text,"ticker":ticker},prior_context={})
        _need(ticker in (None,""),"tc07_normalized_ticker_must_remain_empty")
        # This is a pure shape check used from inside normalize_obligations.
        # Re-entering the Source semantic builder here recursively invokes the
        # same normalizer and can never terminate. The caller marker is checked
        # by source_tickerless_context_profile at the normalizer and route
        # boundaries; here we bind only the exact generated obligation shape.
        from ai_chat.domain.contracts import AnswerRequirements, Obligation, OutputRequirement
        goal=OBLIGATION_ID
        concept=CONCEPT_ID
        output_requirements=(
            OutputRequirement(f"{goal}:result",goal,"result",text,True,CONCEPT_ID),
            OutputRequirement(f"{goal}:sources",goal,"sources",text,True,CONCEPT_ID),
        )
        expected_requirements=AnswerRequirements(
            required_concepts=(concept,),operation="lookup",qualitative_concept=CONCEPT_ID,
            output_requirements=output_requirements,
        )
        expected=Obligation(
            obligation_id=goal,kind="document_fact",entities=(),concept_id=CONCEPT_ID,
            period=None,operation="lookup",evidence_requirement="document",action_types=(),
            fetch_all=False,query_text=text,relation_predicates=(),
            requirements=expected_requirements,answer_role="direct",
        )
        fields=("obligation_id","kind","entities","concept_id","period","operation","evidence_requirement","action_types","fetch_all","query_text","relation_predicates","answer_role","requirements")
        return (manifest,support) if all(getattr(obligation,k,None)==getattr(expected,k,None) for k in fields) else None
    except Exception: return None
def validate_obligation(request,obligation):
    return validate_normalized_obligation(obligation,text=getattr(request,"text",""),ticker=getattr(request,"ticker",None))
def validate_worker_packet(packet,profile):
    _need(isinstance(profile,tuple) and len(profile)==2,"tc07_profile_tuple_invalid")
    _rule,data_profile=profile
    native=data_profile["artifacts"]["native_answers"]
    _need(isinstance(packet,Mapping) and _json(packet)==_json(native),"tc07_worker_packet_not_exact_accepted_native")
    product_manifest,support=_runtime_profile_parts(profile)
    _need(_sha(_json(packet))==product_manifest["native_packet_contract"]["semantic_sha256"],"tc07_worker_packet_semantic_hash_changed")
    return _copy(packet)

def _runtime_profile_parts(profile):
    _need(isinstance(profile,tuple) and len(profile)==2,"tc07_profile_tuple_invalid")
    rule,data_profile=profile
    product_manifest,support=load_registered_profile()
    _need(_same_rule(rule,support["rule"]),"tc07_runtime_rule_mismatch")
    _need(isinstance(data_profile,Mapping)
          and data_profile.get("manifest_sha256")==support["data_profile"].get("manifest_sha256")
          and _same_typed_value(data_profile,support["data_profile"]),
          "tc07_runtime_data_profile_mismatch")
    return product_manifest,support
def build_answer_from_worker(*,rule,profile,native_packet,obligation_id,caller_ticker=None):
    _need(obligation_id==OBLIGATION_ID,"tc07_obligation_id_changed")
    manifest,support=_runtime_profile_parts(profile)
    validate_worker_packet(native_packet,profile)
    adapter=support["adapter"]
    projection=adapter.project_native_packet_for_chat({"text":TEXT,**({"ticker":caller_ticker} if caller_ticker is not None else {})})
    answer=projection.answer; claim=copy.deepcopy(dict(answer.claims[0]))
    claim.update({"concept_id":CONCEPT_ID,"text":answer.text,"g2_test_snapshot":True,"test_business_code":"TC07","test_unit_key":manifest["unit_key"],"test_manifest_sha256":PRODUCT_SHA,
      "test_source_document_id":manifest["source_projection"]["source_document_id"],"test_source_version_id":manifest["source_projection"]["source_version_id"],
      "g2_tc07_binding":{"product_manifest_sha256":PRODUCT_SHA,"data_manifest_sha256":DATA_SHA,"source_canonical_sha256":manifest["source_projection"]["canonical_raw_sha256"],
       "native_packet_semantic_sha256":manifest["native_packet_contract"]["semantic_sha256"],"source_assertion_id":manifest["source_projection"]["selected_assertion_ids"][0],
       "source_document_id":manifest["source_projection"]["source_document_id"],"source_version_id":manifest["source_projection"]["source_version_id"],"caller_document_filter":caller_ticker,"native_query_ticker":"MML","role_entity_ticker":None}})
    _need(claim.get("ticker") in (None,"") and claim.get("native_ticker") in (None,"") and claim.get("predicate")=="UNDERWRITES_ISSUANCE","tc07_native_role_claim_changed")
    _need(claim.get("source_authority_status")=="NOT_VERIFIED" and claim.get("factual_authority_verified") is False and claim.get("human_direct_fact_approval") is False and claim.get("coverage_status")=="partial" and claim.get("complete_source_coverage") is False,"tc07_authority_or_coverage_promoted")
    for k in ("as_of","observed_as_of","source_known_as_of","source_observed_as_of","source_publication_at","publication_at","reporting_period_start","reporting_period_end","valid_from","valid_to"):_need(claim.get(k) is None,"tc07_clock_promoted_"+k)
    rec=[]
    for receipt in answer.evidence:
        m=copy.deepcopy(dict(receipt.metadata or {}));m.update({"g2_test_snapshot":True,"test_manifest_sha256":PRODUCT_SHA,"g2_tc07_native_packet_semantic_sha256":manifest["native_packet_contract"]["semantic_sha256"]})
        rec.append(EvidenceReceipt(evidence_id=receipt.evidence_id,source_type=receipt.source_type,source_ref=receipt.source_ref,claim_scope=receipt.claim_scope,metadata=m))
    routing=copy.deepcopy(dict(answer.routing_metadata or {}));routing.update({"g2_test_snapshot":True,"test_business_code":"TC07","test_unit_key":manifest["unit_key"],"test_manifest_sha256":PRODUCT_SHA,"source_authority_status":"NOT_VERIFIED","factual_authority_verified":False,"human_direct_fact_approval":False,"coverage_status":"partial","complete_source_coverage":False,"g2_tc07_binding":claim["g2_tc07_binding"]})
    return Answer(state=answer.state,text=answer.text,capability_id=answer.capability_id,claims=(claim,),evidence=tuple(rec),degradation=answer.degradation,routing_metadata=routing)
def validate_chat_claim_and_receipts(claim,receipts,*,rule,profile,expected_obligation_id=None,expected_execution_step_ids=None):
    try:
        manifest,support=_runtime_profile_parts(profile)
        if (expected_obligation_id!=OBLIGATION_ID or not isinstance(claim,Mapping)
                or not isinstance(receipts,(list,tuple)) or len(receipts)!=7
                or tuple(expected_execution_step_ids or ())!=("step-1",)):
            return False
        expected=build_answer_from_worker(rule=rule,profile=profile,native_packet=support["data_profile"]["artifacts"]["native_answers"],obligation_id=OBLIGATION_ID)
        from ai_chat.application.planned_execution import _bind_component
        # The R2 document step first binds its tickerless (entity=None) lookup
        # inside _execute_step, then execute_resolved_plan binds that component
        # under the outer step. Recompute both namespaces from the sealed
        # Source receipts; comparing only the outer step would accept a DTO
        # whose execution IDs were fabricated or remapped incorrectly.
        expected=_bind_component(expected,"step-1:None",OBLIGATION_ID)
        expected=_bind_component(expected,"step-1",OBLIGATION_ID)
        if len(expected.claims)!=1 or len(expected.evidence)!=7:return False
        actual=dict(claim)
        if _json(actual)!=_json(dict(expected.claims[0])):return False
        expected_pairs=[]
        actual_pairs=[]
        expected_ids=[]
        actual_ids=[]
        for original,receipt in zip(expected.evidence,receipts):
            original_meta=dict(original.metadata or {})
            actual_meta=dict(getattr(receipt,"metadata",None) or {})
            source_id=str(original_meta.get("source_evidence_id") or "")
            actual_source_id=str(actual_meta.get("source_evidence_id") or "")
            if not source_id or source_id!=actual_source_id:return False
            expected_pairs.append((str(original.claim_scope or ""),source_id))
            actual_pairs.append((str(getattr(receipt,"claim_scope",None) or ""),actual_source_id))
            expected_ids.append(str(original.evidence_id))
            actual_ids.append(str(getattr(receipt,"evidence_id",None) or ""))
            if (getattr(receipt,"source_type",None),getattr(receipt,"source_ref",None),getattr(receipt,"claim_scope",None))!=(original.source_type,original.source_ref,original.claim_scope):return False
            if _json(actual_meta)!=_json(original_meta):return False
        if (len(set(expected_pairs))!=7 or len(set(actual_pairs))!=7
                or actual_pairs!=expected_pairs or len(set(actual_ids))!=7
                or actual_ids!=expected_ids or _json(list(actual.get("evidence_ids") or ()))!=_json(expected_ids)):
            return False
        return True
    except Exception:return False

def _tc07_answer_value(answer):
    return {
        "state": answer.state,
        "text": answer.text,
        "capability_id": answer.capability_id,
        "claims": list(answer.claims),
        "evidence": [asdict(item) for item in answer.evidence],
        "degradation": answer.degradation,
        "routing_metadata": dict(answer.routing_metadata or {}),
    }

def _tc07_expected_final_answer(*,request,obligation,execution_plan,profile):
    """Rebuild the whole R2 answer from pinned Native evidence and real plan.

    The no-entity document lookup is bound once inside the R2 dispatcher as
    ``step-1:None`` and once by the plan executor as ``step-1``. Then the same
    existing semantic, authority, composition, and delivery functions used by
    Chat rebuild the final DTO. This keeps the adapter from trusting a
    self-hashed projection or caller-provided presentation/summary fields.
    """
    manifest,support=_runtime_profile_parts(profile)
    packet=support["data_profile"]["artifacts"]["native_answers"]
    expected=build_answer_from_worker(rule=support["rule"],profile=profile,
        native_packet=packet,obligation_id=OBLIGATION_ID)
    from ai_chat.application.planned_execution import _bind_component,_validate_sources
    expected=_bind_component(expected,"step-1:None",OBLIGATION_ID)
    expected=_validate_sources(request,expected,obligation)
    expected=_bind_component(expected,"step-1",OBLIGATION_ID)

    # This accepted query is a single nonmonetary source lookup. Preserve the
    # executor's actual one-step result ledger and require no derived result.
    evidence_ids=[str(item.evidence_id) for item in expected.evidence]
    outcome={"step_id":"step-1","obligation_id":OBLIGATION_ID,"route_id":"R2",
        "status":expected.state,"claim_count":len(expected.claims),"evidence_ids":evidence_ids,
        "reason":expected.degradation,"source_status":expected.state,
        "derived_claim_count":sum(1 for claim in expected.claims
            if OBLIGATION_ID in (claim.get("obligation_ids") or ())
            and claim.get("operation") in {"difference","percentage_change","ratio"})}
    expected=replace(expected,routing_metadata={**expected.routing_metadata,
        "obligation_results":[outcome],"component_states":{"R2":expected.state},
        "operation_failures":[],"execution_contract":"request-execution/v3"})

    # Validate the actual automatic plan before using its bounded route
    # telemetry to rebuild the final answer.
    candidates=tuple(getattr(execution_plan,"candidates",()) or ())
    if (getattr(execution_plan,"version",None)!="coverage-first-v2"
            or getattr(execution_plan,"mode",None)!="automatic"
            or getattr(execution_plan,"confidence",None)!=0.9
            or len(candidates)!=1):
        raise TC07ContractError("tc07_execution_plan_invalid")
    candidate=candidates[0]
    if (getattr(candidate,"obligation_id",None)!=OBLIGATION_ID
            or getattr(candidate,"route_id",None)!="R2"
            or getattr(candidate,"coverage",None)!="partial"
            or getattr(candidate,"reason_code",None)!="financial_document_partial_observation"):
        raise TC07ContractError("tc07_execution_candidate_invalid")
    from ai_chat.application.answer_validation import (
        apply_delivery_acceptance,reconcile_answer_obligations,validate_answer_obligations,
    )
    expected=validate_answer_obligations(request,expected,obligations=(obligation,))
    from ai_chat.application.service import _publication_decision,_route_observability
    route=SimpleNamespace(execution_plan=execution_plan)
    expected=replace(expected,routing_metadata={**expected.routing_metadata,
        "plan_version":execution_plan.version,
        "reason_codes":[item.reason_code for item in candidates],
        "coverage":[item.coverage for item in candidates],
        "confidence":execution_plan.confidence,
        **_route_observability(route,expected,None)})
    expected=reconcile_answer_obligations(expected,(obligation,))
    from ai_chat.application.answer_composition import compose_answer
    from ai_chat.application.answer_delivery import validate_postcompose_delivery
    locale=getattr(request,"locale",None) or "vi"
    expected=compose_answer(expected,(obligation,),locale=locale)
    acceptance=validate_postcompose_delivery(expected,(obligation,))
    before=_publication_decision(expected)
    accepted=apply_delivery_acceptance(expected,acceptance)
    if _publication_decision(accepted)!=before:
        accepted=replace(accepted,routing_metadata={**accepted.routing_metadata,
            "delivery_recompose_attempted":True})
        accepted=compose_answer(accepted,(obligation,),locale=locale)
        acceptance=validate_postcompose_delivery(accepted,(obligation,))
        accepted=apply_delivery_acceptance(accepted,acceptance)
    return accepted

def validate_delivered_answer(answer,*,profile,obligation_id,expected_execution_step_ids=None,request=None,obligations=None,execution_plan=None):
    try:
        manifest,support=_runtime_profile_parts(profile)
        if obligation_id!=OBLIGATION_ID or len(answer.claims)!=1 or len(answer.evidence)!=7:return False
        if request is None or not isinstance(obligations,(list,tuple)) or len(obligations)!=1 or execution_plan is None:return False
        if source_tickerless_context_profile(request) is None:return False
        normalized=validate_normalized_obligation(obligations[0],text=getattr(request,"text",""),ticker=getattr(request,"ticker",None))
        if normalized is None:return False
        expected_obligation,_notes=build_source_obligation(request)
        if obligations[0]!=expected_obligation:return False
        plan_obligations=tuple(getattr(execution_plan,"obligations",()) or ())
        steps=tuple(getattr(execution_plan,"steps",()) or ())
        if len(plan_obligations)!=1 or plan_obligations[0]!=expected_obligation or len(steps)!=1:return False
        step=steps[0]
        if (getattr(step,"step_id",None)!="step-1" or getattr(step,"obligation_id",None)!=OBLIGATION_ID
                or getattr(step,"route_id",None)!="R2"
                or getattr(step,"capability_id",None)!="document_explanation"
                or tuple(getattr(step,"depends_on",()) or ())):
            return False
        if not validate_chat_claim_and_receipts(answer.claims[0],answer.evidence,rule=support["rule"],profile=profile,expected_obligation_id=obligation_id,expected_execution_step_ids=expected_execution_step_ids):return False
        native=support["data_profile"]["artifacts"]["native_answers"]["answers"][manifest["unit_key"]]["answer"]
        if answer.state not in {"full","partial"} or answer.degradation is not None:return False
        if answer.text!=native.get("text") or answer.claims[0].get("text")!=answer.text:return False
        r=dict(answer.routing_metadata or {})
        required_binding={"product_manifest_sha256":PRODUCT_SHA,"data_manifest_sha256":DATA_SHA,"source_canonical_sha256":manifest["source_projection"]["canonical_raw_sha256"],"native_packet_semantic_sha256":manifest["native_packet_contract"]["semantic_sha256"],"source_assertion_id":manifest["source_projection"]["selected_assertion_ids"][0],"source_document_id":manifest["source_projection"]["source_document_id"],"source_version_id":manifest["source_projection"]["source_version_id"],"caller_document_filter":None,"native_query_ticker":"MML","role_entity_ticker":None}
        if (r.get("test_manifest_sha256")!=PRODUCT_SHA or r.get("test_business_code")!="TC07"
                or r.get("test_unit_key")!=manifest["unit_key"] or r.get("g2_tc07_binding")!=required_binding
                or r.get("source_authority_status")!="NOT_VERIFIED" or r.get("factual_authority_verified") is not False
                or r.get("human_direct_fact_approval") is not False or r.get("coverage_status")!="partial"
                or r.get("complete_source_coverage") is not False or r.get("source_time_basis")!="source_disclosed_role_without_observation_date"):
            return False
        for key in ("source_known_as_of","source_observed_as_of","source_publication_at","publication_at","reporting_period_start","reporting_period_end","valid_from","valid_to"):
            if key not in r or r.get(key) is not None:return False
        result=r.get("obligation_results")
        if not isinstance(result,(list,tuple)) or len(result)!=1:return False
        outcome=dict(result[0])
        receipt_ids=[str(receipt.evidence_id) for receipt in answer.evidence]
        if (set(outcome)!={"step_id","obligation_id","route_id","status","claim_count","evidence_ids","reason","source_status","derived_claim_count","final_status"}
                or outcome.get("step_id")!="step-1" or outcome.get("obligation_id")!=OBLIGATION_ID or outcome.get("route_id")!="R2"
                or outcome.get("status")!=answer.state or outcome.get("final_status")!=answer.state
                or outcome.get("claim_count")!=1 or outcome.get("derived_claim_count")!=0
                or outcome.get("source_status")!="partial" or outcome.get("reason") is not None
                or _json(outcome.get("evidence_ids"))!=_json(receipt_ids)):
            return False
        if (_json(r.get("selected_routes"))!=_json(["R2"]) or _json(r.get("answering_routes"))!=_json(["R2"])
                or _json(r.get("attempted_routes"))!=_json(["R2"]) or _json(r.get("coverage_qualified_routes"))!=_json(["R2"])
                or r.get("execution_contract")!="request-execution/v3" or r.get("operation_failures") not in ([],())
                or r.get("component_states")!={"R2":answer.state}):
            return False
        authority=r.get("answer_authority")
        if (not isinstance(authority,Mapping) or authority.get("passed") is not True
                or authority.get("source_state")!="partial" or authority.get("final_state")!=answer.state
                or authority.get("direct_obligation_ids")!=[OBLIGATION_ID]
                or authority.get("partial_obligation_ids")!=[] or authority.get("unresolved_obligation_ids")!=[]):
            return False
        acceptance=r.get("delivery_acceptance")
        if (not isinstance(acceptance,Mapping) or acceptance.get("valid") is not True
                or acceptance.get("publication_ready") is not True or acceptance.get("missing_components")!=[]
                or acceptance.get("blocked_components")!=[] or acceptance.get("evidence_complete") is not True
                or set(acceptance.get("checked_components") or ())!={f"{OBLIGATION_ID}:result",f"{OBLIGATION_ID}:sources"}):
            return False
        presentation=r.get("presentation")
        if not isinstance(presentation,Mapping):return False
        expected=_tc07_expected_final_answer(request=request,obligation=obligations[0],execution_plan=execution_plan,profile=profile)
        return _json(_tc07_answer_value(answer))==_json(_tc07_answer_value(expected))
    except Exception:return False


def _load_registered_profile():
    """Compatibility surface for the native worker and SQLite verifier."""
    manifest, support = load_registered_profile()
    return support["rule"], support["data_profile"]

def _same_rule(left, right):
    keys=("filename","manifest_path","sha256","ticker","native_ticker","source_ticker","native_query_ticker","business_codes","unit_key","unit_family_key","report_type","version_tag","test_corpus_id","new_chat_unit","g2_tc07_mml_underwriter_chat","consolidated","reporting_scope","source_reporting_scope","storage_period_end","storage_period_end_is_semantic","storage_consolidated_is_semantic","storage_partition","staging_authorization_path","staging_authorization_sha256","chat_data_manifest_path","chat_data_manifest_sha256","chat_data_helper_sha256","canonical_sha256","source_sha256","source_version_id","native_answers_sha256","selected_record_ids")
    return isinstance(left,Mapping) and isinstance(right,Mapping) and all(left.get(k)==right.get(k) for k in keys)

def validate_native_packet(canonical, packet, profile):
    """Validate the complete worker JSON against the byte-pinned accepted Native output."""
    _need(isinstance(profile,Mapping) and isinstance(profile.get("artifacts"),Mapping),"tc07_profile_invalid")
    _need(_json(canonical)==_json(profile["artifacts"]["source_canonical"]),"tc07_worker_canonical_changed")
    expected=profile["artifacts"]["native_answers"]
    _need(_json(packet)==_json(expected),"tc07_worker_output_not_exact_accepted_native")
    _need(_sha(_json(packet))=="334374b22a8c959429335c423516f333291f20a79cb12a5a2488377c7b091d40","tc07_worker_semantic_hash_changed")
    unit=profile["manifest"]["unit_key"]
    answer=expected.get("answers",{}).get(unit,{}).get("answer")
    _need(isinstance(answer,dict),"tc07_native_answer_missing")
    return _copy(answer)
